#!/usr/bin/env python3
"""Apply only the isolated-copy-tested empty trailing WAL quarantine.

Requires --apply and a passing test result for the exact verified snapshot.
Preserves the empty file, all other state and the native application version.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import time

WAL = Path('/var/lib/influxdb3/data/primary-node/wal/00000028453.wal')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('test_results', type=Path)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    if os.geteuid() != 0 or 'SUDO_UID' not in os.environ or not args.apply:
        raise SystemExit('Requires sudo and explicit --apply after reviewing the tested plan.')
    root = Path(__file__).resolve().parents[1]
    test_path = args.test_results.resolve()
    snapshot = test_path.parent.parent
    if snapshot.parent != root / 'recovery-private' or test_path.name != 'results.json':
        raise RuntimeError('Unexpected test result path')
    results = json.loads(test_path.read_text())
    if results.get('passed') is not True or results.get('baseline_collision_reproduced') is not True:
        raise RuntimeError('Exact snapshot has not passed recovery tests')
    receipt_path = snapshot / 'production-recovery.json'
    if receipt_path.exists() or receipt_path.is_symlink():
        raise RuntimeError('A production recovery receipt already exists; inspect it before proceeding')
    diagnostics = json.loads((snapshot / 'diagnostics.json').read_text())
    version = subprocess.run(['/usr/bin/influxdb3', '--version'], text=True,
                             capture_output=True, check=True)
    if version.stdout != diagnostics['version']['stdout']:
        raise RuntimeError('Native InfluxDB version changed since the backup')
    archive = snapshot / 'influxdb-native.tar'
    with archive.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    if digest != (snapshot / 'SHA256SUMS').read_text().split()[0]:
        raise RuntimeError('Backup checksum mismatch')
    spec = importlib.util.spec_from_file_location('snapshot_helper', root / 'scripts/snapshot-influxdb.py')
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    helper.assert_stopped()
    expected = json.loads((snapshot / 'manifest.json').read_text())
    actual = helper.file_manifest([Path('/var/lib/influxdb3'), Path('/etc/influxdb3')])
    if actual != expected:
        raise RuntimeError('Production state changed since the verified backup; take a new snapshot')
    wal_entries = sorted(key for key in actual if key.endswith('.wal'))
    empty = [key for key in wal_entries if actual[key]['size'] == 0]
    key = str(WAL).lstrip('/')
    if empty != [key] or wal_entries[-1] != key or WAL.is_symlink():
        raise RuntimeError('The sole empty trailing WAL condition no longer holds')
    if not (test_path.parent / 'quarantine-test/quarantine' / WAL.name).is_file():
        raise RuntimeError('Test did not retain the quarantined empty file')
    # Avoid introducing a listener on a host with unexpectedly disabled ingress
    # protection. The native service retains its existing bind configuration.
    firewall = subprocess.run(['ufw', 'status'], capture_output=True, text=True,
                              env=dict(os.environ, LC_ALL='C'), check=False)
    if firewall.returncode or 'Status: active' not in firewall.stdout:
        raise RuntimeError('Expected existing UFW protection is not active')
    os.umask(0o077)
    quarantine = Path('/var/lib/influxdb3/recovery-quarantine')
    if quarantine.is_symlink():
        raise RuntimeError('Refusing symlink quarantine directory')
    quarantine.mkdir(mode=0o700, exist_ok=True)
    stat = quarantine.stat()
    if stat.st_uid != 0 or stat.st_mode & 0o077:
        raise RuntimeError('Quarantine must be root-owned and mode 0700')
    destination = quarantine / WAL.name
    if destination.exists() or destination.is_symlink():
        raise RuntimeError('Quarantine destination already exists; inspect manually')
    helper.assert_stopped()
    WAL.rename(destination)
    receipt = {'action': 'quarantined sole zero-byte trailing WAL',
               'original': str(WAL), 'quarantine': str(destination),
               'snapshot': str(snapshot), 'test_results': str(test_path),
               'backup_sha256': digest, 'started': False}
    with receipt_path.open('x') as stream:
        json.dump(receipt, stream, indent=2)
    os.chown(receipt_path, int(os.environ['SUDO_UID']), int(os.environ['SUDO_GID']))
    start = subprocess.run(['systemctl', 'start', 'influxdb3-core'], capture_output=True,
                           text=True, timeout=90, check=False)
    if start.returncode:
        raise RuntimeError('Service start failed; original empty WAL remains safely quarantined. Inspect logs.')
    until = time.monotonic() + 90
    while time.monotonic() < until:
        state = subprocess.run(['systemctl', 'is-active', 'influxdb3-core'], capture_output=True,
                               text=True, check=False)
        if state.stdout.strip() == 'failed':
            raise RuntimeError('Native service failed; inspect logs. No automatic rollback was attempted.')
        if state.stdout.strip() == 'active':
            # With authentication enabled, 401 is also evidence of a responding
            # HTTP server; authenticated queries and writer health follow.
            import urllib.error
            import urllib.request
            try:
                with urllib.request.urlopen('http://127.0.0.1:8181/health', timeout=3) as response:
                    ready = response.status == 200
            except urllib.error.HTTPError as exc:
                ready = exc.code == 401
            except (OSError, urllib.error.URLError):
                ready = False
            if ready:
                receipt['started'] = True
                receipt_path.write_text(json.dumps(receipt, indent=2))
                print('Native InfluxDB started; only the verified empty trailing WAL was quarantined.')
                print('No tokens, configuration, package versions or non-empty WALs were changed.')
                return
        time.sleep(2)
    raise RuntimeError('Service readiness timeout; inspect logs. No automatic rollback was attempted.')


if __name__ == '__main__':
    main()
