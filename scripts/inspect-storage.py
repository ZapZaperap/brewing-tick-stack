#!/usr/bin/env python3
"""Read-only storage accounting. Run with sudo; no files or services are changed."""
import argparse
import os
from pathlib import Path
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    if os.geteuid() != 0:
        raise SystemExit('Run with sudo for complete accounting of protected directories.')
    root = Path(__file__).resolve().parents[1]
    for directory in ['/', '/var', '/var/lib', '/var/lib/docker',
                      '/var/lib/containerd', str(root), '/home/josias/.codex/packages']:
        if not Path(directory).exists():
            continue
        print('\nAllocated space on the same filesystem beneath '+directory, flush=True)
        try:
            result = subprocess.run(['du', '-x', '-B1', '--max-depth=1', directory],
                                    capture_output=True, text=True, timeout=300, check=False)
        except subprocess.TimeoutExpired:
            print('INCOMPLETE: directory scan exceeded 300 seconds', flush=True)
            continue
        rows = []
        for line in result.stdout.splitlines():
            size, name = line.split('\t', 1)
            rows.append((int(size), name))
        for size, name in sorted(rows, reverse=True):
            print(f'{size / 1024**3:8.2f} GiB  {name}', flush=True)
        if result.returncode:
            print('INCOMPLETE: du returned '+str(result.returncode), flush=True)
            print(result.stderr.strip(), flush=True)
    print('\nRoot filesystem block accounting', flush=True)
    stat = os.statvfs('/')
    print(f'Used: {(stat.f_blocks-stat.f_bfree)*stat.f_frsize/1024**3:.2f} GiB')
    print(f'Available to ordinary users: {stat.f_bavail*stat.f_frsize/1024**3:.2f} GiB')
    print(f'Free but reserved/unavailable: {(stat.f_bfree-stat.f_bavail)*stat.f_frsize/1024**3:.2f} GiB')
    seen = set()
    deleted = 0
    device = os.stat('/').st_dev
    for process in Path('/proc').iterdir():
        if not process.name.isdecimal():
            continue
        try:
            descriptors = list((process/'fd').iterdir())
        except OSError:
            continue
        for descriptor in descriptors:
            try:
                info = descriptor.stat()
                if info.st_dev == device and info.st_nlink == 0:
                    identity = (info.st_dev, info.st_ino)
                    if identity not in seen:
                        seen.add(identity)
                        deleted += info.st_blocks * 512
            except OSError:
                continue
    print(f'Deleted files still open on root filesystem: {deleted/1024**3:.2f} GiB')
    print('\nJournal allocation', flush=True)
    subprocess.run(['journalctl', '--disk-usage'], check=False, timeout=30)
    print('\nDocker object accounting (read-only; shared layers are not additive)', flush=True)
    if Path('/usr/bin/docker').exists():
        try:
            subprocess.run(['docker', 'system', 'df'], check=False, timeout=60)
        except subprocess.TimeoutExpired:
            print('INCOMPLETE: Docker accounting exceeded 60 seconds')
    print('\nNo cleanup, prune, package changes or service operations were performed.')


if __name__ == '__main__':
    main()
