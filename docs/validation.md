# Validation record

The approved production application cutover completed on December 11, 2026.
See [the execution record](cutover-record.md) for acceptance and remaining follow-up.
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

SSD preparation source validation (December 10):

- Eight storage/restore fixtures passed: exact/missing/wrong mount identity,
  fallback directories, symlink/outside paths, no creation by preflight, local/SSD
  boot-unit rendering and explicit external-backup checksum verification.
- Thirteen native-backup fixtures passed, including external destination
  identity/boundary checks and mount loss before/during fake service pauses.
  The tests use fake services; no live cold backup was run.
- Ansible syntax and production-profile lint passed. Both local and SSD systemd
  unit renders passed systemd-analyze verify. Public Python sources parsed.
- Compose config with synthetic inputs passed, including required read-only
  storage-identity file binds with create_host_path:false. Containers were not
  started by this config check.
- Read-only storage_guard.py validation accepted the real Pi SSD mount UUID and
  proposed destination without creating paths. Offline secret checks passed.
- The targeted missing-SSD Docker/reboot integration subsequently passed on
  the disposable VM, as reported in the operator handoff below.
- Earlier artifact transfer and approved SD cleanup completed after fresh content
  and metadata comparisons; SD free space increased to 9.66 GiB. Live database
  placement, Docker daemon storage and production service settings are unchanged.

Arch SSD integration acceptance (operator handoff, reviewed December 10):

- Tested the allowlisted current public working tree, including uncommitted
  storage changes. No source patch was required; no production changes occurred.
- Debian 13.8 ARM64 guest with a dedicated loop-backed ext4 test filesystem.
  All eight storage/restore and thirteen native-backup fixtures passed on Arch.
- SSD-backed deployment and full idempotence run passed:
  `ok=60 changed=0 unreachable=0 failed=0`; no service/container restarts.
- Normal reboot mounted the filesystem before application startup. Both containers
  became healthy. Existing readings persisted; new fermentation/fridge readings
  passed InfluxDB, both Grafana datasource queries and both dashboards.
- Wrong UUID failed preflight before target creation. An unavailable backing image
  blocked systemd startup. Docker rejected a missing identity bind on manual
  start and on the isolated probe's daemon restart after reboot. Inspection
  before remounting found no fallback application state on guest root storage.
- Restoring the image recovered the stack, preserved both earlier reading pairs
  and permitted fresh ingestion. Clean shutdown completed with QEMU exit 0.
- These are operator-reported guest results, not a physical Pi deployment or
  physical USB power/SSD reliability test. A fresh production-native SSD backup,
  off-host verification and approved cutover remain pending.

Fresh native checkpoint and cutover preparation (December 11):

- Backup 20261211T131936055031Z completed on SSD; cold archive verified and all
  three paused services resumed active. Pause/resume: 54.4 seconds. The operator
  confirmed all eight checksums on Arch; local re-verification also passed.
- Fresh SQLite integrity was ok. Captured collector credentials, fridge input,
  native Grafana key/root URL and datasource ciphertext still match. Source
  owners remain InfluxDB 999:985 and Grafana 103:106. Plugin remains 13.1.10;
  both processing-engine trigger counts are zero.
- Drift review preserved new read-only MQTT account fridge-monitor, the native
  0 < value < 25 tilt query filter and third dashboard adtls6d/red_ale. The first
  restore attempt stopped at the missing export before starting test containers;
  all three reviewed exports are now required by offline validation/smoke checks.
- Fresh isolated restore then passed: 433 fermentation and 2880 fridge sample
  rows matched before/after restart, both encrypted datasource credentials worked,
  all three full dashboard definitions matched, and a staging-only probe persisted.
  No production mounts/ports/writes were used; containers/network were removed.
- Application-only cutover entry point passed syntax/lint. Shared preflight
  tasks were compared as parsed YAML to the previous site.yml and are identical;
  full-site role order is unchanged. The new entry point selects only tick_stack
  and adds existing-Docker/stopped-collector requirements. It subsequently ran successfully during the approved production
  cutover and does not add a new application runtime configuration.
- Five fixtures passed for fixed-window acceptance, loss/empty-sample refusal,
  timestamp validation and fractional-second windows. Native read-only acceptance
  queries succeeded. The exact proposed procedure is in cutover-runbook.md.
- Operator confirmed no remote direct InfluxDB clients. All seven private inputs
  validate, with existing fermentation credential explicitly reused for health;
  no tokens were minted/rotated. Production cutover and its window remain pending.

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
