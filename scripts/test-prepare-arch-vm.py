#!/usr/bin/env python3
"""Validate VM command/seed generation without downloading or starting a VM."""
import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest
import yaml

spec = importlib.util.spec_from_file_location('vm_setup', Path(__file__).with_name('prepare-arch-vm.py'))
vm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vm)


class VMPreparationTests(unittest.TestCase):
    def test_arm_emulation_and_loopback_only_forwarding(self):
        command = vm.qemu_command(Path('/tmp/example-vm'))
        self.assertEqual(command[command.index('-accel')+1], 'tcg,thread=multi')
        self.assertEqual(command[command.index('-cpu')+1], 'cortex-a72')
        self.assertEqual(command[command.index('-m')+1], '4096')
        self.assertEqual(command[command.index('-smp')+1], '2')
        network = command[command.index('-netdev')+1]
        self.assertIn('hostfwd=tcp:127.0.0.1:2222-:22', network)
        self.assertIn('hostfwd=tcp:127.0.0.1:8080-:80', network)
        self.assertNotIn('-enable-kvm', command)
        self.assertNotIn('-virtfs', command)
        self.assertNotIn('-fsdev', command)
        self.assertTrue(any('if=pflash,format=raw,readonly=on' in value for value in command))

    def test_cloud_init_is_key_only_and_contains_target_marker(self):
        user, meta = vm.seed_files('ssh-ed25519 AAAATESTONLY public-fixture', 'test-instance')
        config = yaml.safe_load(user)
        self.assertFalse(config['ssh_pwauth'])
        self.assertTrue(config['disable_root'])
        self.assertTrue(config['users'][0]['lock_passwd'])
        self.assertEqual(config['users'][0]['ssh_authorized_keys'], ['ssh-ed25519 AAAATESTONLY public-fixture'])
        self.assertEqual(config['write_files'][0]['path'], '/etc/brewing-iac-rehearsal')
        self.assertEqual(config['write_files'][0]['content'], 'test-instance\n')
        self.assertEqual(yaml.safe_load(meta)['instance-id'], 'test-instance')

    def test_multiline_public_key_is_rejected(self):
        with self.assertRaises(ValueError):
            vm.seed_files('ssh-ed25519 AAAA\nextra-command', 'test')

    def test_manifest_selects_only_exact_arm64_image(self):
        digest = 'a'*128
        self.assertEqual(vm.manifest_checksum(digest+'  '+vm.IMAGE_NAME+'\n'), digest)
        with self.assertRaises(RuntimeError):
            vm.manifest_checksum(digest+'  debian-13-generic-amd64.qcow2\n')
        with self.assertRaises(RuntimeError):
            vm.manifest_checksum('bad  '+vm.IMAGE_NAME+'\n')

    def test_checksum_mismatch_rejected(self):
        with tempfile.TemporaryDirectory(prefix='brewing-vm-test-') as directory:
            image = Path(directory)/'fixture'
            image.write_bytes(b'fixture bytes, not a bootable image')
            vm.verify_image(image, hashlib.sha512(image.read_bytes()).hexdigest())
            with self.assertRaises(RuntimeError):
                vm.verify_image(image, '0'*128)


if __name__ == '__main__':
    unittest.main()
