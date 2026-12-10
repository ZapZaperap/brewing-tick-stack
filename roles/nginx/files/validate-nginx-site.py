#!/usr/bin/env python3
"""Parse the candidate site without reloading nginx or binding sockets."""
import subprocess
import sys
import tempfile
from pathlib import Path

candidate = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory(prefix='brewing-nginx-') as directory:
    config = Path(directory) / 'nginx.conf'
    config.write_text('events {}\nhttp {\ninclude "'+str(candidate)+'";\n}\n')
    subprocess.run(['/usr/sbin/nginx', '-t', '-c', str(config)], check=True)
