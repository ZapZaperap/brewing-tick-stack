#!/usr/bin/env python3
"""Read-only health/data checks with fixed windows across an approved cutover."""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
TARGETS = {'fermentation': ('telegraf', 'fermentation', 'GRAFANA_FERMENTATION_TOKEN'),
           'fridge': ('fridge', 'fridge_shelly', 'GRAFANA_FRIDGE_TOKEN')}


def timestamp(value):
    parsed = dt.datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError('Timestamps must include a timezone')
    return parsed.astimezone(dt.timezone.utc).isoformat().replace('+00:00', 'Z')


def request(path, token=None, body=None, port=8181):
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer '+token
    call = urllib.request.Request(f'http://127.0.0.1:{port}'+path,
        data=json.dumps(body).encode() if body is not None else None, headers=headers)
    with urllib.request.urlopen(call, timeout=15) as result:
        return json.load(result) if port == 3000 or body is not None else result.status


def count(label, start, end, tokens):
    database, table, field = TARGETS[label]
    start, end = timestamp(start), timestamp(end)
    if dt.datetime.fromisoformat(start) >= dt.datetime.fromisoformat(end):
        raise ValueError('Expected a positive fixed query interval')
    rows = request('/api/v3/query_sql', tokens[field],
                   {'db': database, 'q': f"SELECT count(*) AS n FROM {table} WHERE time >= '{start}' AND time < '{end}'", 'format': 'json'})
    if (not isinstance(rows, list) or len(rows) != 1 or type(rows[0].get('n')) is not int
            or rows[0]['n'] < 0):
        raise RuntimeError('Unexpected count response')
    return rows[0]['n']


def capture(tokens, historical_day):
    now = dt.datetime.now(dt.timezone.utc)
    day = dt.datetime.combine(dt.date.fromisoformat(historical_day), dt.time(), dt.timezone.utc)
    windows = {'fermentation': {'start': day.isoformat(), 'end': (day+dt.timedelta(days=1)).isoformat()},
               'fridge': {'start': (now-dt.timedelta(minutes=30)).isoformat(), 'end': now.isoformat()}}
    for label, window in windows.items():
        window['count'] = count(label, window['start'], window['end'], tokens)
        if window['count'] == 0:
            raise RuntimeError('Empty '+label+' baseline; choose an existing historical day or inspect live ingestion')
    return {'schema': 1, 'captured_utc': timestamp(now.isoformat()), 'windows': windows}


def compare(baseline, tokens):
    if baseline.get('schema') != 1 or set(baseline.get('windows', {})) != set(TARGETS):
        raise ValueError('Unexpected baseline format')
    for label, window in baseline['windows'].items():
        if type(window['count']) is not int or window['count'] <= 0:
            raise ValueError('Baseline must contain positive sample counts')
        observed = count(label, window['start'], window['end'], tokens)
        if observed != window['count']:
            raise RuntimeError(f'{label} fixed-window count changed: expected {window["count"]}, observed {observed}')
        print(f'{label}: fixed-window count preserved ({observed})')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--capture', action='store_true')
    mode.add_argument('--compare', action='store_true')
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--historical-day', default='2026-10-22')
    parser.add_argument('--require-new-fridge', action='store_true')
    parser.add_argument('--wait-seconds', type=int, default=0)
    args = parser.parse_args()
    if not 0 <= args.wait_seconds <= 300 or (args.capture and args.require_new_fridge):
        parser.error('Use a 0-300 second wait; fresh ingestion is checked only in comparison mode')
    env = ROOT/'secrets/runtime.env'
    if env.is_symlink() or env.stat().st_mode & 0o077:
        raise RuntimeError('Runtime credentials must be a private regular file')
    tokens = dict(line.split('=', 1) for line in env.read_text().splitlines() if line and not line.startswith('#'))
    if request('/health', tokens['GRAFANA_FERMENTATION_TOKEN']) != 200:
        raise RuntimeError('InfluxDB health failed')
    if request('/api/health', port=3000).get('database') != 'ok':
        raise RuntimeError('Grafana database health failed')
    if args.capture:
        baseline = capture(tokens, args.historical_day)
        # Exclusive creation prevents an old acceptance record being silently overwritten.
        fd = os.open(args.baseline, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, 'w') as stream:
            json.dump(baseline, stream, indent=2)
            stream.write('\n')
        print('Private baseline captured; no database writes performed.')
    else:
        if args.baseline.is_symlink() or args.baseline.stat().st_mode & 0o077:
            raise RuntimeError('Baseline must be a private regular file')
        baseline = json.loads(args.baseline.read_text())
        compare(baseline, tokens)
        if args.require_new_fridge:
            until = time.monotonic()+args.wait_seconds
            while True:
                observed = count('fridge', baseline['captured_utc'], dt.datetime.now(dt.timezone.utc).isoformat(), tokens)
                if observed:
                    print(f'New post-baseline fridge readings: {observed}')
                    break
                if time.monotonic() >= until:
                    raise RuntimeError('No new fridge readings yet; inspect collector health before acceptance')
                time.sleep(min(5, max(0, until-time.monotonic())))
    print('Local health/data checks passed. Browser datasource/dashboard and remote access checks remain separate.')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, RuntimeError, KeyError) as error:
        # HTTP errors are summarized without response bodies or credential material.
        if isinstance(error, urllib.error.HTTPError):
            raise SystemExit('Read-only request failed: HTTP '+str(error.code)) from None
        raise SystemExit('Check failed: '+str(error)) from None
