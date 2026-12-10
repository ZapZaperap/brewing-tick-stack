#!/usr/bin/env python3
"""Storage preflight and systemd rendering fixtures; no mounts or services are changed."""
import json
import hashlib
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from jinja2 import Environment, StrictUndefined
import yaml
import storage_guard

ROOT = Path(__file__).resolve().parents[1]
UUID = '325b958e-06c4-4d4b-8cc7-7982b90fd67f'


class StorageTests(unittest.TestCase):
    def mount_result(self, mount, uuid=UUID, code=0):
        return subprocess.CompletedProcess([], code, json.dumps(
            {'filesystems': [{'target': str(mount), 'uuid': uuid}]}), '')

    def test_correct_mount_accepts_destination_without_creating_it(self):
        with tempfile.TemporaryDirectory() as directory:
            mount = Path(directory)
            target = mount/'new-stack'
            with patch.object(storage_guard.subprocess, 'run', return_value=self.mount_result(mount)):
                self.assertEqual(storage_guard.validate_storage(mount, UUID, target), target)
            self.assertFalse(target.exists())

    def test_existing_sd_fallback_directory_does_not_count_as_mounted(self):
        with tempfile.TemporaryDirectory() as directory:
            mount = Path(directory)
            with patch.object(storage_guard.subprocess, 'run', return_value=self.mount_result(mount, code=1)):
                with self.assertRaises(RuntimeError):
                    storage_guard.validate_storage(mount, UUID, mount/'stack')
            self.assertFalse((mount/'stack').exists())

    def test_wrong_uuid_or_parent_mount_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            mount = Path(directory)
            for result in [self.mount_result(mount, '00000000-0000-0000-0000-000000000000'),
                           self.mount_result(Path('/'))]:
                with patch.object(storage_guard.subprocess, 'run', return_value=result):
                    with self.assertRaises(RuntimeError):
                        storage_guard.validate_storage(mount, UUID, mount/'stack')

    def test_symlink_and_outside_destination_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            mount = Path(directory)
            (mount/'alias').symlink_to(mount, target_is_directory=True)
            with patch.object(storage_guard.subprocess, 'run', side_effect=AssertionError('Must reject before findmnt')):
                for target in [mount/'alias/stack', mount.parent/'outside', mount]:
                    with self.assertRaises(RuntimeError):
                        storage_guard.validate_storage(mount, UUID, target)

    def test_mount_identity_is_mandatory(self):
        with self.assertRaises(RuntimeError):
            storage_guard.validate_storage('/mnt/ssd', '', '/mnt/ssd/stack')

    def test_default_and_ssd_systemd_unit_rendering(self):
        variables = yaml.safe_load((ROOT/'group_vars/all/main.yml').read_text())
        template = Environment(undefined=StrictUndefined, trim_blocks=True).from_string(
            (ROOT/'roles/tick_stack/templates/brewing-tick-stack.service.j2').read_text())
        local = template.render(**variables)
        self.assertNotIn('RequiresMountsFor=', local)
        self.assertNotIn('validate-brewing-storage', local)
        external = template.render(**dict(variables, stack_root='/mnt/ssd/brewing-tick-stack',
            stack_storage_mount='/mnt/ssd', stack_storage_uuid=UUID,
            tick_stack_storage_unit={'stdout': 'mnt-ssd.mount'}))
        self.assertIn('RequiresMountsFor=/mnt/ssd', external)
        self.assertIn('After=mnt-ssd.mount', external)
        self.assertLess(external.index('validate-brewing-storage'), external.index('docker compose'))
        self.assertIn('--expected-uuid '+UUID, external)


    def test_external_restore_requires_identity_and_still_checks_archive_hash(self):
        spec = importlib.util.spec_from_file_location('restore_fixture', ROOT/'scripts/rehearse-restore.py')
        restore = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(restore)
        with tempfile.TemporaryDirectory() as directory:
            mount = Path(directory)
            backup = mount/'private-backup'
            backup.mkdir()
            (backup/'VERIFIED').write_text('fixture marker')
            (backup/'native-stack.tar').write_bytes(b'fixture archive')
            digest = hashlib.sha256(b'fixture archive').hexdigest()
            (backup/'SHA256SUMS').write_text(digest+'  native-stack.tar\n')
            with self.assertRaises(RuntimeError):
                restore.verify_backup(backup)
            with patch.object(storage_guard.subprocess, 'run', return_value=self.mount_result(mount)):
                restore.verify_backup(backup, mount, UUID)
                (backup/'native-stack.tar').write_bytes(b'corrupted')
                with self.assertRaisesRegex(RuntimeError, 'checksum mismatch'):
                    restore.verify_backup(backup, mount, UUID)

    def test_external_restore_rejects_missing_mount_before_reading_backup(self):
        spec = importlib.util.spec_from_file_location('restore_fixture_missing', ROOT/'scripts/rehearse-restore.py')
        restore = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(restore)
        with tempfile.TemporaryDirectory() as directory:
            mount = Path(directory)
            with patch.object(storage_guard.subprocess, 'run', return_value=self.mount_result(mount, code=1)):
                with self.assertRaisesRegex(RuntimeError, 'not mounted'):
                    restore.verify_backup(mount/'does-not-exist', mount, UUID)


if __name__ == '__main__':
    unittest.main()
