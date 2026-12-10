#!/usr/bin/env python3
"""Back up an already-stopped native InfluxDB; never stop/start/repair it.

The backup is private but readable by the invoking sudo user, allowing local
analysis of copies without granting this agent ongoing root access.
"""
import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile


def run(argv):
    return subprocess.run(argv, text=True, capture_output=True, timeout=45, check=False)


def assert_stopped():
    status = run(['systemctl', 'show', 'influxdb3-core', '--property=ActiveState', '--value'])
    if status.returncode or status.stdout.strip() != 'inactive':
        raise RuntimeError('InfluxDB must already be inactive; no services were changed')
    processes = run(['pgrep', '-x', 'influxdb3'])
    if processes.returncode != 1:
        raise RuntimeError('InfluxDB process exists or process inspection failed')
    containers = run(['docker', 'ps', '-q'])
    if containers.returncode:
        raise RuntimeError('Cannot verify Docker workload mounts')
    for container in containers.stdout.split():
        info = run(['docker', 'inspect', '--format', '{{json .Mounts}}', container])
        if info.returncode:
            raise RuntimeError('Docker mount inspection failed')
        for mount in json.loads(info.stdout):
            source = Path(mount['Source']).resolve()
            state = Path('/var/lib/influxdb3').resolve()
            if mount.get('RW') and (source == state or source in state.parents or state in source.parents):
                raise RuntimeError('A running container has write access to InfluxDB state')


def digest(stream):
    result = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b''):
        result.update(block)
    return result.hexdigest()


def file_manifest(paths):
    entries = {}
    for parent in paths:
        for path in sorted(parent.rglob('*')):
            stat = path.lstat()
            if path.is_symlink():
                entries[str(path).lstrip('/')] = {'symlink': os.readlink(path)}
            elif path.is_file():
                with path.open('rb') as stream:
                    checksum = digest(stream)
                entries[str(path).lstrip('/')] = dict(size=stat.st_size, mtime_ns=stat.st_mtime_ns,
                    uid=stat.st_uid, gid=stat.st_gid, mode=oct(stat.st_mode & 0o7777), sha256=checksum)
    return entries


def main():
    if os.geteuid() != 0 or 'SUDO_UID' not in os.environ:
        raise SystemExit('Run with sudo as the checkout owner.')
    uid, gid = int(os.environ['SUDO_UID']), int(os.environ['SUDO_GID'])
    root = Path(__file__).resolve().parents[1]
    os.umask(0o077)
    parent = root / 'recovery-private'
    if parent.is_symlink():
        raise RuntimeError('Refusing symlink output directory')
    parent.mkdir(mode=0o700, exist_ok=True)
    if parent.stat().st_uid not in {0, uid} or parent.stat().st_mode & 0o077:
        raise RuntimeError('Private output directory has unsafe ownership or permissions')
    os.chown(parent, uid, gid)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    destination = parent / stamp
    destination.mkdir(mode=0o700)
    assert_stopped()
    sources = [Path('/var/lib/influxdb3'), Path('/etc/influxdb3')]
    if shutil.disk_usage(root).free < 512 * 1024 * 1024:
        raise RuntimeError('Insufficient free space for a verified snapshot')
    before = file_manifest(sources)
    total = sum(entry.get('size', 0) for entry in before.values())
    if shutil.disk_usage(root).free < total * 3 + 128 * 1024 * 1024:
        raise RuntimeError('Insufficient space for backup plus isolated recovery copy')
    archive = destination / 'influxdb-native.tar'
    tar = subprocess.run(['tar', '--numeric-owner', '--acls', '--xattrs', '-cpf', str(archive),
                          '--directory=/', 'var/lib/influxdb3', 'etc/influxdb3'],
                         text=True, capture_output=True, timeout=300, check=False)
    if tar.returncode:
        raise RuntimeError('Archive failed; snapshot is not verified: '+tar.stderr)
    after = file_manifest(sources)
    assert_stopped()
    if before != after:
        raise RuntimeError('Source files changed during backup; snapshot is not verified')
    checked = set()
    with tarfile.open(archive) as bundle:
        for member in bundle:
            key = member.name.rstrip('/')
            expected = before.get(key)
            if member.isfile():
                if expected is None or digest(bundle.extractfile(member)) != expected.get('sha256'):
                    raise RuntimeError('Archive content verification failed')
                if (member.uid, member.gid, member.mode & 0o7777) != (
                        expected['uid'], expected['gid'], int(expected['mode'], 8)):
                    raise RuntimeError('Archive ownership/mode verification failed')
                checked.add(key)
            elif member.issym():
                if expected is None or member.linkname != expected.get('symlink'):
                    raise RuntimeError('Archive symlink verification failed')
                checked.add(key)
            elif member.islnk():
                raise RuntimeError('Hard-linked state needs separate manual verification')
    if checked != set(before):
        raise RuntimeError('Archive member coverage verification failed')
    diagnostics = {}
    for name, command in {
        'unit': ['systemctl', 'cat', 'influxdb3-core'],
        'status': ['systemctl', 'show', 'influxdb3-core'],
        'journal': ['journalctl', '-u', 'influxdb3-core', '-n', '300', '--no-pager'],
        'version': ['/usr/bin/influxdb3', '--version'],
        'mount': ['findmnt', '-T', '/var/lib/influxdb3'],
    }.items():
        result = run(command)
        diagnostics[name] = dict(code=result.returncode, stdout=result.stdout, stderr=result.stderr)
    (destination / 'diagnostics.json').write_text(json.dumps(diagnostics, indent=2))
    (destination / 'manifest.json').write_text(json.dumps(before, indent=2))
    with archive.open('rb') as stream:
        checksum = digest(stream)
    (destination / 'SHA256SUMS').write_text(checksum+'  influxdb-native.tar\n')
    (destination / 'VERIFIED').write_text('Source stable and archive contents match every captured file.\n'
        'Local safety copy only: not an off-host backup or a restore test.\n')
    for path in destination.iterdir():
        os.chmod(path, 0o600)
        os.chown(path, uid, gid)
    os.chown(destination, uid, gid)
    print(f'Verified private snapshot: {destination}')
    print('No production files or service state changed. Keep the snapshot out of Git.')


if __name__ == '__main__':
    main()
