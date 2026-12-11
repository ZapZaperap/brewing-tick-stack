#!/usr/bin/env python3
"""Offline checks for schema preservation, secret hygiene and deployment gates."""
import json
from pathlib import Path
import re
import subprocess
import tempfile
import tomllib

from jinja2 import Environment, StrictUndefined
import yaml

ROOT = Path(__file__).resolve().parents[1]
env = Environment(undefined=StrictUndefined)
env.filters['to_json'] = json.dumps
variables = yaml.safe_load((ROOT / 'group_vars/all/main.yml').read_text())
assert all(variables[k] is False for k in
           ['deployment_approved', 'migration_approved', 'application_state_ready'])

for batch in ['null', '2026_10_ipa', 'quote"and\\slash']:
    rendered = env.from_string((ROOT / 'roles/telegraf/templates/telegraf.conf.j2').read_text()).render(
        **dict(variables, fermentation_batch=batch))
    config = tomllib.loads(rendered)
    consumer = config['inputs']['mqtt_consumer'][0]
    assert consumer['tags']['batch'] == batch
    assert consumer['topic_parsing'] == [{'topic': 'sensors/hydrom/+/+', 'tags': '_/_/device/metric'}]
    assert consumer['name_override'] == 'fermentation'
    output = config['outputs']['influxdb_v3'][0]
    assert output['database'] == 'telegraf'
    assert output['database_tag'] == 'influxdb_database' and output['exclude_database_tag']
    with tempfile.NamedTemporaryFile(mode='w', suffix='.conf') as target:
        target.write(rendered)
        target.flush()
        subprocess.run(['python3', str(ROOT / 'roles/telegraf/files/validate-telegraf.py'), target.name], check=True)

dashboards = list((ROOT / 'docker/grafana/dashboards').glob('*.json'))
assert {p.stem for p in dashboards} == {'adpnqvv', '652d5d20', 'adtls6d'}, 'Expected all three observed dashboard exports'
has_batch = False
for path in dashboards:
    doc = json.loads(path.read_text())
    assert doc['apiVersion'] == 'dashboard.grafana.app/v2'
    assert doc['metadata']['name'] == path.stem
    assert doc['spec']['elements'], 'Missing panels'
    for variable in doc['spec']['variables']:
        if variable['spec']['name'] == 'Batch':
            query = variable['spec']['query']['spec']['query']
            assert "INTERVAL '2 days'" in query and 'FROM fermentation' in query
            has_batch = True
assert has_batch, 'Missing working fermentation batch selector'

compose = yaml.safe_load((ROOT / 'docker/compose.yml').read_text())
for service in compose['services'].values():
    assert '@sha256:' in service['image'] and ':latest' not in service['image']
    assert all(port.startswith('127.0.0.1:') for port in service['ports'])
    assert service['restart'] == 'unless-stopped' and service['healthcheck']
    for volume in service.get('volumes', []):
        assert volume['bind']['create_host_path'] is False

# Check all public source artifacts against known private literal secrets.
known = []
private = ROOT / 'secrets'
if (private / 'mqtt.json').exists():
    known.append(json.loads((private / 'mqtt.json').read_text())['mqtt_password'])
for name in ['telegraf-original.env', 'fridge.env', 'runtime.env']:
    if (private / name).exists():
        for line in (private / name).read_text().splitlines():
            if '=' in line and not line.startswith('#'):
                key, value = line.split('=', 1)
                if any(part in key.upper() for part in ['TOKEN', 'PASSWORD']):
                    known.append(value.strip().strip('"'))
public_paths = subprocess.run(['git', 'ls-files', '--cached', '--others', '--exclude-standard', '-z'],
                              cwd=ROOT, capture_output=True, check=True).stdout.decode().split('\0')
for relative in public_paths:
    if not relative:
        continue
    path = ROOT / relative
    if not path.is_file():
        continue
    data = path.read_bytes()
    for secret in known:
        assert not (len(secret) >= 8 and secret.encode() in data), f'Credential leak: {path.relative_to(ROOT)}'
print('Offline schema, dashboard, exposure, deployment-gate and known-secret checks passed.')
