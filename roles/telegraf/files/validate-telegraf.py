#!/usr/bin/env python3
"""Offline TOML/schema check; deliberately never connects to MQTT or InfluxDB."""
import sys
import tomllib
from pathlib import Path

data = tomllib.loads(Path(sys.argv[1]).read_text())
for consumer in data.get('inputs', {}).get('mqtt_consumer', []):
    assert consumer['servers'] and consumer['topics'], 'MQTT server/topics required'
    assert consumer['data_format'] in {'value', 'json_v2'}, 'Unexpected payload parser'
    if consumer.get('name_override') == 'fermentation':
        assert consumer['data_type'] == 'float'
        assert consumer['tags']['batch']
        assert consumer['topic_parsing'][0]['tags'] == '_/_/device/metric'
for output in data.get('outputs', {}).get('influxdb_v3', []):
    assert output['database_tag'] == 'influxdb_database'
    assert output['exclude_database_tag'] is True
    assert output['database'] == 'telegraf'
