#!/usr/bin/env python3
"""Exercise transfer verification with local fixtures, never private archives or services."""
import importlib.util
import os
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('artifact_copy', Path(__file__).with_name('copy-private-artifacts.py'))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class CopyTests(unittest.TestCase):
    def test_roundtrip_preserves_private_modes_and_symlinks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root/'source'
            source.mkdir(mode=0o700)
            (source/'data').write_bytes(b'private fixture bytes')
            (source/'data').chmod(0o600)
            (root/'outside').write_text('must not change or be dereferenced')
            (source/'link').symlink_to(root/'outside')
            os.link(source/'data', source/'hardlink')
            target = root/'copy'
            module.copy_tree(source, target, root/'copy.log')
            module.verify_tree(source, target, root/'verify.log')
            self.assertEqual((target/'data').read_bytes(), (source/'data').read_bytes())
            self.assertEqual((target/'data').stat().st_mode & 0o777, 0o600)
            self.assertEqual(target.stat().st_mode & 0o777, 0o700)
            self.assertTrue((target/'link').is_symlink())
            self.assertEqual(os.readlink(target/'link'), str(root/'outside'))
            self.assertEqual((target/'data').stat().st_ino, (target/'hardlink').stat().st_ino)

    def test_same_size_corruption_is_detected_without_repair(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root/'source'
            source.mkdir()
            (source/'data').write_bytes(b'original')
            module.copy_tree(source, root/'copy', root/'copy.log')
            data = root/'copy/data'
            before = data.stat()
            data.write_bytes(b'corrupt!')
            os.utime(data, ns=(before.st_atime_ns, before.st_mtime_ns))
            with self.assertRaises(RuntimeError):
                module.verify_tree(source, root/'copy', root/'verify.log')
            self.assertEqual(data.read_bytes(), b'corrupt!')
            self.assertEqual((source/'data').read_bytes(), b'original')

    def test_unexpected_destination_file_is_reported_without_deletion(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root/'source'
            source.mkdir()
            module.copy_tree(source, root/'copy', root/'copy.log')
            extra = root/'copy/extra'
            extra.write_text('retain')
            with self.assertRaises(RuntimeError):
                module.verify_tree(source, root/'copy', root/'verify.log')
            self.assertTrue(extra.exists())


    def cleanup_fixture(self, root):
        project = root/'project'
        project.mkdir()
        ssd = root/'ssd'
        destination = ssd/'brewing-tick-stack-artifacts'/'20261210T153910Z-bb920bac'
        destination.mkdir(parents=True, mode=0o700)
        for name in module.DIRECTORIES:
            source = project/name
            source.mkdir(mode=0o700)
            (source/'data').write_text('retain on SSD')
            module.copy_tree(source, destination/name, root/(name+'.log'))
        report = {'source': str(project), 'destination': str(destination),
                  'ssd_uuid': module.SSD_UUID, 'transfer_verified': True,
                  'source_copies_retained': True, 'verified_directories': list(module.DIRECTORIES)}
        (destination/'transfer-report.json').write_text(json.dumps(report))
        return project, ssd, destination

    def test_cleanup_rejects_mismatch_before_any_source_deletion(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project, ssd, destination = self.cleanup_fixture(root)
            (destination/'restore-private/data').write_text('bad copy')
            with patch.object(module, 'ROOT', project), patch.object(module, 'SSD', ssd), \
                    patch.object(module, 'confirm_mount'), patch.object(module, 'no_container_writers'):
                with self.assertRaises(RuntimeError):
                    module.remove_verified_sources(destination)
            for name in module.DIRECTORIES:
                self.assertEqual((project/name/'data').read_text(), 'retain on SSD')

    def test_cleanup_preserves_ssd_unrelated_files_and_private_source_roots(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project, ssd, destination = self.cleanup_fixture(root)
            (project/'unrelated').write_text('keep')
            with patch.object(module, 'ROOT', project), patch.object(module, 'SSD', ssd), \
                    patch.object(module, 'confirm_mount'), patch.object(module, 'no_container_writers'):
                module.remove_verified_sources(destination)
            for name in module.DIRECTORIES:
                self.assertEqual(list((project/name).iterdir()), [])
                self.assertEqual((project/name).stat().st_mode & 0o777, 0o700)
                self.assertEqual((destination/name/'data').read_text(), 'retain on SSD')
            self.assertEqual((project/'unrelated').read_text(), 'keep')
            report = json.loads((destination/'transfer-report.json').read_text())
            self.assertTrue(report['cleanup_complete'])
            self.assertEqual(report['removed_source_directories'], list(module.DIRECTORIES))

    def test_cleanup_refuses_symlink_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project, ssd, destination = self.cleanup_fixture(root)
            alias = destination.parent/'alias'
            alias.symlink_to(destination, target_is_directory=True)
            with patch.object(module, 'ROOT', project), patch.object(module, 'SSD', ssd):
                with self.assertRaises(RuntimeError):
                    module.remove_verified_sources(alias)
            self.assertTrue((project/'backups-private/data').exists())


if __name__ == '__main__':
    unittest.main()
