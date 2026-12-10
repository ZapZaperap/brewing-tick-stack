# Validation record

No Ansible deployment or state migration has been run against production.
The separate, explicitly approved native InfluxDB recovery is documented in
[the recovery record](influxdb-recovery.md).

Completed:

- Arch VM helper plan and five fixture tests passed: ARM64 emulation flags,
  loopback-only forwarding, cloud-init SSH/identity configuration, exact image
  manifest selection and rejection of checksum mismatches. Arch QEMU boot, cloud-init, strict SSH host-key verification and the guest
  identity marker passed. No VM was started on the production Pi.

- Seven native-backup fixture tests passed, covering real tar verification,
  archive errors/timeouts, unexpected writers, preserved inactive services,
  configurable pause budgets and matching watchdogs. These tests use fake services.
- The November 18 native backup completed and verified after an initial timeout;
  the successful pause/resume took 159.5 seconds. The operator confirmed all eight
  checksums passed after transfer to Arch. Backup ID: 20261118T204217556831Z.
- The full application restore and authenticated MQTT ingestion rehearsals passed
  against copied state; see [the detailed record](restore-rehearsal.md). Saved
  Grafana credentials, SQL queries, full dashboards and persistence were verified.

- Ansible Core 2.22.0 syntax checks for site.yml and prepare-firewall.yml.
- ansible-lint 26.11.0 offline check: zero failures/warnings, production profile.
- Docker Compose config with synthetic secrets in a temporary directory.
- Git ignore rules verified for the private report and credential inputs.
- Both current Grafana v2 dashboard resources exported from a read-only SQLite
  transaction; existing credentials captured only into ignored private files.
- Offline schema/dashboard/exposure/deployment-gate checks passed, including
  scanning public Git candidate files against known captured literal secrets.
- Live nginx config passed `sudo nginx -t`; no reload was performed.
- Mosquitto config passed the three-second private-network transient-unit test;
  the production broker was not restarted.
- Python syntax compilation for the capture/validation helpers.
- Remote manifests confirm both exact application tags have ARM64 builds;
  ARM64 manifest digests are pinned in Compose.
- The selected InfluxDB image contains curl; Grafana contains wget.
- Isolated InfluxDB startup/health smoke test passed with UID 999, tmpfs state,
  the preserved node ID/scan limit and no networking/published ports.
- Rendered Telegraf config checked for normal and escaped batch identifiers;
  shared fridge fragment also passes the offline structural validator.
- Generated Compose systemd unit passed `systemd-analyze verify` outside the
  sandbox; it also emitted an unrelated inaccessible fritz-monitor unit warning.
- Isolated Grafana startup/provisioning smoke test passed as UID 103 with
  synthetic tokens and tmpfs state. Both dashboards were readable through the
  v2 API with matching titles, panel counts and full variable definitions.

Arch host rehearsal (operator handoff, reviewed December 10):

- Debian 13.8 ARM64 QEMU guest: target verification `ok=5 changed=0 failed=0`.
- First deployment completed after correcting Mosquitto hash compatibility and
  extending cold startup timing: resumed recap `ok=34 changed=22 failed=0`.
- Full second site.yml run: `ok=55 changed=0 failed=0`, with no handlers.
- Unattended upgrades independently updated/restarted nginx during that run.
  The operator restored exact nginx/nginx-common deb13u7 packages from a
  signature-verified Debian Security Snapshot and held them in the VM only.
  The nginx role recheck was `ok=8 changed=0 failed=0`, with unchanged start times.
- Fresh guest accounts collided with source container IDs. Synthetic state used
  dedicated IDs Grafana 20103:20103 and InfluxDB 20999:20999. Configurable project
  defaults retain the source Pi IDs. The VM used 360s health grace and 600s wait.
- Before/after reboot, both containers were healthy; Docker, broker, collector,
  proxy and Compose unit started automatically. Boot ID changed. UFW remained
  active and application ports remained guest-loopback only.
- MQTT fermentation readings 20.125 then 20.375 and fridge readings 7.875 then
  8.125 reached the correct databases. Pre-reboot records persisted. Both Grafana
  datasources queried them through nginx; both exported dashboards loaded.
- VM was cleanly shut down; QEMU exited 0. No production changes were made.
  The report and public patch were transferred for review; synthetic credentials
  and VM files remain on Arch. Independent cloud-image signature verification
  was not performed; the HTTPS manifest SHA512 check passed.
- Production credential scope and nginx update policy remain separate decisions.

Limitations and pending checks:

- The disposable Debian ARM64 host rehearsal passed; physical Pi cutover and
  LAN/Tailscale reachability remain untested. The synthetic VM used separate
  admin tokens per function, not least-privilege production credentials.
- File provisioning without secureJsonData cleared credentials in the failed
  staging test. The successful restore preserves existing datasource records;
  production file provisioning still needs explicit valid token inputs.
- Grafana 13.2 emitted a managedFields schema diagnostic while provisioning a
  v2 resource, although the dashboards' API round-trip checks passed. Review
  this upstream behavior and test file updates on staged state before cutover;
  the project does not suppress the diagnostic or change dashboard schemas.
- Full second-run idempotency passed on the disposable VM. Running the
  playbook on the live Pi still requires separate deployment approval.
- The verified pre-recovery InfluxDB snapshot was tested on isolated copies:
  unchanged state reproduced the collision, quarantine of the sole empty tail
  WAL restored durable writes across restart and preserved sampled history.
  Production authenticated queries confirmed resumed fridge writes and preserved
  fermentation samples. This is not a full IaC migration rehearsal, retention
  audit or off-host backup exercise.

Run checks using the README commands after capture. Smoke containers use tmpfs
state, no external networking or host ports, synthetic tokens, and no production
mounts. They do not validate LAN/Tailscale reachability or persistent-state
compatibility. The WAL recovery result comes from the separate snapshot-copy
and authenticated production checks, not merely a successful image startup.

Implementation references:

- [InfluxDB installation and image versioning](https://docs.influxdata.com/influxdb3/core/install/)
- [InfluxDB CLI settings](https://docs.influxdata.com/influxdb3/core/reference/cli/influxdb3/serve/)
- [Grafana provisioning, including v2 resource files](https://grafana.com/docs/grafana/latest/administration/provisioning/)
- [Grafana SQL datasource configuration](https://grafana.com/docs/grafana/latest/datasources/influxdb/configure/)
