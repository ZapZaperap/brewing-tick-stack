#!/usr/bin/env python3
"""Copy private artifacts to SSD, or explicitly remove SD copies after fresh verification."""
import argparse
import datetime
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import uuid

ROOT = Path(__file__).resolve().parents[1]
DIRECTORIES = ('backups-private', 'recovery-private', 'restore-private')
SSD = Path('/mnt/ssd')
SSD_UUID = '325b958e-06c4-4d4b-8cc7-7982b90fd67f'


def run(argv, timeout=1800):
    return subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)


def copy_tree(source, destination, log):
    result = run(['rsync', '-aHAXx', '--numeric-ids', '--', str(source)+'/', str(destination)+'/'])
    log.write_text(result.stdout+result.stderr)
    if result.returncode:
        raise RuntimeError('Copy incomplete; inspect the private rsync log. Sources were retained.')


def verify_tree(source, destination, log):
    # --delete is confined to this dry run: unexpected destination entries are mismatches.
    result = run(['rsync', '-aHAXx', '--numeric-ids', '--checksum', '--dry-run',
                  '--delete', '--itemize-changes', '--', str(source)+'/', str(destination)+'/'])
    log.write_text(result.stdout+result.stderr)
    if result.returncode or result.stdout.strip():
        raise RuntimeError('Copy differs from source; inspect the private verification log. Sources were retained.')


def confirm_mount():
    result = run(['findmnt', '-rn', '--mountpoint', str(SSD), '--output', 'UUID'], timeout=15)
    if result.returncode or result.stdout.strip() != SSD_UUID:
        raise RuntimeError('Expected SSD filesystem is not mounted at /mnt/ssd')
    if SSD.is_symlink() or SSD.stat().st_dev == ROOT.stat().st_dev:
        raise RuntimeError('SSD must be a separate mounted filesystem, not a symlink or SD directory')


def no_container_writers(sources):
    result = run(['docker', 'ps', '-q'], timeout=30)
    if result.returncode:
        raise RuntimeError('Cannot inspect running container mounts; refusing artifact transfer')
    for container in result.stdout.split():
        result = run(['docker', 'inspect', '--format', '{{json .Mounts}}', container], timeout=30)
        if result.returncode:
            raise RuntimeError('Container inspection failed')
        for mount in json.loads(result.stdout):
            if not mount.get('RW'):
                continue
            origin = Path(mount['Source']).resolve()
            if any(origin == source or origin in source.parents or source in origin.parents
                   for source in sources):
                raise RuntimeError('A running container can write the artifact trees; stop the rehearsal first')



def remove_verified_sources(destination):
    expected_parent = SSD/'brewing-tick-stack-artifacts'
    if (expected_parent.is_symlink() or destination.is_symlink()
            or destination.parent != expected_parent or not destination.is_dir()):
        raise RuntimeError('Expected a real verified transfer directory on the SSD')
    report = destination/'transfer-report.json'
    if report.is_symlink() or not report.is_file():
        raise RuntimeError('Expected regular transfer report')
    metadata = json.loads(report.read_text())
    if (metadata.get('source') != str(ROOT) or metadata.get('destination') != str(destination)
            or metadata.get('ssd_uuid') != SSD_UUID
            or metadata.get('transfer_verified') is not True
            or metadata.get('source_copies_retained') is not True
            or metadata.get('verified_directories') != list(DIRECTORIES)):
        raise RuntimeError('Transfer report does not authorize these exact source trees')
    if metadata.get('cleanup_started'):
        raise RuntimeError('Prior cleanup was started; inspect its report instead of rerunning blindly')
    sources = [ROOT/name for name in DIRECTORIES]
    for source in sources:
        if source.is_symlink() or not source.is_dir() or source.stat().st_mode & 0o077:
            raise RuntimeError('Expected real private source directory: '+source.name)
        copied = destination/source.name
        if copied.is_symlink() or not copied.is_dir() or copied.stat().st_mode & 0o077:
            raise RuntimeError('Expected real private SSD copy: '+source.name)
        if source.stat().st_dev != ROOT.stat().st_dev:
            raise RuntimeError('Source is not on the project filesystem')
        for directory, children, files in os.walk(source, followlinks=False):
            if Path(directory).stat().st_dev != source.stat().st_dev or os.path.ismount(directory):
                raise RuntimeError('Mount beneath source tree; refusing cleanup')
    confirm_mount()
    no_container_writers(sources)
    # Compare ALL trees before deleting anything. Never repair mismatches here.
    for source in sources:
        confirm_mount()
        verify_tree(source, destination/source.name, destination/(source.name+'-cleanup-verify.log'))
        print('Fresh checksum/metadata comparison passed: '+source.name, flush=True)
    metadata.update(cleanup_started=True, removed_source_directories=[], source_copies_retained=False)
    report.write_text(json.dumps(metadata, indent=2)+'\n')
    for source in sources:
        confirm_mount()
        # Preserve the top-level private directory and its ownership/mode.
        for child in source.iterdir():
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
            else:
                child.unlink()
        metadata['removed_source_directories'].append(source.name)
        report.write_text(json.dumps(metadata, indent=2)+'\n')
        print('Removed SD contents only: '+source.name, flush=True)
    metadata['cleanup_complete'] = True
    report.write_text(json.dumps(metadata, indent=2)+'\n')
    print('SSD artifact contents retained; empty private SD directories retained.', flush=True)
    print('Cleanup report: '+str(report), flush=True)
    print(f'SD free space now: {shutil.disk_usage(ROOT).free/1024**3:.2f} GiB', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument('--copy', action='store_true',
                         help='Copy and verify only; source copies stay intact')
    actions.add_argument('--remove-source', metavar='TRANSFER_ID',
                         help='Reverify all copies, then remove only the three SD artifact trees')
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise SystemExit('Run with sudo to preserve root-owned private artifacts and metadata.')
    if not shutil.which('rsync'):
        raise SystemExit('rsync is required')
    os.umask(0o077)
    confirm_mount()
    if args.remove_source:
        if not re.fullmatch(r'[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}', args.remove_source):
            raise RuntimeError('Expected a transfer ID, not a path')
        remove_verified_sources(SSD/'brewing-tick-stack-artifacts'/args.remove_source)
        return
    sources = [ROOT/name for name in DIRECTORIES]
    for source in sources:
        if source.is_symlink() or not source.is_dir():
            raise RuntimeError('Expected existing real private directory: '+source.name)
        if source.stat().st_mode & 0o077:
            raise RuntimeError('Source artifact directory is not private: '+source.name)
        device = source.stat().st_dev
        for directory, children, files in os.walk(source, followlinks=False):
            if Path(directory).stat().st_dev != device:
                raise RuntimeError('Nested mount in artifact tree; inspect before copying')
    no_container_writers(sources)
    measured = run(['du', '-sx', '-B1', '--', *map(str, sources)], timeout=300)
    if measured.returncode:
        raise RuntimeError('Cannot measure complete artifact trees')
    required = sum(int(line.split()[0]) for line in measured.stdout.splitlines())
    if shutil.disk_usage(SSD).free < required*1.2 + 256*1024**2:
        raise RuntimeError('Insufficient SSD space including transfer headroom')
    owner = int(os.environ.get('SUDO_UID', '0'))
    group = int(os.environ.get('SUDO_GID', '0'))
    parent = SSD/'brewing-tick-stack-artifacts'
    if parent.is_symlink():
        raise RuntimeError('Refusing symlink artifact destination')
    parent.mkdir(mode=0o700, exist_ok=True)
    if parent.stat().st_mode & 0o077 or parent.stat().st_uid not in {0, owner}:
        raise RuntimeError('Artifact destination must have private ownership and mode 0700')
    os.chown(parent, owner, group)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    destination = parent/(stamp+'-'+uuid.uuid4().hex[:8])
    destination.mkdir(mode=0o700)
    os.chown(destination, owner, group)
    report = destination/'transfer-report.json'
    metadata = {'source': str(ROOT), 'destination': str(destination), 'ssd_uuid': SSD_UUID,
                'source_allocated_bytes': required, 'verified_directories': [],
                'transfer_verified': False, 'source_copies_retained': True,
                'note': 'Transfer verification does not make old incomplete backups valid.'}
    try:
        print('Copying old artifacts only; no services will be paused.', flush=True)
        for source in sources:
            confirm_mount()
            copy_tree(source, destination/source.name, destination/(source.name+'-copy.log'))
        for source in sources:
            confirm_mount()
            verify_tree(source, destination/source.name, destination/(source.name+'-verify.log'))
            metadata['verified_directories'].append(source.name)
            print('Content and rsync metadata verification passed: '+source.name, flush=True)
        metadata['transfer_verified'] = True
    finally:
        report.write_text(json.dumps(metadata, indent=2)+'\n')
        os.chown(report, owner, group)
        report.chmod(0o600)
        print('Private transfer report: '+str(report), flush=True)
        print('All SD source copies are retained. No cleanup was performed.', flush=True)


if __name__ == '__main__':
    main()
