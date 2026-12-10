#!/usr/bin/env python3
"""Read-only host discovery; report is private and never suitable for Git."""
import datetime
import json
import os
from pathlib import Path
import re
import subprocess


def main():
    if os.geteuid() != 0:
        raise SystemExit('Run with sudo from an ordinary host terminal.')
    os.umask(0o077)
    root = Path(__file__).resolve().parents[1]
    output = root / 'inspection-private'
    if output.is_symlink():
        raise SystemExit('Refusing symlink output directory')
    output.mkdir(mode=0o700, exist_ok=True)
    if output.stat().st_uid != 0 or output.stat().st_mode & 0o077:
        raise SystemExit('Output directory must be root-owned and mode 0700')
    services = ['mosquitto', 'telegraf', 'influxdb3-core', 'grafana-server',
                'nginx', 'tailscaled', 'docker', 'ufw', 'fridge-controller']
    commands = [
        ['uname', '-a'], ['cat', '/etc/os-release'],
        ['dpkg-query', '-W', '-f=${Package} ${Version}\n', 'mosquitto',
         'telegraf', 'influxdb3-core', 'grafana', 'nginx', 'tailscale', 'docker-ce'],
        ['apt-cache', 'policy', 'mosquitto', 'telegraf', 'influxdb3-core',
         'grafana', 'nginx', 'tailscale', 'docker-ce'],
        ['ss', '-lntup'], ['ufw', 'status', 'verbose'], ['nft', 'list', 'ruleset'],
        ['tailscale', 'status', '--json'], ['tailscale', 'serve', 'status'],
        ['tailscale', 'funnel', 'status'],
        ['docker', 'version'], ['docker', 'compose', 'version'],
        ['docker', 'ps', '-a', '--format', '{{.Names}} {{.Image}} {{.Ports}}'],
        ['docker', 'network', 'ls'], ['docker', 'volume', 'ls'],
        ['podman', 'ps', '-a'], ['systemctl', 'list-timers', '--all', '--no-pager'],
        ['df', '-h', '/var/lib/influxdb3', '/var/lib/grafana'],
        ['du', '-sh', '/var/lib/influxdb3', '/var/lib/grafana'],
    ]
    for service in services:
        commands.append(['systemctl', 'show', service, '--no-pager',
                         '--property=ActiveState,SubState,UnitFileState,FragmentPath,DropInPaths,User,Group,Restart,MainPID'])
    results = []
    for command in commands:
        try:
            result = subprocess.run(command, capture_output=True, text=True,
                                    timeout=45, check=False)
            results.append(dict(command=command, code=result.returncode,
                                stdout=result.stdout, stderr=result.stderr))
        except (OSError, subprocess.TimeoutExpired) as exc:
            results.append(dict(command=command, error=str(exc)))
    files = []
    for directory in ['/etc/mosquitto', '/etc/telegraf', '/etc/grafana',
                      '/etc/nginx', '/etc/influxdb3', '/etc/apt/sources.list.d']:
        for path in sorted(Path(directory).rglob('*')):
            if not path.is_file():
                continue
            stat = path.stat()
            entry = dict(path=str(path), uid=stat.st_uid, gid=stat.st_gid,
                         mode=oct(stat.st_mode & 0o7777), size=stat.st_size)
            # Never collect credential stores, environment files or certificates.
            if (path.suffix in {'.conf', '.ini', '.yaml', '.yml', '.toml', '.list', '.sources', '.acl'}
                    and stat.st_size < 1_000_000):
                try:
                    text = path.read_text()
                    entry['text'] = '\n'.join(
                        '<REDACTED SENSITIVE LINE>' if re.search(
                            r'(?i)(password|passwd|token|secret|auth.?key|secureJsonData)', line)
                        else line for line in text.splitlines())
                except (OSError, UnicodeError) as exc:
                    entry['error'] = str(exc)
            files.append(entry)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    destination = output / (stamp + '.json')
    with destination.open('x') as stream:
        json.dump(dict(commands=results, files=files), stream, indent=2)
    print(f'Private report written to {destination}; inspect locally, do not commit.')


if __name__ == '__main__':
    main()
