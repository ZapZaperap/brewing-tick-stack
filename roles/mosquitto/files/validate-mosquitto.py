#!/usr/bin/env python3
"""Validate config inside a private network namespace, never on live ports.

Mosquitto 2.0.21 has no config-test flag. Starting the candidate with unshare
checks the real parser and referenced password/ACL files. Network and mount
namespaces isolate the listener and filesystem writes. No traffic is generated.
"""
import subprocess
import sys

if len(sys.argv) != 2:
    raise SystemExit('usage: validate-brewing-mosquitto CONFIG')
command = [
    'systemd-run', '--quiet', '--wait', '--pipe', '--collect',
    '--property=PrivateNetwork=yes', '--property=ProtectSystem=strict',
    '--property=RuntimeMaxSec=3',
    '/usr/sbin/mosquitto', '-c', sys.argv[1], '-v',
]
result = subprocess.run(command, text=True, capture_output=True, timeout=20, check=False)
output = result.stdout + result.stderr
if 'mosquitto version' in output and ' running' in output and 'Error:' not in output:
    raise SystemExit(0)
print(output, file=sys.stderr)
raise SystemExit(1)
