#!/usr/bin/env python3
"""Verified cold backup of the native stack; no migration or configuration edits.

Explicit --create authorizes a brief pause of the three database/collector
services. Mosquitto stays running. A systemd watchdog resumes originally active
services even if this process is interrupted. Never put the output in Git.
"""
import argparse
import base64
import datetime
import hashlib
import json
import os
from pathlib import Path
import pwd
import shlex
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
import uuid

from storage_guard import validate_storage

SERVICES = ['telegraf', 'grafana-server', 'influxdb3-core']
RESUME_ORDER = ['influxdb3-core', 'grafana-server', 'telegraf']
STATE_ROOTS = ['/var/lib/influxdb3', '/var/lib/grafana']
MAX_PAUSE = 120


def run(argv, timeout=45):
    return subprocess.run(argv, text=True, capture_output=True, timeout=timeout, check=False)


def checked(argv, timeout=45):
    result = run(argv, timeout)
    if result.returncode:
        raise RuntimeError('Command failed: '+shlex.join(argv[:3])+'; inspect private backup log')
    return result.stdout


def states():
    return {name: checked(['systemctl', 'show', name, '--property=ActiveState', '--value']).strip()
            for name in SERVICES}


def check_no_container_writers():
    containers = checked(['docker', 'ps', '-q']).split()
    protected = [Path(value).resolve() for value in STATE_ROOTS]
    for container in containers:
        mounts = json.loads(checked(['docker', 'inspect', '--format', '{{json .Mounts}}', container]))
        for mount in mounts:
            source = Path(mount['Source']).resolve()
            if mount.get('RW') and any(source == state or source in state.parents or state in source.parents
                                       for state in protected):
                raise RuntimeError('A running container can write native database state; inspect first')


def ensure_cold():
    if any(value != 'inactive' for value in states().values()):
        raise RuntimeError('Database/collector services did not remain inactive during the cold backup')
    for name in ['influxdb3', 'grafana', 'grafana-server', 'telegraf']:
        if run(['pgrep', '-x', name]).returncode != 1:
            raise RuntimeError('A database/collector process is still present or process inspection failed')
    check_no_container_writers()


def http_ready(url, timeout=45):
    until = time.monotonic()+timeout
    while time.monotonic() < until:
        try:
            with urllib.request.urlopen(url, timeout=3) as response:
                if response.status == 200:
                    return True
        except urllib.error.HTTPError as error:
            if error.code == 401:
                return True
        except OSError:
            pass
        time.sleep(1)
    return False


def resume(previous):
    errors = []
    for name in RESUME_ORDER:
        if previous[name] != 'active':
            continue
        try:
            result = run(['systemctl', 'start', name], timeout=60)
            if result.returncode:
                errors.append(name)
            elif name == 'influxdb3-core' and not http_ready('http://127.0.0.1:8181/health'):
                errors.append('InfluxDB HTTP readiness')
            elif name == 'grafana-server' and not http_ready('http://127.0.0.1:3000/api/health'):
                errors.append('Grafana HTTP readiness')
        except subprocess.TimeoutExpired:
            errors.append(name+' start timeout')
    current = states()
    if any(current[name] != previous[name] for name in SERVICES):
        errors.append('prior active/inactive states were not restored')
    return errors, current


def create_cold_archive(destination, paths, previous, max_pause_seconds=MAX_PAUSE, metadata=None, storage_check=None):
    if not 60 <= max_pause_seconds <= 1800:
        raise ValueError('Cold-copy limit must be between 60 and 1800 seconds')
    if storage_check:
        storage_check()
    metadata = {} if metadata is None else metadata
    metadata.update({'cold_archive_verified': False, 'max_pause_seconds': max_pause_seconds,
                     'watchdog_after_seconds': max_pause_seconds+30})
    watchdog = 'brewing-backup-resume-'+uuid.uuid4().hex[:12]
    active = [name for name in RESUME_ORDER if previous[name] == 'active']
    if active:
        checked(['systemd-run', '--quiet', '--collect', '--unit='+watchdog, '--on-active='+str(max_pause_seconds+30)+'s',
                 '/usr/bin/systemctl', 'start'] + active)
    print(f'Creating verified cold backup. Pausing Telegraf/Grafana/InfluxDB only; Mosquitto stays running. Cold-copy limit: {max_pause_seconds} seconds.', flush=True)
    started = time.monotonic()
    failure = None
    resumed = False
    try:
        for name in SERVICES:
            if previous[name] == 'active':
                remaining = max_pause_seconds - (time.monotonic()-started)
                if remaining <= 10:
                    raise RuntimeError('Maintenance time budget exhausted before copying')
                checked(['systemctl', 'stop', name], timeout=min(35, remaining))
        ensure_cold()
        remaining = max_pause_seconds - (time.monotonic()-started) - 10
        if remaining < 10:
            raise RuntimeError('Not enough maintenance time remains to copy state safely')
        if storage_check:
            storage_check()
        archive = destination / 'native-stack.tar'
        result = run(['tar', '--create', '--verify', '--numeric-owner', '--acls', '--xattrs',
                      '--file', str(archive), '--directory', '/'] + [value.lstrip('/') for value in paths],
                     timeout=remaining)
        (destination / 'archive.log').write_text(result.stdout+result.stderr)
        if result.returncode:
            raise RuntimeError('Cold archive creation/content verification failed; do not transfer it')
        ensure_cold()
        metadata['cold_archive_verified'] = True
    except BaseException as error:
        if isinstance(error, subprocess.TimeoutExpired):
            def text(value):
                return value.decode(errors='replace') if isinstance(value, bytes) else (value or '')
            (destination/'archive.log').write_text('Backup operation timed out.\n'+text(error.stdout)+text(error.stderr))
            failure = RuntimeError(f'Cold backup exceeded its approved {max_pause_seconds}-second window; '
                                   'the partial archive is unverified and must not be used')
        else:
            failure = error
        metadata['failure'] = {'type': type(error).__name__, 'message': str(failure)}
    finally:
        errors, current = resume(previous)
        resumed = not errors
        metadata['post_backup_services'] = current
        metadata['resume_errors'] = errors
        metadata['pause_and_resume_seconds'] = round(time.monotonic()-started, 1)
        if active and resumed:
            run(['systemctl', 'stop', watchdog+'.timer'])
        (destination / 'backup.json').write_text(json.dumps(metadata, indent=2))
        print('Service states after backup: '+json.dumps(current), flush=True)
    if failure:
        raise RuntimeError('Backup did not complete: '+str(failure)) from None
    if not resumed:
        raise RuntimeError('Service restoration needs attention; watchdog remains scheduled')
    return metadata



def backup_destination(root, requested=None, storage_mount=None, storage_uuid=None):
    if requested is None:
        if storage_mount or storage_uuid:
            raise RuntimeError('Storage identity options require --backup-root')
        parent = root/'backups-private'
        if parent.is_symlink() or parent.resolve() != parent:
            raise RuntimeError('Refusing symlink backup directory')
        return parent, None
    if not storage_mount or not storage_uuid:
        raise RuntimeError('External backup root requires a mount point and filesystem UUID')
    parent = validate_storage(storage_mount, storage_uuid, requested)
    if parent == root or parent.is_relative_to(root):
        raise RuntimeError('External backups must stay outside the public checkout')
    return parent, lambda: validate_storage(storage_mount, storage_uuid, parent)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--create', action='store_true', help='Create backup, including the brief service pause')
    parser.add_argument('--max-pause-seconds', type=int, default=MAX_PAUSE,
                        help='Explicit maximum cold-copy window, 60–1800 seconds (default: 120); startup adds time')
    parser.add_argument('--backup-root', type=Path, help='Private backup parent on an explicitly identified external filesystem')
    parser.add_argument('--storage-mount', type=Path, help='Required external mount point, e.g. /mnt/ssd')
    parser.add_argument('--storage-uuid', help='Expected external filesystem UUID')
    args = parser.parse_args()
    if not 60 <= args.max_pause_seconds <= 1800:
        parser.error('--max-pause-seconds must be between 60 and 1800')
    if not args.create or os.geteuid() != 0 or 'SUDO_UID' not in os.environ:
        raise SystemExit('Run sudo python3 scripts/backup-native.py --create after reviewing docs/backup-to-arch.md')
    root = Path(__file__).resolve().parents[1]
    parent, storage_check = backup_destination(root, args.backup_root, args.storage_mount, args.storage_uuid)
    uid, gid = int(os.environ['SUDO_UID']), int(os.environ['SUDO_GID'])
    os.umask(0o077)
    previous = states()
    if any(value not in {'active', 'inactive'} for value in previous.values()):
        raise RuntimeError('Service is failed or transitioning; inspect before backup')
    check_no_container_writers()
    required_paths = STATE_ROOTS + ['/etc/influxdb3', '/etc/grafana', '/etc/mosquitto',
        '/etc/telegraf', '/etc/nginx', '/usr/share/grafana/conf/defaults.ini']
    for value in required_paths:
        if not Path(value).exists():
            raise RuntimeError('Required backup path missing: '+value)
    if not Path('/var/lib/grafana/grafana.db').is_file():
        raise RuntimeError('Expected native SQLite Grafana state was not found')
    amount = sum(int(checked(['du', '-sb', value]).split()[0]) for value in STATE_ROOTS)
    capacity_path = args.storage_mount if storage_check else root
    if shutil.disk_usage(capacity_path).free < amount * 2 + 512 * 1024 * 1024:
        raise RuntimeError('Not enough free space for backup and later restoration test')
    if storage_check:
        storage_check()
    if parent.is_symlink():
        raise RuntimeError('Refusing symlink backup directory')
    parent.mkdir(mode=0o700, exist_ok=True)
    stat = parent.stat()
    if stat.st_uid not in {0, uid} or stat.st_mode & 0o077:
        raise RuntimeError('Backup directory must be private and owned by root or the sudo user')
    os.chown(parent, uid, gid)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    destination = parent / stamp
    destination.mkdir(mode=0o700)
    metadata = {'created_utc': stamp, 'hostname': checked(['hostname']).strip(),
                'prior_services': previous, 'estimated_state_bytes': amount,
                'mosquitto_paused': False, 'cold_archive_verified': False,
                'backup_location': str(parent)+'; off-host transfer still required',
                'storage_mount': str(args.storage_mount) if storage_check else None,
                'storage_uuid': args.storage_uuid if storage_check else None}
    units = {}
    extra = []
    for service in SERVICES + ['mosquitto', 'nginx']:
        units[service] = checked(['systemctl', 'cat', service])
        info = checked(['systemctl', 'show', service, '--property=FragmentPath,DropInPaths'])
        for line in info.splitlines():
            if '=' in line:
                extra.extend(shlex.split(line.split('=', 1)[1]))
    optional = ['/etc/default/telegraf', '/etc/default/grafana-server', '/etc/apt/sources.list.d',
                '/usr/share/keyrings/influxdata-archive.gpg', '/etc/apt/keyrings/grafana.asc',
                '/etc/apt/keyrings/docker.asc']
    metadata['omitted_optional_paths'] = [value for value in optional if not Path(value).exists()]
    paths = sorted(set(required_paths + [value for value in optional + extra if Path(value).exists()]))
    metadata['archive_paths'] = paths
    metadata['packages'] = checked(['dpkg-query', '-W', '-f=${Package} ${Version}\n',
        'influxdb3-core', 'grafana', 'telegraf', 'mosquitto', 'nginx', 'docker-ce'])
    (destination / 'effective-units.json').write_text(json.dumps(units, indent=2))
    # Capture the running Grafana's GF_* overrides as private backup inputs.
    # This protects an encryption key supplied through the process environment.
    grafana_environment = {}
    grafana_file_inputs = {}
    if previous['grafana-server'] == 'active':
        pid = int(checked(['systemctl', 'show', 'grafana-server', '--property=MainPID', '--value']))
        if pid <= 0:
            raise RuntimeError('Cannot identify the running Grafana process')
        for item in Path(f'/proc/{pid}/environ').read_bytes().split(b'\0'):
            if b'=' not in item:
                continue
            key, value = item.split(b'=', 1)
            if key.startswith(b'GF_'):
                key, value = key.decode(), value.decode()
                grafana_environment[key] = value
                if key.endswith('__FILE') and value:
                    source = Path(value)
                    if not source.is_file() or source.stat().st_size > 16*1024*1024:
                        raise RuntimeError('Grafana file environment input needs a separate backup review')
                    grafana_file_inputs[key] = {'source': value,
                        'base64': base64.b64encode(source.read_bytes()).decode()}
    (destination/'grafana-environment.json').write_text(json.dumps(
        {'environment': grafana_environment, 'file_inputs': grafana_file_inputs}, indent=2))
    public = checked(['git', '-c', 'safe.directory='+str(root), '-C', str(root),
                      'ls-files', '--cached', '--others', '--exclude-standard', '-z']).split('\0')
    public = sorted(set(value for value in public if value))
    for value in public:
        parts = Path(value).parts
        if (parts[0] in {'backups-private', 'recovery-private', 'inspection-private', 'restore-private'} or
                (parts[0] == 'secrets' and value not in {'secrets/README.md', 'secrets/runtime.env.example'})):
            raise RuntimeError('Private input appeared in Git source list; fix ignore rules before backup')
    file_list = destination / 'project-files.list'
    file_list.write_bytes(b''.join(value.encode()+b'\0' for value in public))
    checked(['tar', '--create', '--file', str(destination/'project-source.tar'), '--directory', str(root),
             '--null', '--files-from', str(file_list)], timeout=120)
    create_cold_archive(destination, paths, previous, max_pause_seconds=args.max_pause_seconds, metadata=metadata, storage_check=storage_check)
    metadata['packages_after'] = checked(['dpkg-query', '-W', '-f=${Package} ${Version}\n',
        'influxdb3-core', 'grafana', 'telegraf', 'mosquitto', 'nginx', 'docker-ce'])
    if metadata['packages_after'] != metadata['packages']:
        raise RuntimeError('Package versions changed during backup; investigate before using it')
    if storage_check:
        storage_check()
    with tarfile.open(destination/'native-stack.tar') as bundle:
        metadata['archive_members'] = sum(1 for _ in bundle)
    metadata['archive_bytes'] = (destination/'native-stack.tar').stat().st_size
    (destination/'backup.json').write_text(json.dumps(metadata, indent=2))
    (destination/'VERIFIED').write_text('GNU tar compared the cold archive against stopped source files.\n'
        'Services restored to their prior states. Verify SHA256SUMS after transfer.\n'
        'Off-host transfer and an application restore test are still required.\n')
    sums = []
    for path in sorted(destination.iterdir()):
        if path.is_file():
            with path.open('rb') as stream:
                checksum = hashlib.file_digest(stream, 'sha256').hexdigest()
            sums.append(checksum+'  '+path.name+'\n')
    (destination/'SHA256SUMS').write_text(''.join(sums))
    for path in destination.iterdir():
        os.chmod(path, 0o600)
        os.chown(path, uid, gid)
    os.chown(destination, uid, gid)
    print('Verified private backup: '+str(destination), flush=True)
    print('Pause/resume duration: '+str(metadata['pause_and_resume_seconds'])+' seconds.', flush=True)
    print('Pull this complete directory from Arch, then run sha256sum -c SHA256SUMS there.', flush=True)
    ssh_source = pwd.getpwuid(uid).pw_name+'@192.168.178.29'
    arch_directory = '$HOME/backups/brewing-tick-stack/'+stamp
    print('\nRun these commands in a LOCAL terminal on Arch, not in the SSH shell:')
    print('umask 077')
    print('mkdir -p "$HOME/backups/brewing-tick-stack"')
    print('rsync -a --info=progress2 '+shlex.quote(ssh_source+':'+str(destination)+'/')+' "'+arch_directory+'/"')
    print('cd "'+arch_directory+'"')
    print('sha256sum -c SHA256SUMS')
    print('Use your usual SSH host/alias if different from 192.168.178.29.')


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as error:
        print('Backup failed: '+str(error), file=sys.stderr)
        raise SystemExit(1)
