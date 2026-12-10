#!/usr/bin/env python3
"""Exercise real collector config against a copied stack and a private broker.

Reuses only a successful restore workspace. No production ports, MQTT broker,
state directories, authentication records or services are changed. Telegraf is
containerized only for this disposable test; its production role stays native.
"""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import secrets
import shlex
import tarfile
import time
import tomllib
import uuid

from jinja2 import Environment, StrictUndefined
import yaml

spec = importlib.util.spec_from_file_location('restore_helper', Path(__file__).with_name('rehearse-restore.py'))
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)
ROOT = helper.ROOT
BROKER = 'eclipse-mosquitto:2.0.21@sha256:639955e1635c231f68a0dc5a69bcec2a3b0d31e0346a86d13a03ff8325a1eae6'
TELEGRAF = 'telegraf:1.39.3@sha256:192ab11741b5179bc4be8f92eea8f73b32ca62ea6e7f1c48c8125026edaec79c'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('restore_workspace', type=Path)
    args = parser.parse_args()
    source = args.restore_workspace.resolve()
    if source.parent != ROOT/'restore-private':
        raise RuntimeError('Expected a private successful restore workspace')
    prior = json.loads((source/'results.json').read_text())
    if prior.get('passed') is not True:
        raise RuntimeError('Application restore must pass first')
    backup = ROOT/'backups-private'/prior['backup']
    os.umask(0o077)
    workspace = source/('ingestion-'+uuid.uuid4().hex[:10])
    workspace.mkdir(mode=0o700)
    broker_config = workspace/'broker'
    broker_config.mkdir(mode=0o700)
    collector = workspace/'telegraf'
    collector.mkdir(mode=0o700)
    (collector/'telegraf.d').mkdir(mode=0o700)
    with tarfile.open(backup/'native-stack.tar') as archive:
        def text(name, optional=False):
            try:
                return archive.extractfile(name).read().decode()
            except KeyError:
                if optional:
                    return ''
                raise
        main_config = tomllib.loads(text('etc/telegraf/telegraf.conf'))
        native_consumer = main_config['inputs']['mqtt_consumer'][0]
        environment = {}
        for name in ['etc/telegraf/telegraf.env', 'etc/telegraf/fridge.env', 'etc/telegraf/mqtt.env']:
            for line in text(name, optional=True).splitlines():
                for assignment in shlex.split(line, comments=True):
                    if '=' in assignment:
                        key, value = assignment.split('=', 1)
                        environment[key] = value
        password = native_consumer['password']
        if password.startswith('${') and password.endswith('}'):
            password = environment[password[2:-1]]
        environment['MQTT_PASSWORD'] = password
        environment['FRIDGE_MQTT_SERVER'] = 'tcp://mqtt:1883'
        native_fridge = text('etc/telegraf/telegraf.d/fridge.conf')
        if native_fridge.strip() != (ROOT/'roles/telegraf/files/fridge.conf').read_text().strip():
            raise RuntimeError('Fridge consumer configuration drifted from repository export')
        (collector/'telegraf.d/fridge.conf').write_text(native_fridge)
        hashes = text('etc/mosquitto/passwd')
        acl = text('etc/mosquitto/fridge.acl')
    (broker_config/'passwords').write_text(hashes.rstrip('\n')+'\n')
    tag = 'restore_rehearsal_'+uuid.uuid4().hex[:10]
    device = 'Hydrom_rehearsal_'+uuid.uuid4().hex[:8]
    topic = 'sensors/hydrom/'+device+'/temperature'
    fridge_topic = 'fridge-sensor/sensor/keg_wall_temperature/state'
    publisher = 'restore-publisher'
    publisher_password = secrets.token_urlsafe(32)
    (broker_config/'acl').write_text(acl.rstrip('\n')+'\n\nuser '+publisher+
        '\ntopic write '+topic+'\ntopic write '+fridge_topic+'\n')
    (broker_config/'mosquitto.conf').write_text('listener 1883\nallow_anonymous false\n'
        'password_file /mosquitto/config/passwords\nacl_file /mosquitto/config/acl\n'
        'persistence false\nlog_dest stdout\n')
    template = Environment(undefined=StrictUndefined)
    template.filters['to_json'] = json.dumps
    rendered = template.from_string((ROOT/'roles/telegraf/templates/telegraf.conf.j2').read_text()).render(
        fermentation_batch=tag, debug_output_enabled=False)
    rendered = rendered.replace('tcp://localhost:1883', 'tcp://mqtt:1883')
    rendered = rendered.replace('http://127.0.0.1:8181', 'http://influxdb:8181')
    rendered = rendered.replace('client_id = "telegraf-mqtt"', 'client_id = "'+tag+'"')
    rendered = '[agent]\n  interval = "1s"\n  flush_interval = "1s"\n\n'+rendered
    (collector/'telegraf.conf').write_text(rendered)
    for key, value in environment.items():
        if '\n' in value or '\r' in value:
            raise RuntimeError('Unsupported multiline test environment input')
    env_file = workspace/'collector.env'
    env_file.write_text(''.join(key+'='+value+'\n' for key,value in environment.items()))
    definitions = yaml.safe_load((ROOT/'docker/compose.yml').read_text())['services']
    restored = source/'restored'
    private = source/'private'
    rehearsal = helper.Rehearsal(workspace)
    rehearsal.results = {'passed': False, 'backup': backup.name, 'published_ports': [],
        'production_services_modified': False, 'test_batch': tag, 'broker_authentication': 'enabled'}
    try:
        rehearsal.create_network()
        rehearsal.container('mqtt-passwd', BROKER, [(broker_config, '/mosquitto/config', False)],
            isolated=True, entrypoint='mosquitto_passwd',
            command=['-b', '/mosquitto/config/passwords', publisher, publisher_password])
        broker = rehearsal.container('mqtt', BROKER, [(broker_config, '/mosquitto/config', True)],
            command=['mosquitto', '-c', '/mosquitto/config/mosquitto.conf'])
        # Readiness publish precedes subscription and is explicitly not retained.
        until = time.monotonic()+30
        while True:
            attempt = rehearsal.run(['docker', 'exec', broker, 'mosquitto_pub', '-h', '127.0.0.1',
                '-u', publisher, '-P', publisher_password, '-t', topic, '-m', '0', '-q', '1'], required=False)
            if attempt.returncode == 0:
                break
            if time.monotonic() >= until:
                raise RuntimeError('Isolated MQTT broker did not become ready')
            time.sleep(1)
        influx = rehearsal.container('influxdb', definitions['influxdb']['image'],
            [(restored/'var/lib/influxdb3', '/var/lib/influxdb3', False),
             (private/'influx.curl', '/run/rehearsal/influx.curl', True)],
            command=['influxdb3', 'serve', '--node-id=primary-node', '--object-store=file',
                '--data-dir=/var/lib/influxdb3/data', '--plugin-dir=/var/lib/influxdb3/plugins',
                '--query-file-limit=2000'])
        rehearsal.wait(influx, 8181, '/run/rehearsal/influx.curl')
        gf_env = {'GF_PATHS_DATA': '/var/lib/grafana', 'GF_PATHS_PLUGINS': '/var/lib/grafana/plugins',
            'GF_SECURITY_SECRET_KEY__FILE': '/run/rehearsal/grafana-key',
            'GF_SERVER_HTTP_ADDR': '127.0.0.1', 'GF_SERVER_HTTP_PORT': '3000',
            'GF_PLUGINS_PREINSTALL_DISABLED': 'true', 'GF_PLUGINS_CHECK_FOR_UPDATES': 'false',
            'GF_ANALYTICS_REPORTING_ENABLED': 'false', 'GF_ANALYTICS_CHECK_FOR_UPDATES': 'false'}
        grafana = rehearsal.container('grafana', definitions['grafana']['image'],
            [(restored/'var/lib/grafana', '/var/lib/grafana', False),
             (restored/'etc/grafana/grafana.ini', '/etc/grafana/grafana.ini', True),
             (private/'grafana-key', '/run/rehearsal/grafana-key', True),
             (private/'grafana.curl', '/run/rehearsal/grafana.curl', True),
             (source/'provisioning', '/etc/grafana/provisioning', True),
             (ROOT/'docker/grafana/dashboards', '/etc/grafana/dashboards', True)], gf_env)
        rehearsal.wait(grafana, 3000, '/run/rehearsal/grafana.curl')
        worker = rehearsal.container('telegraf', TELEGRAF,
            [(collector/'telegraf.conf', '/etc/telegraf/telegraf.conf', True),
             (collector/'telegraf.d', '/etc/telegraf/telegraf.d', True)], env_file=env_file,
            command=['telegraf', '--config', '/etc/telegraf/telegraf.conf',
                     '--config-directory', '/etc/telegraf/telegraf.d'])
        expected = 1+len(tomllib.loads(native_fridge)['inputs']['mqtt_consumer'])
        until = time.monotonic()+60
        while True:
            log = rehearsal.run(['docker', 'logs', worker], required=False)
            if (log.stdout+log.stderr).count('Connected [') >= expected:
                break
            if time.monotonic() >= until:
                raise RuntimeError('Collector did not authenticate all MQTT inputs')
            time.sleep(2)
        for target, value in [(topic, '18.75'), (fridge_topic, '7.25')]:
            rehearsal.run(['docker', 'exec', broker, 'mosquitto_pub', '-h', '127.0.0.1',
                '-u', publisher, '-P', publisher_password, '-t', target, '-m', value, '-q', '1'])

        def query(database, sql):
            return rehearsal.request(influx, '/run/rehearsal/influx.curl',
                'http://127.0.0.1:8181/api/v3/query_sql', {'db': database, 'q': sql, 'format': 'json'})

        fermentation_sql = ("SELECT batch,device,metric,value FROM fermentation WHERE batch='"+tag+
            "' AND time > now()-INTERVAL '10 minutes'")
        fridge_sql = ("SELECT device,metric,value FROM fridge_temperature WHERE device='fridge-sensor' "
            "AND metric='keg_wall_temperature' AND time > now()-INTERVAL '10 minutes' ORDER BY time DESC LIMIT 1")
        expected_fermentation = [{'batch': tag, 'device': device, 'metric': 'temperature', 'value': 18.75}]
        expected_fridge = [{'device': 'fridge-sensor', 'metric': 'keg_wall_temperature', 'value': 7.25}]
        until = time.monotonic()+45
        while True:
            if query('telegraf', fermentation_sql) == expected_fermentation and query('fridge', fridge_sql) == expected_fridge:
                break
            if time.monotonic() >= until:
                raise RuntimeError('MQTT messages did not arrive with expected schema/database routing')
            time.sleep(2)
        rehearsal.results['mqtt_to_influxdb'] = {'fermentation': expected_fermentation, 'fridge': expected_fridge}
        print('Authenticated MQTT ingestion passed: fermentation schema and separate fridge database.', flush=True)
        rehearsal.run(['docker', 'stop', '--time', '30', worker], timeout=45)
        rehearsal.run(['docker', 'restart', '--time', '45', influx, grafana], timeout=120)
        rehearsal.wait(influx, 8181, '/run/rehearsal/influx.curl')
        rehearsal.wait(grafana, 3000, '/run/rehearsal/grafana.curl')
        if query('telegraf', fermentation_sql) != expected_fermentation or query('fridge', fridge_sql) != expected_fridge:
            raise RuntimeError('Ingested rows did not persist across restart')
        response = rehearsal.request(grafana, '/run/rehearsal/grafana.curl',
            'http://127.0.0.1:3000/api/ds/query', {'from': '0', 'to': str(int(time.time()*1000)),
            'queries': [{'refId': 'A', 'datasource': {'uid': 'cfwn39p95v11cf', 'type': 'influxdb'},
                'editorMode': 'code', 'rawQuery': True, 'rawSql':
                    "SELECT count(*) AS n FROM fermentation WHERE batch='"+tag+"' AND time > now()-INTERVAL '10 minutes'",
                'format': 'table', 'intervalMs': 1000, 'maxDataPoints': 100}]})
        counts = []
        for frame in response.get('results', {}).get('A', {}).get('frames', []):
            for index, column in enumerate(frame['schema']['fields']):
                if column['name'] == 'n':
                    counts.extend(frame['data']['values'][index])
        if counts != [1]:
            raise RuntimeError('Grafana did not query the newly ingested fermentation row')
        rehearsal.results.update({'passed': True, 'rows_survived_restart': True, 'grafana_reads_ingested_row': True})
        print('End-to-end rehearsal passed, including persistence and Grafana query after restart.', flush=True)
    finally:
        rehearsal.cleanup()
        print('Private ingestion results: '+str(workspace), flush=True)


if __name__ == '__main__':
    main()
