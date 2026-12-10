#!/bin/sh
set -eu
# Keep the token out of process arguments. curl reads its config on stdin.
token=$(cat /run/secrets/influx-health-token)
printf 'header = "Authorization: Bearer %s"\n' "$token" |
  curl --config - --fail --silent --show-error --max-time 5 http://127.0.0.1:8181/health >/dev/null
