#!/usr/bin/env python3
"""Test images with tmpfs state, no network or host ports, and synthetic secrets."""
from pathlib import Path
import argparse
import json
import subprocess
import uuid
import yaml

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument('--service', choices=['influxdb', 'grafana', 'all'], default='all')
args = parser.parse_args()
services = yaml.safe_load((root / 'docker/compose.yml').read_text())['services']
common = ['docker', 'run', '--rm', '--network', 'none', '--cap-drop', 'ALL',
          '--security-opt', 'no-new-privileges:true', '--memory', '512m', '--cpus', '1']


def run_isolated(command, timeout):
    name = 'brewing-iac-test-' + uuid.uuid4().hex
    command = command[:3] + ['--name', name] + command[3:]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
        if result.returncode:
            print((result.stdout + result.stderr)[-8000:])
            raise RuntimeError('Isolated image smoke test failed')
        chunks = result.stdout.split('DASHBOARD_RESULT_BEGIN\n')
        if 'grafana' in command[command.index('--entrypoint') + 2]:
            assert len(chunks) == 3, 'Both exported dashboards must be readable from the API'
        print(chunks[0].strip())
        for chunk in chunks[1:]:
            raw, remainder = chunk.split('\nDASHBOARD_RESULT_END\n', 1)
            doc = json.loads(raw)
            assert doc['kind'] == 'Dashboard'
            uid = doc['metadata']['name']
            expected = json.loads((root / f'docker/grafana/dashboards/{uid}.json').read_text())
            assert doc['spec']['title'] == expected['spec']['title']
            assert len(doc['spec']['elements']) == len(expected['spec']['elements'])
            assert doc['spec']['variables'] == expected['spec']['variables']
            if remainder.strip():
                print(remainder.strip())
    finally:
        # Only this invocation's uniquely named disposable container is removed.
        subprocess.run(['docker', 'rm', '-f', name], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

influx = common + ['--user', '999:985', '--tmpfs',
                   '/var/lib/influxdb3:uid=999,gid=985,mode=0750',
                   '--entrypoint', '/bin/sh', services['influxdb']['image'], '-c', '''
set -eu
mkdir -p /var/lib/influxdb3/data /var/lib/influxdb3/plugins
influxdb3 serve --node-id=primary-node --object-store=file \\
  --data-dir=/var/lib/influxdb3/data --plugin-dir=/var/lib/influxdb3/plugins \\
  --query-file-limit=2000 --without-auth >/tmp/startup.log 2>&1 &
server=$!
trap 'kill "$server" 2>/dev/null || true' EXIT
i=0
until curl --fail --silent http://127.0.0.1:8181/health >/dev/null; do
  i=$((i+1)); if [ "$i" -ge 30 ]; then tail -n 60 /tmp/startup.log; exit 1; fi
  sleep 1
done
echo 'InfluxDB pinned image starts as UID 999 with expected CLI and health probe.'
''']
if args.service in {'influxdb', 'all'}:
    run_isolated(influx, timeout=70)
grafana = common + ['--user', '103:106', '--tmpfs',
                    '/var/lib/grafana:uid=103,gid=106,mode=0750',
                    '--tmpfs', '/var/log/grafana:uid=103,gid=106,mode=0750',
                    '--env', 'GF_PLUGINS_PREINSTALL_DISABLED=true',
                    '--env', 'GF_ANALYTICS_REPORTING_ENABLED=false',
                    '--env', 'GF_ANALYTICS_CHECK_FOR_UPDATES=false',
                    '--env', 'GF_PLUGINS_CHECK_FOR_UPDATES=false',
                    '--env', 'GRAFANA_FERMENTATION_TOKEN=synthetic-test-token',
                    '--env', 'GRAFANA_FRIDGE_TOKEN=synthetic-test-token',
                    '--mount', f'type=bind,src={root}/docker/grafana/provisioning,dst=/etc/grafana/provisioning,readonly',
                    '--mount', f'type=bind,src={root}/docker/grafana/dashboards,dst=/etc/grafana/dashboards,readonly',
                    '--entrypoint', '/bin/sh', services['grafana']['image'], '-c', '''
set -eu
/run.sh >/tmp/startup.log 2>&1 &
server=$!
trap 'kill "$server" 2>/dev/null || true' EXIT
i=0
until wget --quiet --spider http://127.0.0.1:3000/api/health 2>/dev/null; do
  i=$((i+1)); if [ "$i" -ge 60 ]; then tail -n 60 /tmp/startup.log; exit 1; fi
  sleep 1
done
sleep 3
if grep -E 'logger=provisioning[^ ]* .*level=error' /tmp/startup.log; then
  tail -n 60 /tmp/startup.log; exit 1
fi
for uid in adpnqvv 652d5d20 adtls6d; do
  wget --server-response -O /tmp/dashboard.json \\
    "http://admin:admin@127.0.0.1:3000/apis/dashboard.grafana.app/v2/namespaces/default/dashboards/$uid"
  printf 'DASHBOARD_RESULT_BEGIN\\n'
  cat /tmp/dashboard.json
  printf '\\nDASHBOARD_RESULT_END\\n'
done
echo 'Grafana pinned image starts as UID 103, provisions all three dashboards and serves health.'
''']
if args.service in {'grafana', 'all'}:
    run_isolated(grafana, timeout=110)
