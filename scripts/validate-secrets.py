#!/usr/bin/env python3
"""Check controller input format without printing secrets."""
import json
from pathlib import Path
import re
import sys

root = Path(sys.argv[1])
password = json.loads((root / 'mqtt.json').read_text())['mqtt_password']
assert isinstance(password, str) and password, 'Missing MQTT password'
assert all(ord(char) >= 32 and ord(char) != 127 for char in password), 'Unsupported MQTT control character'
assert (root / 'grafana-secret-key').read_text(), 'Missing Grafana encryption key'
token = (root / 'influx-health-token').read_text().strip()
assert re.fullmatch(r'[A-Za-z0-9_+=./-]+', token), 'Invalid health token format'
assert not token.startswith('REPLACE_'), 'Placeholder health token'
runtime = {}
for line in (root / 'runtime.env').read_text().splitlines():
    if line and not line.startswith('#'):
        key, value = line.split('=', 1)
        runtime[key] = value
for key in ['GRAFANA_FERMENTATION_TOKEN', 'GRAFANA_FRIDGE_TOKEN', 'GF_SERVER_DOMAIN', 'GF_SERVER_ROOT_URL']:
    value = runtime.get(key, '')
    assert value and not value.startswith('REPLACE_'), 'Missing runtime input'
for name in ['mqtt.json', 'mosquitto.passwd', 'telegraf-original.env', 'fridge.env',
             'grafana-secret-key', 'influx-health-token', 'runtime.env']:
    path = root / name
    assert path.is_file() and not path.is_symlink(), 'Expected regular private input'
    assert path.stat().st_mode & 0o077 == 0, 'Private inputs must not be group/world accessible'
print('Private input formats and permissions verified.')
