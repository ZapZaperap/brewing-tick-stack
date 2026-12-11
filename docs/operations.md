# Operations

## Deployment prerequisites

The supported target is Raspberry Pi OS/Debian 13 arm64 with systemd and SSH.
Start with the standard Raspberry Pi OS package repositories configured. This
project adds the observed InfluxData and Docker repositories with captured
public signing keys; verify their fingerprints with the vendors before use.
It installs pinned observed package versions. If a vendor removes a version,
deployment should fail rather than silently upgrade. Mirror reviewed packages
for long-term rebuilds. Do not hold shared Docker packages without considering
Immich and other host workloads.

Install controller tools in an isolated virtual environment:

```sh
python3 -m venv /tmp/brewing-iac-venv
/tmp/brewing-iac-venv/bin/pip install -r requirements-dev.txt
```

Update inventory/hosts.yml for the intended target and verify its SSH host key.
For a fresh Pi, review `lan_subnet` and run the optional fresh-host firewall
playbook before site.yml:

```sh
/tmp/brewing-iac-venv/bin/ansible-playbook playbooks/prepare-firewall.yml \
  --ask-become-pass -e firewall_prepare_approved=true
```

It allows the trusted LAN and tailscale0 interface, then enables default-deny
incoming/default-allow outgoing policy. Confirm your SSH path is covered before
running it. It does not install/authenticate Tailscale or reproduce unrelated
Minecraft/forwarding rules. Do not run it on the existing shared Pi without a
separate firewall review. site.yml itself preserves existing rules and requires
UFW to be active. Authenticate Tailscale separately on a fresh host if desired;
no authentication key is stored or managed here.

Copy secrets to the controller following secrets/README.md. Restore and validate
application state separately as described below. The stack role refuses to
create missing application state silently. All roles are behind preflight
gates; checking syntax requires no host changes.

```sh
ANSIBLE_LOCAL_TEMP=/tmp/brewing-ansible-local /tmp/brewing-iac-venv/bin/ansible-playbook --syntax-check playbooks/site.yml
```

For a fresh host or separately reviewed full-role adoption, after the migration
review, approved cutover and successful restoration:

```sh
/tmp/brewing-iac-venv/bin/ansible-playbook playbooks/site.yml --ask-become-pass \
  -e deployment_approved=true -e application_state_ready=true \
  -e migration_approved=true
```

Use `migration_approved` only on a target with pre-existing native application
state. Leave all gates false in Git. `--check` is useful after the first real
deployment; it cannot validate creation-dependent commands on a blank host.
Never use `--diff` with private inputs. Configuration writes and restarts on the
source Pi still require the explicit approval requested in the original task.

Docker data is staged at `/srv/brewing-tick-stack/state/influxdb3/{data,plugins}`
and `/srv/brewing-tick-stack/state/grafana`. Container users default to the numeric
source owners, InfluxDB 999:985 and Grafana 103:106. Override `influxdb_uid`,
`influxdb_gid`, `grafana_uid` and `grafana_gid` for separately prepared state
when those IDs belong to unrelated accounts. The role writes the same IDs to
`container-identities.env` and private secret-file ownership. Any state ownership
change must happen with the stack stopped. Restore ownership explicitly;
the playbook does not recursively chown databases. On a fresh host, verify these
numeric IDs do not expose files to unrelated accounts. Top-level state
directories should not allow access by other users. Docker Compose binds
secrets read-only; host file ownership must allow the configured container user
to read each secret, regardless of Compose secret mode metadata.

The boot unit starts Compose with `--wait`; containers have restart policies.
`stack_health_start_period` defaults to `60s` and `stack_compose_wait_timeout`
to 180 seconds. The emulated ARM64 rehearsal used `360s` and 600 seconds.
Manual Compose commands must use the generated `container-identities.env`
so they use the deployed identities and health timing.
Docker health status alone does not restart an unhealthy but running process.
Telegraf retries output writes but its default memory buffer is finite and not
durable across restart. The role is ordered after application startup for a
fresh deployment. No host firewall rules, Tailscale settings, Docker daemon
settings or unrelated Docker workloads are changed by these roles.

For the first switch on the existing native Pi, use
[cutover-runbook.md](cutover-runbook.md) and cutover-applications.yml instead.
That entry point shares all existing deployment guards and selects only the
rehearsed application role; it does not rewrite shared native configurations
or install/restart packages. It additionally requires Docker running and
Telegraf stopped during the approved handover.

## State on an external SSD

See [SSD preparation](ssd-storage.md) and production-ssd-vars.example.yml.
Configure stack_root, stack_storage_mount and stack_storage_uuid together using
extra-vars. The exact mount/UUID is checked before deployment changes and on unit
startup. Both containers require a storage-identity file bind with host-path
creation disabled, in addition to the existing state binds. Do not create shadow
state/identity paths on the SD card or start Compose against an unmounted SSD.
The targeted disposable-VM test passed SSD-backed deployment, idempotence,
reboot ordering, wrong/missing mounts and Docker's missing-identity-bind refusal;
see validation.md. Physical SSD/USB reliability and production cutover remain
separate checks.

## Start a new fermentation batch

1. Choose a stable identifier and set `fermentation_batch` in
   group_vars/all/main.yml. Keep it a quoted string; the captured value is the
   literal `"null"`, not YAML null.
2. Confirm the changeover time and InfluxDB health. Arrange a short approved
   Telegraf restart when buffered metrics have drained. Queued MQTT values or
   retained messages can be attributed to the new batch on reconnection.
3. Run the reviewed playbook with the same deployment gates. Only changed
   configuration should trigger handlers. Verify newly ingested records and
   the dashboard variable. A stopped batch older than two days may not appear
   in the query; the captured dashboard also permits a custom value.

There is no batch-index writer or historical relabeling in this project.

## Inspect the stack

```sh
systemctl status mosquitto telegraf nginx brewing-tick-stack
journalctl -u mosquitto -u telegraf --since '30 minutes ago'
sudo nginx -t
sudo /usr/local/sbin/validate-brewing-mosquitto /etc/mosquitto/mosquitto.conf
sudo /usr/local/sbin/validate-brewing-telegraf /etc/telegraf/telegraf.conf
sudo docker compose --project-directory /srv/brewing-tick-stack --env-file /srv/brewing-tick-stack/container-identities.env ps
sudo docker compose --project-directory /srv/brewing-tick-stack --env-file /srv/brewing-tick-stack/container-identities.env logs --tail 100 influxdb grafana
ss -lnt
```

Telegraf validation is an offline TOML/structure check, not an ingestion test.
Do not run another collector with client ID `telegraf-mqtt` against production.
Mosquitto 2.0.21 lacks a config-check flag: the validator starts the candidate
for three seconds in a transient systemd unit with private networking and a
read-only filesystem. It neither binds host sockets nor receives live traffic.
nginx checks a candidate site before writing and the full configuration before
reload. Dashboard/SQL behavior still needs a restored staging database test.

For MQTT troubleshooting, use a separate read-only account/client ID and a
private client configuration file; never put a password in command arguments.
Do not publish test control messages to the fridge/Shelly namespaces.

The fermentation schema is table `fermentation`, tags batch/device/metric and
numeric field value, in database `telegraf`. The shared output routes records
tagged `influxdb_database=fridge` into database `fridge` and removes that routing
tag. The older exported dashboard intentionally still queries `mqtt_consumer`.

Grafana is published only on 127.0.0.1:3000. Host nginx listens on the existing
IPv4/IPv6 port 80 and supports Grafana Live WebSockets. LAN/Tailscale access
continues through nginx and the existing firewall. No TLS scheme or public
ingress is added. Internal Grafana-to-InfluxDB traffic uses Compose DNS.

## Back up and restore

For the current native installation, follow the guarded [Arch backup procedure](backup-to-arch.md).

The InfluxDB WAL incident was recovered separately as documented in
docs/influxdb-recovery.md. Take a fresh consistent backup for migration. Routine
deployment and backup scripts must never perform WAL quarantine or deletion.

Use an encrypted backup destination off the SD card, with enough space for
multiple full copies. Back up the entire state, not just Parquet files. Include
InfluxDB catalogs/WAL/token state/plugins, Grafana database/plugins and encryption
key, every service config/drop-in, broker password hashes and ACLs, Telegraf
environment files, private runtime files and the pinned source revision.

For a cold native backup, obtain approval for a short maintenance window and
stop Telegraf, Grafana and InfluxDB first. Keep Mosquitto up. Confirm that no
container or other InfluxDB writer exists. The following are operator commands,
not actions already executed:

```sh
sudo systemctl stop telegraf grafana-server influxdb3-core
systemctl is-active telegraf grafana-server influxdb3-core
pgrep -a -x influxdb3
```

Expect all units inactive and no InfluxDB process; inspect Docker separately.
Set BACKUP_DIR to an existing private encrypted/off-host mount, then capture:

```sh
sudo tar --numeric-owner --acls --xattrs -cpf "$BACKUP_DIR/native-state.tar" \
  /var/lib/influxdb3 /var/lib/grafana /etc/influxdb3 /etc/grafana \
  /etc/mosquitto /etc/telegraf /etc/nginx /etc/default/telegraf \
  /etc/systemd/system/telegraf.service.d
```

Record absent optional paths and add any effective application overrides found
during inspection. Keep these archives out of Git. Generate a checksum, list
archive contents, restore a copy and test it. A checksum alone is not a restore
test. Restart only services that were running before the window. InfluxDB is
now running after its separately approved recovery; record the actual state
before each maintenance window rather than relying on the old incident state.

To restore onto a new Pi, extract into a private staging directory. Copy the
complete contents of native `/var/lib/influxdb3/data` and `plugins` to
`/srv/brewing-tick-stack/state/influxdb3/`, and all Grafana state to
`/srv/brewing-tick-stack/state/grafana`. Preserve numeric owners and modes,
restore the original Grafana encryption key, and supply the private inputs.
Restore existing InfluxDB token state with the database, not by regenerating
tokens. Only after validation create `/srv/brewing-tick-stack/state-restored`
and enable `application_state_ready`. Keep the original native state intact.

For subsequent Compose backups, obtain approval for the downtime, stop Telegraf
and the `brewing-tick-stack` unit, and archive the entire stack directory and
native broker/collector/proxy configuration with numeric ownership. The unit
uses `docker compose stop`; do not use `down -v`. Restore into a separate
directory first, verify files/owners/secrets and run the same pinned images.

## Upgrades

Preserve a known-good backup and all current images/packages. Rehearse each
upgrade with an isolated restored copy and verify queries, retention, tokens,
both dashboards, plugin compatibility and ingestion. Update the image tag AND
ARM64 digest together; update plugin pins deliberately. Keep host package
upgrades separate from migration. Grafana/InfluxDB can change database format:
roll back by restoring the matching pre-upgrade state, never by running an old
binary against modified state. Signing-key expiry requires a reviewed public
key refresh, not disabling signature verification.
