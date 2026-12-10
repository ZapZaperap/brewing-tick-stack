#!/usr/bin/env python3
"""Validate an explicitly configured storage mount without creating any paths."""
import argparse
import json
from pathlib import Path
import re
import subprocess


def validate_storage(mount_point, expected_uuid, destination):
    mount = Path(mount_point)
    target = Path(destination)
    if not expected_uuid or not re.fullmatch(r'[A-Fa-f0-9-]{36}', expected_uuid):
        raise RuntimeError('A filesystem UUID is required')
    for path in (mount, target):
        if not path.is_absolute() or not re.fullmatch(r'/[A-Za-z0-9_./-]+', str(path)):
            raise RuntimeError('Storage paths must be simple absolute paths')
        if path.resolve() != path:
            raise RuntimeError('Storage paths must be canonical and have no symlink ancestors')
    if mount == Path('/') or target == mount or not target.is_relative_to(mount):
        raise RuntimeError('Destination must be strictly beneath the explicit storage mount')
    result = subprocess.run(['findmnt', '--json', '--mountpoint', str(mount),
                             '--output', 'TARGET,UUID'], capture_output=True, text=True,
                            timeout=15, check=False)
    if result.returncode:
        raise RuntimeError('Required storage filesystem is not mounted')
    filesystems = json.loads(result.stdout).get('filesystems', [])
    if len(filesystems) != 1:
        raise RuntimeError('Expected exactly one mounted filesystem')
    found = filesystems[0]
    if found.get('target') != str(mount) or (found.get('uuid') or '').lower() != expected_uuid.lower():
        raise RuntimeError('Mounted storage filesystem identity does not match')
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mount-point', required=True)
    parser.add_argument('--expected-uuid', required=True)
    parser.add_argument('--path', required=True)
    args = parser.parse_args()
    try:
        validate_storage(args.mount_point, args.expected_uuid, args.path)
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as error:
        raise SystemExit('Storage validation failed: '+str(error)) from None
    print('Storage mount identity and destination verified; no paths created.')


if __name__ == '__main__':
    main()
