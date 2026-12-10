#!/usr/bin/env python3
"""Validate Compose with synthetic secrets in a temporary directory; never start."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='brewing-compose-check-') as directory:
    target = Path(directory) / 'stack'
    shutil.copytree(root / 'docker', target)
    (target / 'storage-identity').write_text('synthetic-storage-identity\n')
    (target / 'private').mkdir()
    for name in ['grafana-secret-key', 'influx-health-token']:
        (target / 'private' / name).write_text('synthetic-test-value')
    (target / 'runtime.env').write_text(
        'GRAFANA_FERMENTATION_TOKEN=synthetic-test-value\n'
        'GRAFANA_FRIDGE_TOKEN=synthetic-test-value\n')
    for path in ['state/influxdb3/data', 'state/influxdb3/plugins', 'state/grafana']:
        (target / path).mkdir(parents=True, exist_ok=True)
    compose_environment = {key: value for key, value in os.environ.items()
                           if not key.startswith('BREWING_')}
    for overrides, identities, grace in [
        ('', {'grafana': '103:106', 'influxdb': '999:985'}, '1m0s'),
        ('BREWING_GRAFANA_UID=20103\nBREWING_GRAFANA_GID=20103\n'
         'BREWING_INFLUXDB_UID=20999\nBREWING_INFLUXDB_GID=20999\n'
         'BREWING_HEALTH_START_PERIOD=360s\n',
         {'grafana': '20103:20103', 'influxdb': '20999:20999'}, '6m0s'),
    ]:
        settings = target / 'container-identities.env'
        settings.write_text(overrides)
        result = subprocess.run(
            ['docker', 'compose', '--project-directory', str(target), '--env-file',
             str(settings), 'config', '--format', 'json'], check=True,
            capture_output=True, text=True, env=compose_environment)
        services = json.loads(result.stdout)['services']
        for name, identity in identities.items():
            guard = next(v for v in services[name]['volumes']
                         if v['target'] == '/etc/brewing-storage-identity')
            assert guard['read_only'] and not guard['bind']['create_host_path']
            assert services[name]['user'] == identity
            assert services[name]['healthcheck']['start_period'] == grace
print('Compose configuration is valid; no containers started.')
