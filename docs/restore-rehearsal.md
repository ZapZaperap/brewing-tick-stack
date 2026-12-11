# Restore and ingestion rehearsal

The November 18 backup `20261118T204217556831Z` was copied to Arch; the operator
reported all eight checksum checks passed. Its Pi copy was then checksum-verified
again and restored into private working directories. Production services kept
running during all rehearsal work.

## Application restore

```sh
/tmp/brewing-iac-venv/bin/python -B scripts/rehearse-restore.py \
  backups-private/20261118T204217556831Z
```

The script creates only an internal Docker network, with no published ports.
InfluxDB keeps authentication enabled and uses its backed-up token/catalog state.
Grafana gets the original encryption key, plugins and database. Only the copied
admin password is reset to a random temporary value through stdin. The password
and existing datasource credentials are never printed or committed.

The initial test caught an important behavior: file provisioning with omitted
secureJsonData cleared the restored datasource tokens in this Grafana release.
That failed test affected only its disposable copy. The successful test disables
datasource file provisioning and edits only datasource URLs in a fresh offline
SQLite copy, preserving encrypted secrets. This tests restoration of existing
state; it does not prove production file provisioning without credential inputs.
The production project's datasource YAML still requires explicit non-empty
GRAFANA_FERMENTATION_TOKEN and GRAFANA_FRIDGE_TOKEN values. Never omit them or
substitute a write token silently.

A successful restore verified:

- Authenticated InfluxDB historical queries.
- Both saved Grafana datasource credentials through SQL/Flight SQL queries.
- Both exported dashboards, including full panel and variable definitions.
- Identical sample counts before/after restart: 433 fermentation rows from
  October 22 and 2,685 Shelly rows from November 17–18.
- A staging-only write surviving a clean container restart.

The source backup contained InfluxDB plugin 13.1.10, whereas the original
inspection recorded 13.1.3. The candidate Compose pin now matches 13.1.10;
no production plugin was upgraded by this work.

Native Python virtual environments are generated runtime state with absolute
host paths, so the source InfluxDB .venv was omitted only from the working copy.
No custom plugin source was found there. The original archive retains it.
Extraction deliberately maps ownership to the invoking account for unprivileged
staging containers. This is not a test of final numeric ownership on a fresh Pi;
the production restore must preserve or explicitly map ownership as reviewed.

## MQTT ingestion

After the application restore passes, use the printed successful workspace:

```sh
/tmp/brewing-iac-venv/bin/python -B scripts/rehearse-ingestion.py \
  restore-private/20261118T204217556831Z-6c5966d9b9
```

This reuses the successful private application copy. An isolated Mosquitto 2.0.21
broker uses copied password hashes and ACLs, plus a randomly credentialed test
publisher added only to that copy. Telegraf 1.39.3 uses the repository templates
and source fridge fragment, with test-local server addresses and a unique test
batch/client ID. Its container is a test harness; production Telegraf stays native.

The rehearsal verified authenticated ingestion of a synthetic 18.75 temperature
into fermentation with batch/device/metric tags and a numeric value, and a 7.25
fridge reading routed to the separate fridge database. Both records survived
application restarts; Grafana queried the new fermentation record using its
restored encrypted credentials. No message was sent to the production broker.

All four test images are version/digest pinned. The scripts stop and remove only
their own uniquely named containers and internal networks. Private logs, copied
state and results remain under restore-private, excluded from Git. Keep the
verified backup and its Arch copy; working copies are not replacement backups.

## Remaining validation

These scripts validate the applications and collector configuration, using
pinned containers and copied state. They do not apply the full Ansible playbook,
exercise its package installation or verify a real systemd reboot/idempotency.
Those need a disposable Raspberry Pi or matching ARM64 Debian 13 VM. LAN,
Tailscale, nginx reachability and final production ownership must also be checked
in the reviewed host/cutover procedure. Deployment gates remain false.

## Fresh December 11 checkpoint

The operator completed backup 20261211T131936055031Z on the SSD and confirmed
all eight off-host checksums. Local review matched them as well. A first isolated
restore attempt found an unexported native red_ale dashboard and stopped before
container startup. Review also preserved the native tilt-value filter and extra
read-only MQTT account in prepared project inputs.

After reconciling all three dashboard exports, the fresh restore passed. Before
and after restart, direct SQL and both Grafana datasource queries agreed on 433
historical fermentation rows and 2880 fridge sample rows. All three dashboard
specifications matched, saved encrypted credentials worked, and a staging-only
probe survived restart. The exact backup was never modified. No production data
mounts or ports were used; test containers/networks were removed. Original native
services stayed active. Temporary admin password/URL edits were confined to the
private test copy. See validation.md and cutover-runbook.md for acceptance scope.

The two December 11 review workspaces were copied and content/metadata verified
under `/mnt/ssd/brewing-tick-stack-artifacts/20261211-fresh-backup-review/restore-private/`.
The successful workspace is `20261211T131936055031Z-4691004760`; its results.json
records passed=true, both count samples, three dashboards and a persistent probe.
Only these self-created temporary SD copies were removed after archival; the
original checkpoint, live databases and historical artifact archives were not
modified. SD free space returned to about 9.6 GiB.
