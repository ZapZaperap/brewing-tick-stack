#!/usr/bin/env python3
"""Restore a verified native backup into isolated application containers.

Only extracted copies are writable. No host ports or production mounts are
used. Restored datasource secrets remain encrypted; only a disposable copy's
admin password and datasource network addresses change. Logs/results are private.
"""
import argparse
import base64
import configparser
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import sqlite3
import subprocess
import tarfile
import time
import uuid

import yaml

from storage_guard import validate_storage

ROOT = Path(__file__).resolve().parents[1]


class Rehearsal:
    def __init__(self, workspace):
        self.workspace = workspace
        self.containers = []
        self.network = 'brewing-restore-'+uuid.uuid4().hex[:12]
        self.network_created = False
        self.results = {}

    def run(self, argv, input=None, timeout=90, required=True):
        result = subprocess.run(argv, input=input, capture_output=True, text=True,
                                timeout=timeout, check=False)
        if required and result.returncode:
            log = self.workspace/'last-command-error.log'
            log.write_text(result.stdout+result.stderr)
            raise RuntimeError('Staging command failed; inspect private '+str(log))
        return result

    def create_network(self):
        self.run(['docker', 'network', 'create', '--internal', self.network])
        self.network_created = True

    def container(self, role, image, mounts, environment=None, command=None, entrypoint=None,
                  isolated=False, input=None, env_file=None):
        name = 'brewing-restore-'+role+'-'+uuid.uuid4().hex[:10]
        self.containers.append(name)
        argv = ['docker', 'run', '--name', name, '--network', 'none' if isolated else self.network,
                '--user', f'{os.getuid()}:{os.getgid()}', '--cap-drop', 'ALL',
                '--security-opt', 'no-new-privileges:true', '--cpus', '1']
        if not isolated:
            argv += ['--detach', '--network-alias', role]
        else:
            argv += ['--interactive']
        for source, target, readonly in mounts:
            mount = f'type=bind,source={source},target={target}'
            if readonly:
                mount += ',readonly'
            argv += ['--mount', mount]
        for key, value in (environment or {}).items():
            argv += ['--env', key+'='+value]
        if env_file:
            argv += ['--env-file', str(env_file)]
        if entrypoint:
            argv += ['--entrypoint', entrypoint]
        argv += [image] + (command or [])
        result = self.run(argv, input=input, timeout=150)
        if isolated:
            (self.workspace/(role+'-cli.log')).write_text(result.stdout+result.stderr)
            self.run(['docker', 'rm', name])
            self.containers.remove(name)
        return name

    def request(self, name, curl_config, path, body=None):
        # Secrets live only in a private mounted curl config, never arguments.
        argv = ['docker', 'exec', name, 'curl', '--config', curl_config,
                '--silent', '--show-error', '--fail-with-body', '--max-time', '45']
        if body is not None:
            argv += ['--header', 'Content-Type: application/json', '--data-binary', json.dumps(body)]
        result = self.run(argv+[path], timeout=60, required=False)
        if result.returncode:
            (self.workspace/'last-http-error.log').write_text(result.stdout+result.stderr)
            raise RuntimeError('Staging HTTP request failed; inspect private HTTP error log')
        return json.loads(result.stdout) if result.stdout.strip() else None

    def wait(self, name, port, config, timeout=150):
        until = time.monotonic()+timeout
        while time.monotonic() < until:
            status = self.run(['docker', 'inspect', '--format', '{{.State.Running}}', name]).stdout.strip()
            if status != 'true':
                raise RuntimeError('Staging application exited; private container log will be retained')
            result = self.run(['docker', 'exec', name, 'curl', '--config', config,
                               '--fail', '--silent', '--max-time', '3',
                               f'http://127.0.0.1:{port}/health' if port == 8181 else
                               'http://127.0.0.1:3000/api/health'], required=False)
            if result.returncode == 0:
                return
            time.sleep(2)
        raise RuntimeError('Staging application readiness timeout')

    def cleanup(self):
        for name in reversed(self.containers):
            self.run(['docker', 'stop', '--time', '30', name], required=False, timeout=45)
            logs = self.run(['docker', 'logs', name], required=False)
            (self.workspace/(name+'.log')).write_text(logs.stdout+logs.stderr)
            self.run(['docker', 'rm', '-f', name], required=False)
        if self.network_created:
            self.run(['docker', 'network', 'rm', self.network], required=False)
        (self.workspace/'results.json').write_text(json.dumps(self.results, indent=2))


def verify_backup(backup, storage_mount=None, storage_uuid=None):
    if storage_mount or storage_uuid:
        if not storage_mount or not storage_uuid:
            raise RuntimeError('External backup requires both mount and filesystem UUID')
        validate_storage(storage_mount, storage_uuid, backup)
    elif backup.parent != ROOT/'backups-private':
        raise RuntimeError('Expected a checkout-local backup or explicit external storage identity')
    if not (backup/'VERIFIED').is_file() or (backup/'VERIFIED').is_symlink():
        raise RuntimeError('Expected regular verified backup marker')
    for line in (backup/'SHA256SUMS').read_text().splitlines():
        expected, filename = line.split('  ', 1)
        if Path(filename).name != filename:
            raise RuntimeError('Unsafe checksum filename')
        if (backup/filename).is_symlink():
            raise RuntimeError('Refusing symlink backup member')
        with (backup/filename).open('rb') as source:
            actual = hashlib.file_digest(source, 'sha256').hexdigest()
        if actual != expected:
            raise RuntimeError('Backup checksum mismatch: '+filename)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('backup', type=Path)
    parser.add_argument('--storage-mount', type=Path, help='Explicit mount point for an external backup')
    parser.add_argument('--storage-uuid', help='Expected external backup filesystem UUID')
    args = parser.parse_args()
    backup = args.backup.resolve()
    os.umask(0o077)
    verify_backup(backup, args.storage_mount, args.storage_uuid)
    if shutil.disk_usage(ROOT).free < 3*1024**3:
        raise RuntimeError('At least 3 GiB free space required for a private restore copy')
    parent = ROOT/'restore-private'
    if parent.is_symlink():
        raise RuntimeError('Refusing symlink workspace')
    parent.mkdir(mode=0o700, exist_ok=True)
    if parent.stat().st_mode & 0o077:
        raise RuntimeError('Restore workspace must be private')
    workspace = parent/(backup.name+'-'+uuid.uuid4().hex[:10])
    workspace.mkdir(mode=0o700)
    restored = workspace/'restored'
    restored.mkdir(mode=0o700)
    print('Backup checksums verified. Extracting private application copies.', flush=True)
    with tarfile.open(backup/'native-stack.tar') as bundle:
        members = []
        for member in bundle:
            name = member.name.rstrip('/')
            application = any(name == base or name.startswith(base+'/') for base in
                              ['var/lib/influxdb3', 'var/lib/grafana', 'etc/grafana'])
            selected_file = name in ['etc/telegraf/telegraf.env', 'usr/share/grafana/conf/defaults.ini']
            if (application or selected_file) and not name.startswith('var/lib/influxdb3/plugins/.venv'):
                members.append(member)
        bundle.extractall(restored, members=members, filter='data')
    grafana_db = restored/'var/lib/grafana/grafana.db'
    database = sqlite3.connect('file:'+str(grafana_db)+'?mode=ro', uri=True)
    admin_id, admin_login = database.execute(
        'SELECT id,login FROM user WHERE is_admin=1 AND is_disabled=0 ORDER BY id LIMIT 1').fetchone()
    sources = list(database.execute('SELECT uid,name,type,json_data FROM data_source ORDER BY id'))
    saved_dashboards = {}
    for name, value in database.execute("SELECT name,value FROM resource WHERE resource='dashboards'"):
        saved_dashboards[name] = json.loads(value)
    database.close()
    for name, doc in saved_dashboards.items():
        export = ROOT/f'docker/grafana/dashboards/{name}.json'
        if not export.is_file():
            raise RuntimeError('Missing dashboard export; review before provisioning: '+name)
        current = json.loads(export.read_text())
        if current['spec'] != doc['spec']:
            raise RuntimeError('Dashboard drift since export; review before applying provisioning: '+name)
    configuration = configparser.ConfigParser(interpolation=None, strict=False)
    for path in [restored/'usr/share/grafana/conf/defaults.ini', restored/'etc/grafana/grafana.ini']:
        configuration.read_string('[DEFAULT]\n'+path.read_text())
    runtime = json.loads((backup/'grafana-environment.json').read_text())
    key = runtime['environment'].get('GF_SECURITY_SECRET_KEY', configuration.get('security', 'secret_key'))
    if 'GF_SECURITY_SECRET_KEY__FILE' in runtime.get('file_inputs', {}):
        key = base64.b64decode(runtime['file_inputs']['GF_SECURITY_SECRET_KEY__FILE']['base64']).decode().strip()
    if not key or '$__' in key:
        raise RuntimeError('Grafana key provider needs explicit restoration review')
    influx_environment = {}
    for line in (restored/'etc/telegraf/telegraf.env').read_text().splitlines():
        for assignment in shlex.split(line, comments=True):
            if '=' in assignment:
                field, value = assignment.split('=', 1)
                influx_environment[field] = value
    token = influx_environment.get('INFLUX_TOKEN', '')
    if not re.fullmatch(r'[A-Za-z0-9_+=./-]+', token):
        raise RuntimeError('Unexpected archived InfluxDB token format')
    private = workspace/'private'
    private.mkdir(mode=0o700)
    (private/'grafana-key').write_text(key)
    temporary_password = secrets.token_urlsafe(32)
    basic = base64.b64encode((admin_login+':'+temporary_password).encode()).decode()
    (private/'grafana.curl').write_text('header = "Authorization: Basic '+basic+'"\n')
    (private/'influx.curl').write_text('header = "Authorization: Bearer '+token+'"\n')
    provisioning = workspace/'provisioning'
    shutil.copytree(ROOT/'docker/grafana/provisioning', provisioning)
    # Restore existing datasource records instead of re-provisioning secrets.
    # This Grafana release clears secure_json_data when file provisioning omits
    # secureJsonData, so this restore test performs only an offline URL edit in
    # the disposable copy. Production provisioning still requires real tokens.
    for path in (provisioning/'datasources').iterdir():
        if path.is_file():
            path.unlink()
    connection = sqlite3.connect(grafana_db)
    with connection:
        for uid, name, kind, data in sources:
            connection.execute('UPDATE data_source SET url=? WHERE uid=?', ('http://influxdb:8181', uid))
    connection.close()
    definitions = yaml.safe_load((ROOT/'docker/compose.yml').read_text())['services']
    rehearsal = Rehearsal(workspace)
    rehearsal.results.update({'backup': backup.name, 'passed': False,
        'published_ports': [], 'source_database_modified': False,
        'native_virtualenv_omitted': True, 'datasource_tokens': 'preserved encrypted; datasource file provisioning disabled for restore test'})
    try:
        rehearsal.create_network()
        influx_mounts = [(restored/'var/lib/influxdb3', '/var/lib/influxdb3', False),
                          (private/'influx.curl', '/run/rehearsal/influx.curl', True)]
        influx = rehearsal.container('influxdb', definitions['influxdb']['image'], influx_mounts,
            command=['influxdb3', 'serve', '--node-id=primary-node', '--object-store=file',
                     '--data-dir=/var/lib/influxdb3/data', '--plugin-dir=/var/lib/influxdb3/plugins',
                     '--query-file-limit=2000'])
        rehearsal.wait(influx, 8181, '/run/rehearsal/influx.curl')
        print('Restored InfluxDB started with authentication enabled.', flush=True)
        grafana_mounts = [(restored/'var/lib/grafana', '/var/lib/grafana', False),
            (restored/'etc/grafana/grafana.ini', '/etc/grafana/grafana.ini', True),
            (private/'grafana-key', '/run/rehearsal/grafana-key', True),
            (private/'grafana.curl', '/run/rehearsal/grafana.curl', True),
            (provisioning, '/etc/grafana/provisioning', True),
            (ROOT/'docker/grafana/dashboards', '/etc/grafana/dashboards', True)]
        gf_env = {'GF_PATHS_DATA': '/var/lib/grafana', 'GF_PATHS_PLUGINS': '/var/lib/grafana/plugins',
            'GF_SECURITY_SECRET_KEY__FILE': '/run/rehearsal/grafana-key',
            'GF_SERVER_HTTP_ADDR': '127.0.0.1', 'GF_SERVER_HTTP_PORT': '3000',
            'GF_PLUGINS_PREINSTALL_DISABLED': 'true', 'GF_PLUGINS_CHECK_FOR_UPDATES': 'false',
            'GF_ANALYTICS_REPORTING_ENABLED': 'false', 'GF_ANALYTICS_CHECK_FOR_UPDATES': 'false'}
        rehearsal.container('admin-cli', definitions['grafana']['image'], grafana_mounts, gf_env,
            entrypoint='/usr/share/grafana/bin/grafana', isolated=True, input=temporary_password+'\n',
            command=['cli', '--homepath', '/usr/share/grafana', '--config', '/etc/grafana/grafana.ini',
                     'admin', 'reset-admin-password', '--user-id', str(admin_id), '--password-from-stdin'])
        grafana = rehearsal.container('grafana', definitions['grafana']['image'], grafana_mounts, gf_env)
        rehearsal.wait(grafana, 3000, '/run/rehearsal/grafana.curl')
        print('Restored Grafana started; temporary login changed in the copy only.', flush=True)

        def database_query(database_name, sql):
            return rehearsal.request(influx, '/run/rehearsal/influx.curl',
                'http://127.0.0.1:8181/api/v3/query_sql', {'db': database_name, 'q': sql, 'format': 'json'})

        queries = {
            'fermentation': ('telegraf', 'cfwn39p95v11cf',
                "SELECT count(*) AS n FROM fermentation WHERE time >= '2026-10-22T00:00:00Z' AND time < '2026-10-23T00:00:00Z'"),
            'fridge': ('fridge', 'bg210znarnif4c',
                "SELECT count(*) AS n FROM fridge_shelly WHERE time >= '2026-11-17T00:00:00Z' AND time < '2026-11-19T00:00:00Z'")}

        def verify_applications(label):
            counts = {}
            for field, (database_name, uid, sql) in queries.items():
                rows = database_query(database_name, sql)
                count = rows[0]['n']
                if count <= 0:
                    raise RuntimeError('Historical sample unexpectedly empty: '+field)
                response = rehearsal.request(grafana, '/run/rehearsal/grafana.curl',
                    'http://127.0.0.1:3000/api/ds/query', {'from': '0', 'to': str(int(time.time()*1000)),
                    'queries': [{'refId': 'A', 'datasource': {'uid': uid, 'type': 'influxdb'},
                        'editorMode': 'code', 'rawQuery': True, 'rawSql': sql, 'format': 'table',
                        'intervalMs': 60000, 'maxDataPoints': 100}]})
                result = response.get('results', {}).get('A', {})
                if result.get('error'):
                    (workspace/'grafana-query-error.json').write_text(json.dumps(response, indent=2))
                    raise RuntimeError('Restored Grafana datasource query failed: '+field)
                actual = []
                for frame in result.get('frames', []):
                    for index, column in enumerate(frame['schema']['fields']):
                        if column['name'] == 'n':
                            actual.extend(frame['data']['values'][index])
                if actual != [count]:
                    raise RuntimeError('Grafana query differs from direct database query: '+field)
                counts[field] = count
            for uid, expected in saved_dashboards.items():
                document = rehearsal.request(grafana, '/run/rehearsal/grafana.curl',
                    'http://127.0.0.1:3000/apis/dashboard.grafana.app/v2/namespaces/default/dashboards/'+uid)
                if (document['spec']['title'] != expected['spec']['title'] or
                    document['spec']['elements'] != expected['spec']['elements'] or
                    document['spec']['variables'] != expected['spec']['variables']):
                    raise RuntimeError('Dashboard query/panel/variable drift in restored Grafana: '+uid)
            rehearsal.results[label] = {'counts': counts, 'dashboards': len(saved_dashboards),
                                       'grafana_encrypted_datasource_tokens_work': True}
            return counts

        original_counts = verify_applications('before_restart')
        probe = 'restore_rehearsal_probe,scope=isolated value=1i'
        rehearsal.run(['docker', 'exec', influx, 'curl', '--config', '/run/rehearsal/influx.curl',
            '--silent', '--show-error', '--fail-with-body', '--data-binary', probe,
            'http://127.0.0.1:8181/api/v3/write_lp?db=telegraf'])
        print('Both restored datasource tokens and full dashboard definitions verified.', flush=True)
        rehearsal.run(['docker', 'restart', '--time', '45', influx, grafana], timeout=120)
        rehearsal.wait(influx, 8181, '/run/rehearsal/influx.curl')
        rehearsal.wait(grafana, 3000, '/run/rehearsal/grafana.curl')
        if verify_applications('after_restart') != original_counts:
            raise RuntimeError('Historical counts changed across restart')
        rows = database_query('telegraf', 'SELECT count(*) AS n FROM restore_rehearsal_probe')
        if rows != [{'n': 1}]:
            raise RuntimeError('Staging probe failed to persist across restart')
        rehearsal.results['probe_survived_restart'] = True
        rehearsal.results['passed'] = True
        print('Full application restore passed: history, saved credentials, dashboards and persistence.', flush=True)
    finally:
        rehearsal.cleanup()
        print('Private rehearsal results: '+str(workspace), flush=True)


if __name__ == '__main__':
    main()
