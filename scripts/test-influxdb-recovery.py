#!/usr/bin/env python3
"""Reproduce/test the empty-tail WAL incident on private archive copies only.

Never mounts native state or connects to the host network. Auth is disabled
only inside these disposable isolated containers. All writes affect test copies.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile
import time
import uuid

IMAGE = 'influxdb:3.11.2-core@sha256:954889ddc239d076f5a2accc480561cb511e3991f1955cfc1fb20d12d1321514'
WAL = 'var/lib/influxdb3/data/primary-node/wal/00000028453.wal'
PROBE = 'iac_recovery_probe'


def command(args, timeout=60):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)


def required(args, timeout=60):
    result = command(args, timeout)
    if result.returncode:
        raise RuntimeError(f'{args[:3]} failed: {result.stderr[:500]}')
    return result.stdout


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('snapshot', type=Path)
    args = parser.parse_args()
    snapshot = args.snapshot.resolve()
    root = Path(__file__).resolve().parents[1]
    if snapshot.parent != root / 'recovery-private' or not (snapshot / 'VERIFIED').is_file():
        raise RuntimeError('Expected a verified private snapshot inside this checkout')
    archive = snapshot / 'influxdb-native.tar'
    with archive.open('rb') as source:
        checksum = hashlib.file_digest(source, 'sha256').hexdigest()
    if checksum != (snapshot / 'SHA256SUMS').read_text().split()[0]:
        raise RuntimeError('Snapshot checksum mismatch')
    manifest = json.loads((snapshot / 'manifest.json').read_text())
    wal = sorted(key for key in manifest if key.endswith('.wal'))
    empty = [key for key in wal if manifest[key]['size'] == 0]
    if empty != [WAL] or wal[-1] != WAL:
        raise RuntimeError('The expected sole empty trailing WAL condition does not hold')
    os.umask(0o077)
    workspace = snapshot / ('test-' + uuid.uuid4().hex)
    workspace.mkdir(mode=0o700)
    outcomes = {}
    names = []

    def make_copy(label, quarantine):
        target = workspace / label
        target.mkdir(mode=0o700)
        with tarfile.open(archive) as bundle:
            # Native Python venv symlinks point outside the archive. Recreate
            # runtime dependencies inside the image; never follow host links.
            members = [member for member in bundle
                       if not member.name.startswith('var/lib/influxdb3/plugins/.venv')]
            bundle.extractall(target, members=members, filter='data')
        if quarantine:
            bad = target / WAL
            if bad.stat().st_size != 0:
                raise RuntimeError('Unexpected non-empty WAL in test copy')
            (target / 'quarantine').mkdir(mode=0o700)
            bad.rename(target / 'quarantine' / bad.name)
        return target

    def start(target, label):
        name = 'brewing-recovery-' + uuid.uuid4().hex
        names.append(name)
        state = target / 'var/lib/influxdb3'
        required(['docker', 'run', '--detach', '--name', name, '--network', 'none',
                  '--user', f'{os.getuid()}:{os.getgid()}', '--cap-drop', 'ALL',
                  '--security-opt', 'no-new-privileges:true', '--cpus', '2',
                  '--mount', f'type=bind,source={state},target=/var/lib/influxdb3',
                  IMAGE, 'influxdb3', 'serve', '--node-id=primary-node', '--object-store=file',
                  '--data-dir=/var/lib/influxdb3/data', '--plugin-dir=/var/lib/influxdb3/plugins',
                  '--query-file-limit=2000', '--without-auth'])
        until = time.monotonic() + 150
        while time.monotonic() < until:
            status = required(['docker', 'inspect', '--format', '{{.State.Running}}', name]).strip()
            if status != 'true':
                logs = required(['docker', 'logs', name])
                (workspace / (label + '-startup.log')).write_text(logs)
                raise RuntimeError(f'{label} exited before health; inspect private logs')
            health = command(['docker', 'exec', name, 'curl', '--fail', '--silent',
                              '--max-time', '3', 'http://127.0.0.1:8181/health'])
            if health.returncode == 0:
                return name
            time.sleep(2)
        raise RuntimeError(f'{label} readiness timeout')

    def query(name, database, sql):
        body = json.dumps({'db': database, 'q': sql, 'format': 'json'})
        result = command(['docker', 'exec', name, 'curl', '--fail-with-body', '--silent',
                          '--show-error', '--max-time', '45', '-H', 'Content-Type: application/json',
                          '--data-binary', body, 'http://127.0.0.1:8181/api/v3/query_sql'])
        if result.returncode:
            return {'error': result.stdout[:1500], 'code': result.returncode}
        return json.loads(result.stdout)

    def history(name):
        result = {}
        for database, table in [('telegraf', 'fermentation'), ('telegraf', 'mqtt_consumer'),
                                ('fridge', 'fridge_temperature'), ('fridge', 'fridge_shelly'),
                                ('fridge', 'fridge_controller')]:
            for label, start_time, end_time in [('october', '2026-10-22', '2026-10-23'),
                                                ('november', '2026-11-04', '2026-11-06')]:
                sql = (f'SELECT count(*) AS n, min(time) AS first, max(time) AS last FROM "{table}" '
                       f"WHERE time >= '{start_time}T00:00:00Z' AND time < '{end_time}T00:00:00Z'")
                result[database + '.' + table + '.' + label] = query(name, database, sql)
        return result

    def write(name, value):
        result = command(['docker', 'exec', name, 'curl', '--fail-with-body', '--silent',
                          '--show-error', '--max-time', '30', '--data-binary',
                          f'{PROBE},source=isolated_copy value={value}i',
                          'http://127.0.0.1:8181/api/v3/write_lp?db=telegraf&precision=nanosecond'])
        return {'code': result.returncode, 'response': result.stdout[:1000]}

    def stop(name, label):
        command(['docker', 'stop', '--time', '45', name], timeout=60)
        logs = command(['docker', 'logs', name])
        (workspace / (label + '.log')).write_text(logs.stdout + logs.stderr)
        required(['docker', 'rm', name])
        names.remove(name)

    try:
        baseline = make_copy('baseline', False)
        name = start(baseline, 'baseline')
        outcomes['baseline_history'] = history(name)
        outcomes['baseline_write'] = write(name, 1)
        time.sleep(3)
        outcomes['baseline_running_after_write'] = required(
            ['docker', 'inspect', '--format', '{{.State.Running}}', name]).strip()
        baseline_logs = command(['docker', 'logs', name])
        log_text = baseline_logs.stdout + baseline_logs.stderr
        outcomes['baseline_collision_reproduced'] = 'already exists' in log_text and '28453' in log_text
        stop(name, 'baseline')
        if not outcomes['baseline_collision_reproduced']:
            raise RuntimeError('Baseline did not reproduce expected collision; do not infer a repair')
        print('Unchanged snapshot reproduces WAL collision.', flush=True)

        repaired = make_copy('quarantine-test', True)
        name = start(repaired, 'quarantine-test')
        outcomes['recovered_history'] = history(name)
        if outcomes['baseline_history'] != outcomes['recovered_history']:
            raise RuntimeError('Historical query results differ after test-copy quarantine')
        successful = [value for value in outcomes['recovered_history'].values() if isinstance(value, list)]
        if not successful or not any(row.get('n', 0) > 0 for value in successful for row in value):
            raise RuntimeError('No non-empty historical query verified')
        outcomes['recovered_write'] = write(name, 2)
        if outcomes['recovered_write']['code']:
            raise RuntimeError('Write failed after test-copy quarantine')
        outcomes['probe_before_restart'] = query(name, 'telegraf', f'SELECT count(*) AS n FROM {PROBE}')
        if outcomes['probe_before_restart'] != [{'n': 1}]:
            raise RuntimeError('Written probe row not queryable')
        stop(name, 'quarantine-test-first-run')

        name = start(repaired, 'quarantine-test-restart')
        outcomes['probe_after_restart'] = query(name, 'telegraf', f'SELECT count(*) AS n FROM {PROBE}')
        outcomes['history_after_restart'] = history(name)
        if outcomes['probe_after_restart'] != [{'n': 1}]:
            raise RuntimeError('Probe did not survive clean restart')
        if outcomes['history_after_restart'] != outcomes['baseline_history']:
            raise RuntimeError('Historical results differ after restart')
        outcomes['second_write'] = write(name, 3)
        if outcomes['second_write']['code']:
            raise RuntimeError('Second write failed after restart')
        stop(name, 'quarantine-test-second-run')
        outcomes['passed'] = True
        print('Test-copy quarantine preserves sampled history and restores durable writes across restart.', flush=True)
    finally:
        for name in names:
            command(['docker', 'stop', '--time', '30', name], timeout=45)
            logs = command(['docker', 'logs', name])
            (workspace / (name + '.log')).write_text(logs.stdout + logs.stderr)
            command(['docker', 'rm', name])
        (workspace / 'results.json').write_text(json.dumps(outcomes, indent=2))
        print(f'Private test results: {workspace}', flush=True)


if __name__ == '__main__':
    main()
