#!/usr/bin/env python3
"""Verify cold staged copies; --ready creates the marker only after all checks pass."""
import argparse
import os
from pathlib import Path
import subprocess
from storage_guard import validate_storage

ROOT = Path(__file__).resolve().parents[1]
STAGE = Path('/mnt/ssd/brewing-tick-stack')
UUID = '325b958e-06c4-4d4b-8cc7-7982b90fd67f'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ready', action='store_true')
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise SystemExit('Run with sudo to read the protected database files.')
    os.umask(0o077)
    validate_storage('/mnt/ssd', UUID, STAGE)
    states = subprocess.run(
        ['systemctl', 'is-active', 'telegraf', 'grafana-server', 'influxdb3-core'],
        capture_output=True, text=True, check=False).stdout.split()
    if states != ['inactive', 'inactive', 'inactive']:
        raise RuntimeError('All three native writer services must remain inactive')
    ids = subprocess.check_output(['docker', 'ps', '-q', '--filter',
        'label=com.docker.compose.project=brewing-tick-stack'], text=True)
    if ids.strip():
        raise RuntimeError('Replacement containers must not run during copy verification')
    private = ROOT/'secrets'
    if private.is_symlink() or private.stat().st_mode & 0o077:
        raise RuntimeError('Expected private controller directory')
    for name, source, relative, owner in [
        ('data', Path('/var/lib/influxdb3/data'), 'influxdb3/data', (999, 985)),
        ('plugins', Path('/var/lib/influxdb3/plugins'), 'influxdb3/plugins', (999, 985)),
        ('grafana', Path('/var/lib/grafana'), 'grafana', (103, 106)),
    ]:
        target = STAGE/'state'/relative
        if not source.is_dir() or not target.is_dir() or source.is_symlink() or target.resolve() != target:
            raise RuntimeError('Expected real source/target directories: '+name)
        command = ['rsync', '-aHAXnic', '--numeric-ids', '--delete']
        if name == 'plugins':
            command.append('--exclude=/.venv/')
        command += ['--', str(source)+'/', str(target)+'/']
        result = subprocess.run(command, capture_output=True, text=True, timeout=180, check=False)
        log = private/('stage-verify-'+name+'.log')
        if log.is_symlink():
            raise RuntimeError('Refusing symlink verification log')
        log.write_text(result.stdout+result.stderr)
        log.chmod(0o600)
        os.chown(log, ROOT.stat().st_uid, ROOT.stat().st_gid)
        if result.returncode or result.stdout.strip():
            raise RuntimeError('Copy differs for '+name+'; no deletions performed; inspect private '+str(log))
        info = target.stat()
        if (info.st_uid, info.st_gid) != owner:
            raise RuntimeError('Unexpected staged owner: '+name)
        print(name+': checksum/metadata/ownership match; no files deleted', flush=True)
    code = "import sqlite3; c=sqlite3.connect('file:/mnt/ssd/brewing-tick-stack/state/grafana/grafana.db?mode=ro',uri=True); assert c.execute('PRAGMA integrity_check').fetchall()==[('ok',)]; c.close(); print('Grafana SQLite integrity: ok')"
    def grafana_identity():
        os.setgroups([])
        os.setgid(106)
        os.setuid(103)
    subprocess.run(['/usr/bin/python3', '-c', code], check=True, timeout=30, preexec_fn=grafana_identity)
    if args.ready:
        validate_storage('/mnt/ssd', UUID, STAGE)
        marker = STAGE/'state-restored'
        if marker.is_symlink():
            raise RuntimeError('Refusing symlink state marker')
        marker.write_text('Cold native state verified during approved 2026-12-11 cutover.\n')
        marker.chmod(0o600)
        print('State-restored marker created. No containers started; native originals unchanged.')
    print('STAGE VERIFIED')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        raise SystemExit('Verification stopped: '+str(error)) from None
