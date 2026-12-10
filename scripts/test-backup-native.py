#!/usr/bin/env python3
"""Test archive verification/failure recovery using fake services and real fixture files.

No sudo, real systemctl, Docker, native state or network access is used.
"""
import importlib.util
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('backup_native', Path(__file__).with_name('backup-native.py'))
backup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backup)
REAL_RUN = subprocess.run


class ColdBackupTests(unittest.TestCase):
    def exercise(self, failure=None, inactive=None, max_pause_seconds=120):
        state = {name: 'active' for name in backup.SERVICES}
        if inactive:
            state[inactive] = 'inactive'
        initial = state.copy()
        commands = []
        tar_timeouts = []
        storage_checks = []

        def storage_check():
            storage_checks.append(True)
            if len(storage_checks) == 2:
                raise RuntimeError('SSD disappeared after pause')
        with tempfile.TemporaryDirectory(prefix='brewing-backup-test-') as directory:
            root = Path(directory)
            fixture = root/'source'
            fixture.mkdir()
            (fixture/'data').write_bytes(b'fixture-database-bytes\0'*100)
            (fixture/'empty-wal').write_bytes(b'')
            (fixture/'link').symlink_to('data')
            destination = root/'backup'
            destination.mkdir()

            def fake_run(argv, timeout=45):
                commands.append(argv)
                output = ''
                code = 0
                if argv[:2] == ['systemctl', 'show']:
                    output = state[argv[2]]+'\n'
                elif argv[:2] == ['systemctl', 'stop']:
                    if not argv[2].endswith('.timer'):
                        state[argv[2]] = 'inactive'
                elif argv[:2] == ['systemctl', 'start']:
                    state[argv[2]] = 'active'
                elif argv[0] == 'systemd-run':
                    pass
                elif argv[0] == 'pgrep':
                    code = 1
                elif argv[:3] == ['docker', 'ps', '-q']:
                    pass
                elif argv[0] == 'tar':
                    tar_timeouts.append(timeout)
                    self.assertTrue(all(value == 'inactive' for value in state.values()))
                    self.assertIn('--verify', argv)
                    if failure == 'timeout':
                        raise subprocess.TimeoutExpired(argv, timeout)
                    if failure == 'tar-error':
                        return subprocess.CompletedProcess(argv, 2, '', 'simulated write failure')
                    result = REAL_RUN(argv, capture_output=True, text=True, timeout=timeout)
                    if failure == 'unexpected-resume':
                        state['influxdb3-core'] = 'active'
                    return result
                else:
                    self.fail('Unexpected command attempted by test: '+repr(argv))
                return subprocess.CompletedProcess(argv, code, output, '')

            with patch.object(backup, 'run', fake_run), patch.object(backup, 'http_ready', return_value=True):
                if failure:
                    with self.assertRaises(RuntimeError):
                        backup.create_cold_archive(destination, [str(fixture)], initial, max_pause_seconds=max_pause_seconds,
                                                   storage_check=storage_check if failure == 'mount-lost' else None)
                else:
                    metadata = backup.create_cold_archive(destination, [str(fixture)], initial, max_pause_seconds=max_pause_seconds)
                    self.assertTrue(metadata['cold_archive_verified'])
                    with tarfile.open(destination/'native-stack.tar') as bundle:
                        stored = bundle.extractfile(str(fixture/'data').lstrip('/')).read()
                    self.assertEqual(stored, (fixture/'data').read_bytes())
            self.assertEqual(state, initial, 'Previous service states must be restored on every path')
            self.assertFalse((destination/'VERIFIED').exists(), 'Final marker belongs to complete backup only')
            if inactive:
                self.assertNotIn(['systemctl', 'start', inactive], commands)
            self.assertFalse(any('mosquitto' in argv for argv in commands), 'Broker must never be stopped')
            watchdog_commands = [argv for argv in commands if argv[0] == 'systemd-run']
            self.assertEqual(len(watchdog_commands), 1)
            self.assertIn('--on-active='+str(max_pause_seconds+30)+'s', watchdog_commands[0])
            self.assertEqual(len(tar_timeouts), 0 if failure == 'mount-lost' else 1)
            if tar_timeouts:
                self.assertGreater(tar_timeouts[0], max_pause_seconds-20)
                self.assertLess(tar_timeouts[0], max_pause_seconds)
            failed = json.loads((destination/'backup.json').read_text())
            if failure:
                self.assertFalse(failed['cold_archive_verified'])
                self.assertIn('failure', failed)
            if failure == 'timeout':
                self.assertIn('timed out', (destination/'archive.log').read_text())
            self.assertEqual(json.loads((destination/'backup.json').read_text())['post_backup_services'], initial)

    def test_extended_window_also_extends_watchdog(self):
        self.exercise(max_pause_seconds=600)

    def test_pause_limit_rejected_before_service_operations(self):
        with patch.object(backup, 'run', side_effect=AssertionError('No service operation allowed')):
            for value in [0, 59, 1801]:
                with self.assertRaises(ValueError):
                    backup.create_cold_archive(Path('/unused'), [], {}, max_pause_seconds=value)

    def test_mount_loss_after_pause_resumes_services_without_running_tar(self):
        self.exercise('mount-lost')

    def test_archive_content_and_resume(self):
        self.exercise()

    def test_archive_failure_resumes_services(self):
        self.exercise('tar-error')

    def test_timeout_resumes_services(self):
        self.exercise('timeout')

    def test_unexpected_writer_invalidates_backup(self):
        self.exercise('unexpected-resume')

    def test_initially_inactive_service_is_not_started(self):
        self.exercise(inactive='grafana-server')


    def test_external_destination_requires_storage_identity(self):
        with self.assertRaises(RuntimeError):
            backup.backup_destination(Path('/checkout'), Path('/mnt/ssd/backups'))

    def test_missing_mount_fails_before_backup_parent_creation(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)/'not-created'
            with patch.object(backup, 'validate_storage', side_effect=RuntimeError('SSD absent')):
                with self.assertRaises(RuntimeError):
                    backup.backup_destination(Path('/checkout'), parent, Path(directory), 'expected-uuid')
            self.assertFalse(parent.exists())

    def test_mount_lost_before_pause_performs_no_service_operations(self):
        def disappeared():
            raise RuntimeError('SSD disappeared')
        with patch.object(backup, 'run', side_effect=AssertionError('Service operation forbidden')):
            with self.assertRaisesRegex(RuntimeError, 'SSD disappeared'):
                backup.create_cold_archive(Path('/unused'), [], {}, storage_check=disappeared)

    def test_default_destination_and_symlink_refusal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            parent, check = backup.backup_destination(root)
            self.assertEqual(parent, root/'backups-private')
            self.assertIsNone(check)
            (root/'backups-private').symlink_to(root, target_is_directory=True)
            with self.assertRaises(RuntimeError):
                backup.backup_destination(root)


    def test_external_backup_cannot_enter_public_checkout(self):
        with patch.object(backup, 'validate_storage', return_value=Path('/checkout/new-backups')):
            with self.assertRaisesRegex(RuntimeError, 'outside the public checkout'):
                backup.backup_destination(Path('/checkout'), Path('/checkout/new-backups'), '/mount', 'uuid')


if __name__ == '__main__':
    unittest.main()
