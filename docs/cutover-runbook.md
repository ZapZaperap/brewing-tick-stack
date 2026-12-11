# Application-only production cutover

Completed and accepted on December 11, 2026; see [the execution record](cutover-record.md).
This retained procedure is not authorization to stop services, copy
production state, disable native units or deploy. Obtain explicit approval for
the maintenance window first. Run phases interactively on the Pi, in order,
and stop on unexpected results. No Pi reboot is included.

## Checkpoint and scope

Backup 20261211T131936055031Z passed all eight checksums locally and on Arch.
The cold pause/resume was 54.4 seconds. Review confirmed Grafana SQLite integrity,
original numeric owners, plugin 13.1.10, matching encryption key and unchanged
encrypted datasource tokens. Prepared inputs preserve the additional read-only
fridge-monitor account, the 0 < value < 25 tilt query filter, and all three
current dashboards (adpnqvv, 652d5d20, adtls6d/red_ale). Collector credentials,
fridge inputs and nginx configs match the checkpoint. Both processing-engine
trigger counts are zero; only the generated native .venv occupies plugins.

The operator confirmed no external direct InfluxDB clients. Native Grafana's
server domain/root URL match the runtime inputs. Its active 30s recording-rule
timeout (versus the 10s default) is explicitly preserved in private runtime.env. Exact images are cached and
the target Compose project is unused. All six services were active/enabled at
review. The first handover uses cutover-applications.yml: shared deployment
preflights plus ONLY tick_stack. Existing Docker must be running and Telegraf
stopped. No package, broker, collector-config or nginx roles are executed.
The additional ispindel-funnel nginx site is preserved unchanged.

Reserve 15 minutes. A final cold checkpoint uses a 300-second copy cap; app
readiness and natural telemetry checks add time. Roll back within the agreed
window if readiness/acceptance fails without an immediate fix. MQTT samples
while the collector is stopped may be missed. Do not promise zero data loss.
Mosquitto, nginx, Tailscale, Immich and Minecraft stay running.

## 0. Readiness before the approved window

Use one Pi shell throughout:

```sh
cd /home/josias/codex_proj/brewing-tick-stack
git status --short --branch
git rev-parse HEAD
python3 scripts/validate-secrets.py secrets
python3 scripts/storage_guard.py --mount-point /mnt/ssd \
  --expected-uuid 325b958e-06c4-4d4b-8cc7-7982b90fd67f \
  --path /mnt/ssd/brewing-tick-stack
df -h / /mnt/ssd
systemctl is-active telegraf grafana-server influxdb3-core mosquitto nginx docker
systemctl is-enabled telegraf grafana-server influxdb3-core mosquitto nginx docker
sudo test ! -e /mnt/ssd/brewing-tick-stack
sudo docker ps -a --filter label=com.docker.compose.project=brewing-tick-stack
```

Require clean/reviewed source, valid private inputs, correct UUID, ample space,
all six services active/enabled, absent target and empty target-project container
list. Stop for review if a previous target/container exists; never merge a new
native snapshot over a database previously used by replacement containers.
Recheck versions against group_vars/all/main.yml and image cache before downtime.
No updates, downgrades, image downloads or concurrent configuration/credential
changes belong in the window. Keep the verified Arch checkpoint available.
If the /tmp Ansible environment has disappeared, recreate it from
requirements-dev.txt before the window, not while services are stopped.

## 1. Capture current data and stop native writers

ONLY AFTER EXPLICIT WINDOW APPROVAL:

```sh
brewing_cutover_id=$(date -u +%Y%m%dT%H%M%SZ)
brewing_cutover_baseline="$PWD/secrets/cutover-baseline-$brewing_cutover_id.json"
sudo systemctl stop telegraf
python3 scripts/check-cutover-data.py --capture \
  --baseline "$brewing_cutover_baseline" --historical-day 2026-10-22
sudo systemctl stop grafana-server influxdb3-core
systemctl is-active telegraf grafana-server influxdb3-core
pgrep -x 'telegraf|grafana|grafana-server|influxdb3'
```

Capture must have positive fixed-window counts (reviewed historical sample: 433).
Expected after stopping: all three units inactive and no listed process. The
inactive/nonmatch commands return nonzero by design. Investigate any actual
writer before continuing. On interruption/failure use rollback; do not leave
the stopped stack unattended. Baseline capture performs only read-only queries
and writes a private acceptance record, not database data.

## 2. Final cold checkpoint with services remaining stopped

```sh
sudo python3 scripts/backup-native.py --create --max-pause-seconds 300 \
  --backup-root /mnt/ssd/brewing-tick-stack-backups \
  --storage-mount /mnt/ssd \
  --storage-uuid 325b958e-06c4-4d4b-8cc7-7982b90fd67f
```

Record the NEW backup ID; require a verified cold archive. All three units
remaining inactive is EXPECTED here: the helper restores their prior stopped
states. Its watchdog does not resume services that were initially inactive.
The verified off-host checkpoint predates this final copy; original SD state is
also retained. Transfer this final checkpoint to Arch after cutover/rollback,
without extending downtime for file transfer.

## 3. Stage and verify the current cold state

Recheck the mount and absence of writers. Create a NEW target only:

```sh
sudo python3 scripts/storage_guard.py --mount-point /mnt/ssd \
  --expected-uuid 325b958e-06c4-4d4b-8cc7-7982b90fd67f \
  --path /mnt/ssd/brewing-tick-stack
sudo install -d -o root -g root -m 0755 /mnt/ssd/brewing-tick-stack/state/influxdb3
sudo rsync -aHAX --numeric-ids /var/lib/influxdb3/data/ \
  /mnt/ssd/brewing-tick-stack/state/influxdb3/data/
sudo rsync -aHAX --numeric-ids --exclude='/.venv/' /var/lib/influxdb3/plugins/ \
  /mnt/ssd/brewing-tick-stack/state/influxdb3/plugins/
sudo rsync -aHAX --numeric-ids /var/lib/grafana/ \
  /mnt/ssd/brewing-tick-stack/state/grafana/
```

The generated native .venv alone is omitted from the container copy, as
rehearsed. Original state and virtual environment remain untouched. Compare
ALL copies with checksum dry runs (no actual delete operation):

```sh
sudo rsync -aHAX --numeric-ids --checksum --dry-run --delete --itemize-changes \
  /var/lib/influxdb3/data/ /mnt/ssd/brewing-tick-stack/state/influxdb3/data/
sudo rsync -aHAX --numeric-ids --checksum --dry-run --delete --itemize-changes \
  --exclude='/.venv/' /var/lib/influxdb3/plugins/ \
  /mnt/ssd/brewing-tick-stack/state/influxdb3/plugins/
sudo rsync -aHAX --numeric-ids --checksum --dry-run --delete --itemize-changes \
  /var/lib/grafana/ /mnt/ssd/brewing-tick-stack/state/grafana/
sudo stat -c '%u:%g %a %n' /mnt/ssd/brewing-tick-stack/state/influxdb3/data \
  /mnt/ssd/brewing-tick-stack/state/influxdb3/plugins \
  /mnt/ssd/brewing-tick-stack/state/grafana
sudo python3 - <<'PYCODE'
import sqlite3
p = 'file:/mnt/ssd/brewing-tick-stack/state/grafana/grafana.db?mode=ro'
c = sqlite3.connect(p, uri=True)
assert c.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
c.close()
print('Staged Grafana SQLite integrity: ok')
PYCODE
```

Require no itemized differences and successful exits. Expected owners: InfluxDB
999:985, Grafana 103:106. Only after all copy/ownership/integrity checks pass:

```sh
sudo touch /mnt/ssd/brewing-tick-stack/state-restored
sudo systemctl disable grafana-server influxdb3-core
```

The native units were confirmed enabled before cutover. Disabling prevents
boot-time competition; do not mask/uninstall them. Original databases remain
at their exact SD paths.

## 4. Deploy only the application role

```sh
ANSIBLE_HOME=/tmp/brewing-review-ansible \
ANSIBLE_LOCAL_TEMP=/tmp/brewing-review-local \
/tmp/brewing-review-venv/bin/ansible-playbook \
  -i inventory/hosts.yml --limit jpi4 playbooks/cutover-applications.yml \
  --ask-become-pass -e ansible_connection=local \
  -e @docs/production-ssd-vars.example.yml \
  -e deployment_approved=true -e application_state_ready=true -e migration_approved=true
```

Run on the Pi, not Arch. Never use --diff for secret tasks. Approval flags are
not persisted in Git. The role supplies the matching Grafana key, explicit
query tokens, host mount/UUID check and required identity bind. It uses cached
pinned images and a bounded readiness wait.

Before resuming the collector:

```sh
python3 scripts/check-cutover-data.py --compare --baseline "$brewing_cutover_baseline"
sudo docker compose --project-directory /mnt/ssd/brewing-tick-stack \
  --env-file /mnt/ssd/brewing-tick-stack/container-identities.env ps
```

Require both containers healthy and BOTH fixed-window counts unchanged. Then:

```sh
sudo systemctl start telegraf
python3 scripts/check-cutover-data.py --compare --baseline "$brewing_cutover_baseline" \
  --require-new-fridge --wait-seconds 180
```

Open usual LAN/Tailscale browser links. Verify both datasources and all three
dashboards, Batch/time selection, the retained tilt filter and Grafana Live
where used. An offline hydrometer cannot prove fresh fermentation ingestion;
require preserved history and naturally arriving fridge readings, and check new
fermentation when the sensor is active. Do not publish production fridge/Shelly
control messages as probes. Verify host 8181/3000 now bind only to loopback,
native applications are inactive/disabled, and the Compose unit enabled/active.
No reboot is authorized. Keep native state, original configs and rollback images.

## Rollback on failed acceptance

Stop collector/replacement writers first. Direct container stopping below does
not require the SSD's working directory/config to be available:

```sh
sudo systemctl stop telegraf
sudo systemctl disable --now brewing-tick-stack.service
sudo python3 - <<'PYCODE'
import subprocess
q = ['docker', 'ps', '-q', '--filter', 'label=com.docker.compose.project=brewing-tick-stack']
ids = subprocess.check_output(q, text=True).split()
if ids:
    subprocess.run(['docker', 'stop', '--time', '60', *ids], check=True)
assert not subprocess.check_output(q, text=True).strip(), 'Replacement containers still running'
print('No replacement writers remain')
PYCODE
```

If the unit was never created, systemctl may report not-found; still run the
container check/stop. A missing SSD may make its ExecStop fail; direct Docker
stop is then still required. Do not continue while replacement containers run
or Docker status is unavailable. Manual stop plus disabling the unit prevents
normal unless-stopped restart. Never restart the shared Docker daemon or touch
unrelated containers.

If no baseline was captured before an early failure, omit the comparison lines
below and verify native health/data directly before accepting recovery.

This application-only route leaves native configs unchanged; it needs no native
config restore/removal. Restore the recorded enabled states and start native
applications against their UNTOUCHED SD directories:

```sh
sudo systemctl enable influxdb3-core grafana-server
sudo systemctl start influxdb3-core grafana-server
python3 scripts/check-cutover-data.py --compare --baseline "$brewing_cutover_baseline"
sudo systemctl start telegraf
python3 scripts/check-cutover-data.py --compare --baseline "$brewing_cutover_baseline" \
  --require-new-fridge --wait-seconds 180
```

If failure preceded baseline capture, inspect native health directly; do not
fabricate a comparison. Preserve failed SSD state/logs and final backup privately.
Post-cutover container writes and Grafana edits remain on SSD and are not merged
back automatically. Reconcile them separately. Never restore over a running
database or point a native binary at container-modified state. Review the
failure before retrying.
