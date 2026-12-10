#!/usr/bin/env python3
"""Prepare a disposable ARM64 Debian 13 VM on an x86_64 Arch machine.

Run as the regular Arch user. No package installation, sudo, firewall changes,
production connections or VM startup are performed automatically. Existing VM
folders are never overwritten. The guest uses a new key and public-key SSH only.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import socket
import subprocess
import uuid

BASE_URL = 'https://cloud.debian.org/images/cloud/trixie/latest/'
IMAGE_NAME = 'debian-13-generic-arm64.qcow2'
FIRMWARE = Path('/usr/share/edk2/aarch64')
TOOLS = ['qemu-system-aarch64', 'qemu-img', 'xorriso', 'ssh-keygen', 'curl', 'ssh']


def run(argv, cwd=None):
    subprocess.run(argv, cwd=cwd, check=True)


def manifest_checksum(text, filename=IMAGE_NAME):
    for line in text.splitlines():
        fields = line.split(maxsplit=1)
        if len(fields) == 2 and fields[1].lstrip('*') == filename:
            if not re.fullmatch(r'[0-9a-fA-F]{128}', fields[0]):
                raise RuntimeError('Malformed SHA512 digest in official manifest')
            return fields[0].lower()
    raise RuntimeError('Expected ARM64 image absent from the Debian manifest')


def verify_image(path, expected):
    with path.open('rb') as stream:
        actual = hashlib.file_digest(stream, 'sha512').hexdigest()
    if actual != expected:
        raise RuntimeError('Debian image checksum mismatch; no VM was created')


def seed_files(public_key, marker):
    if '\n' in public_key.strip() or not public_key.startswith('ssh-ed25519 '):
        raise ValueError('Expected a single generated Ed25519 public key')
    user_data = """#cloud-config
hostname: brewing-iac-vm
manage_etc_hosts: true
ssh_pwauth: false
disable_root: true
users:
  - name: ansible
    groups: [sudo]
    shell: /bin/bash
    lock_passwd: true
    sudo: ["ALL=(ALL) NOPASSWD:ALL"]
    ssh_authorized_keys:
      - PUBLIC_KEY
package_update: true
packages: [python3, sudo]
write_files:
  - path: /etc/brewing-iac-rehearsal
    owner: root:root
    permissions: '0644'
    content: MARKER
final_message: "Disposable brewing ARM64 VM initialized."
"""
    user_data = user_data.replace('PUBLIC_KEY', json.dumps(public_key.strip())).replace('MARKER', json.dumps(marker+'\n'))
    meta_data = 'instance-id: '+marker+'\nlocal-hostname: brewing-iac-vm\n'
    return user_data, meta_data


def qemu_command(directory, ssh_port=2222, http_port=8080):
    def path(value):
        return str(value).replace(',', ',,')
    return ['qemu-system-aarch64', '-name', 'brewing-iac-vm',
        '-machine', 'virt', '-accel', 'tcg,thread=multi', '-cpu', 'cortex-a72',
        '-smp', '2', '-m', '4096',
        '-drive', 'if=pflash,format=raw,readonly=on,file='+path(FIRMWARE/'QEMU_EFI.fd'),
        '-drive', 'if=pflash,format=raw,file='+path(directory/'uefi-vars.fd'),
        '-drive', 'if=none,id=os,format=qcow2,file='+path(directory/'disk.qcow2'),
        '-device', 'virtio-blk-pci,drive=os,bootindex=1',
        '-drive', 'if=none,id=seed,format=raw,readonly=on,file='+path(directory/'seed.iso'),
        '-device', 'virtio-blk-pci,drive=seed',
        '-netdev', f'user,id=net0,hostfwd=tcp:127.0.0.1:{ssh_port}-:22,hostfwd=tcp:127.0.0.1:{http_port}-:80',
        '-device', 'virtio-net-pci,netdev=net0', '-device', 'virtio-rng-pci', '-nographic']


def check_ports(ports):
    for port in ports:
        with socket.socket() as probe:
            try:
                probe.bind(('127.0.0.1', port))
            except OSError as error:
                raise RuntimeError(f'Local port {port} is already in use; choose a different port') from error


def download(url, destination):
    # Official HTTPS transport plus SHA512 verifies the transfer. This does not
    # independently verify the Debian manifest's OpenPGP signature.
    run(['curl', '--fail', '--location', '--retry', '3', '--proto', '=https',
         '--proto-redir', '=https', '--output', str(destination), url])


def main():
    parser = argparse.ArgumentParser()
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--plan', action='store_true', help='Print settings without creating files or downloading')
    action.add_argument('--prepare', action='store_true', help='Download/verify image and create new private VM files')
    parser.add_argument('--directory', type=Path, default=Path.home()/'.local/share/brewing-tick-stack-vm')
    parser.add_argument('--ssh-port', type=int, default=2222)
    parser.add_argument('--http-port', type=int, default=8080)
    args = parser.parse_args()
    if not all(1024 <= value <= 65535 for value in [args.ssh_port, args.http_port]) or args.ssh_port == args.http_port:
        parser.error('Choose two distinct unprivileged ports between 1024 and 65535')
    directory = args.directory.expanduser().resolve()
    if args.plan:
        print(json.dumps({'guest': 'Debian 13 ARM64', 'ram_mib': 4096, 'emulated_cpu_count': 2,
            'disk_virtual_size': '24G', 'directory': str(directory), 'image_url': BASE_URL+IMAGE_NAME,
            'host_changes': 'Only new files in the VM directory; no package install or firewall changes',
            'boot_command': qemu_command(directory, args.ssh_port, args.http_port)}, indent=2))
        return
    if os.geteuid() == 0 or platform.machine() != 'x86_64':
        raise SystemExit('Run --prepare as your regular user on the x86_64 Arch machine.')
    missing = [name for name in TOOLS if not shutil.which(name)]
    if missing:
        raise SystemExit('Missing tools: '+', '.join(missing)+'. Follow docs/arch-vm.md first.')
    for name in ['QEMU_EFI.fd', 'QEMU_VARS.fd']:
        if not (FIRMWARE/name).is_file():
            raise SystemExit('Missing ARM64 firmware; install edk2-aarch64.')
    if directory.exists():
        raise SystemExit('VM directory already exists. Use its start.sh, or choose a new --directory; nothing overwritten.')
    directory.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(directory.parent).free < 10*1024**3:
        raise SystemExit('At least 10 GiB free disk space is required for preparation.')
    check_ports([args.ssh_port, args.http_port])
    os.umask(0o077)
    directory.mkdir(mode=0o700)
    manifest = directory/'debian-SHA512SUMS'
    download(BASE_URL+'SHA512SUMS', manifest)
    checksum = manifest_checksum(manifest.read_text())
    partial = directory/'base.qcow2.download'
    download(BASE_URL+IMAGE_NAME, partial)
    verify_image(partial, checksum)
    base = directory/'base.qcow2'
    partial.rename(base)
    info = json.loads(subprocess.check_output(['qemu-img', 'info', '--output=json', str(base)], text=True))
    if info.get('format') != 'qcow2' or info.get('backing-filename'):
        raise SystemExit('Expected a standalone qcow2 cloud image; inspect the downloaded image.')
    base.chmod(0o400)
    run(['qemu-img', 'create', '-f', 'qcow2', '-F', 'qcow2', '-b', str(base), str(directory/'disk.qcow2'), '24G'])
    shutil.copyfile(FIRMWARE/'QEMU_VARS.fd', directory/'uefi-vars.fd')
    key = directory/'ssh_key'
    run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-C', 'brewing-iac-vm-only', '-f', str(key)])
    marker = 'brewing-rehearsal-'+uuid.uuid4().hex
    user_data, meta_data = seed_files((directory/'ssh_key.pub').read_text(), marker)
    seed = directory/'seed'
    seed.mkdir(mode=0o700)
    (seed/'user-data').write_text(user_data)
    (seed/'meta-data').write_text(meta_data)
    run(['xorriso', '-as', 'mkisofs', '-quiet', '-volid', 'CIDATA', '-joliet', '-rock',
         '-output', str(directory/'seed.iso'), 'user-data', 'meta-data'], cwd=seed)
    ssh = ['ssh', '-p', str(args.ssh_port), '-i', str(key), '-o', 'IdentitiesOnly=yes',
           '-o', 'UserKnownHostsFile='+str(directory/'known_hosts'), 'ansible@127.0.0.1']
    for filename, command in [('start.sh', qemu_command(directory, args.ssh_port, args.http_port)), ('ssh.sh', ssh)]:
        suffix = ' "$@"' if filename == 'ssh.sh' else ''
        path = directory/filename
        path.write_text('#!/bin/sh\nset -eu\nexec '+shlex.join(command)+suffix+'\n')
        path.chmod(0o700)
    inventory = {'all': {'children': {'brewing': {'hosts': {'brewing_vm': {
        'ansible_host': '127.0.0.1', 'ansible_port': args.ssh_port, 'ansible_user': 'ansible',
        'ansible_ssh_private_key_file': str(key),
        'ansible_ssh_common_args': '-o IdentitiesOnly=yes -o UserKnownHostsFile='+shlex.quote(str(directory/'known_hosts')),
        'ansible_python_interpreter': '/usr/bin/python3'}}}}}}
    (directory/'inventory.json').write_text(json.dumps(inventory, indent=2))
    (directory/'rehearsal-vars.json').write_text(json.dumps({'rehearsal_vm_marker': marker,
        'rehearsal_ssh_port': args.ssh_port, 'lan_subnet': '10.0.2.0/24',
        'grafana_domain': '127.0.0.1', 'grafana_root_url': f'http://127.0.0.1:{args.http_port}/'}, indent=2))
    (directory/'image-record.json').write_text(json.dumps({'url': BASE_URL+IMAGE_NAME,
        'sha512': checksum, 'manifest_url': BASE_URL+'SHA512SUMS',
        'manifest_signature_verified': False, 'qemu': subprocess.check_output(
            ['qemu-system-aarch64', '--version'], text=True).splitlines()[0]}, indent=2))
    print('Prepared VM in '+str(directory)+'. No VM has been started.')
    print('Start in one Arch terminal: '+shlex.quote(str(directory/'start.sh')))
    print('In another, after boot: '+shlex.quote(str(directory/'ssh.sh'))+' cloud-init status --wait')
    print('Confirm its SSH host key against the local VM console on first connection.')
    print('After cloud-init finishes, run: '+shlex.quote(str(directory/'ssh.sh'))+' "uname -m; cat /etc/debian_version"')
    print('The guest should report aarch64 and Debian 13. Shut it down using ssh.sh sudo poweroff.')
    print('Do not run the deployment playbooks yet; VM state/secrets preparation is a separate step.')


if __name__ == '__main__':
    main()
