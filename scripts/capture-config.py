#!/usr/bin/env python3
"""Capture reviewed non-secret source files and private deployment inputs.

Run as root on the source Pi. Reads production files/SQLite only; writes solely
inside this checkout. Never writes the source database or changes services.
"""
import configparser
import json
import os
from pathlib import Path
import re
import sqlite3
import tomllib


def main():
    if os.geteuid() != 0 or 'SUDO_UID' not in os.environ:
        raise SystemExit('Run with sudo as the checkout owner.')
    root = Path(__file__).resolve().parents[1]
    uid, gid = int(os.environ['SUDO_UID']), int(os.environ['SUDO_GID'])
    os.umask(0o077)

    def write(relative, value, private=False):
        path = root / relative
        if path.is_symlink() or any(p.is_symlink() for p in path.parents if p != root.parent):
            raise RuntimeError('Refusing symlink destination')
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_text() == value:
                return
            raise RuntimeError(f'Refusing to overwrite {relative}')
        with path.open('x') as stream:
            stream.write(value)
        os.chmod(path, 0o600 if private else 0o644)
        os.chown(path, uid, gid)

    config = tomllib.loads(Path('/etc/telegraf/telegraf.conf').read_text())
    mqtt = config['inputs']['mqtt_consumer'][0]
    if config['outputs']['influxdb_v3'][0]['token'] != '${INFLUX_TOKEN}':
        raise RuntimeError('InfluxDB token is not the expected INFLUX_TOKEN reference; inspect privately')
    # Extract current values privately; env references remain references.
    write('secrets/telegraf-original.env', Path('/etc/telegraf/telegraf.env').read_text(), True)
    write('secrets/fridge.env', Path('/etc/telegraf/fridge.env').read_text(), True)
    write('secrets/mosquitto.passwd', Path('/etc/mosquitto/passwd').read_text(), True)
    if not re.fullmatch(r'\$\{[A-Z_]+\}', mqtt['password']):
        # JSON quoting is not systemd dotenv quoting; keep this as an Ansible
        # vars JSON document and render with to_json at the target.
        write('secrets/mqtt.json', json.dumps({'mqtt_password': mqtt['password']})+'\n', True)
    else:
        raise RuntimeError('MQTT uses an environment reference; inspect before exporting')

    grafana = configparser.ConfigParser(interpolation=None, strict=False)
    for filename in ['/usr/share/grafana/conf/defaults.ini', '/etc/grafana/grafana.ini']:
        # Grafana permits global keys before the first INI section.
        grafana.read_string('[DEFAULT]\n'+Path(filename).read_text(), source=filename)
    write('secrets/grafana-secret-key', grafana.get('security', 'secret_key'), True)

    for src, dest in [
        ('/etc/telegraf/telegraf.d/fridge.conf', 'roles/telegraf/files/fridge.conf'),
        ('/etc/nginx/sites-available/grafana', 'roles/nginx/files/grafana.conf'),
        ('/etc/nginx/nginx.conf', 'roles/nginx/files/nginx.conf'),
    ]:
        text = Path(src).read_text()
        if src.endswith('fridge.conf'):
            for match in re.finditer(r'(?m)^\s*password\s*=\s*"([^"\n]*)"', text):
                if not match.group(1).startswith('${'):
                    raise RuntimeError('Plaintext secret in fridge fragment')
        write(dest, text)
    acl = '\n'.join(line for line in Path('/etc/mosquitto/fridge.acl').read_text().splitlines()
                    if line.strip() and not line.lstrip().startswith('#'))+'\n'
    write('roles/mosquitto/files/broker.acl', acl)
    for src, dest in [
        ('/usr/share/keyrings/influxdata-archive.gpg', 'roles/telegraf/files/influxdata-archive.gpg'),
        ('/etc/apt/keyrings/docker.asc', 'roles/docker/files/docker.asc'),
    ]:
        path = root / dest
        if path.is_symlink():
            raise RuntimeError('Refusing existing public key destination')
        if path.exists():
            if path.read_bytes() == Path(src).read_bytes():
                continue
            raise RuntimeError('Public signing key changed; review required')
        path.write_bytes(Path(src).read_bytes())
        os.chown(path, uid, gid)
        os.chmod(path, 0o644)

    db = sqlite3.connect('file:/var/lib/grafana/grafana.db?mode=ro', uri=True)
    db.execute('BEGIN')
    count = 0
    for name, value in db.execute("SELECT name,value FROM resource WHERE resource='dashboards'"):
        if not re.fullmatch(r'[a-zA-Z0-9_-]+', name):
            raise RuntimeError('Unexpected dashboard UID')
        doc = json.loads(value)
        doc['metadata'] = {'name': name}
        doc.pop('status', None)
        raw = json.dumps(doc, indent=2, ensure_ascii=False)+'\n'
        if mqtt['password'] and mqtt['password'] in raw:
            raise RuntimeError('Known credential found in dashboard')
        if re.search(r'(?i)"(?:password|token|secret|secureJsonData)"\s*:', raw):
            raise RuntimeError('Dashboard requires manual secret review')
        write(f'docker/grafana/dashboards/{name}.json', raw)
        count += 1
    db.close()
    print(f'Captured {count} dashboard resources and reviewed configurations; secrets remain ignored.')


if __name__ == '__main__':
    main()
