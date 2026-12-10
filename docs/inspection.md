# Inspection: 2026-11-15

Current status: the native InfluxDB WAL incident described below has been
recovered after verified backup and isolated-copy tests. See
[the recovery record](influxdb-recovery.md). Earlier inactive/error observations
remain here as incident evidence, not current service health.

## Follow-up with approved host access

Sandbox escalation now works. `systemctl show` reports Mosquitto, Telegraf,
Grafana and nginx active/running. InfluxDB Core is enabled but inactive/dead.
No TCP listener on 8181 was observed. Docker lists only the three Immich
containers, with no InfluxDB container. This is a discrepancy from the assumed
working ingestion path; the reason and duration are not yet known. No restart
was attempted.

Grafana listens on 127.0.0.1:3000. nginx listens on wildcard port 80 and
Mosquitto on wildcard port 1883, both IPv4 and IPv6. Firewall reachability still
needs inspection. Passwordless sudo is unavailable (`sudo -n true` requires a
password), so protected configuration and privileged discovery remain pending.

## Verified from locally readable files

- Host kernel identifies `jpi4`, aarch64 Raspberry Pi kernel. OS reports Debian
  13.6 trixie. This is consistent with the stated 64-bit Pi platform.
- Installed dpkg versions: Mosquitto 2.0.21-1; Telegraf 1.39.3-1;
  InfluxDB Core 3.11.2-1; Grafana 13.2.0; nginx 1.26.3-3+deb13u7;
  Tailscale 1.104.5; Docker CE 5:29.8.0-1~debian.13~trixie.
- APT source files exist for InfluxData, Grafana, Docker, Tailscale, Raspberry Pi
  and Debian. Exact package origins and source contents remain to be verified.
- Enabled-unit symlinks exist for the six stack services, Docker, containerd,
  Tailscale and UFW. Symlinks establish configuration, not running status.
- Mosquitto main config: listener 1883 (no explicit bind address), anonymous
  access disabled, password file `/etc/mosquitto/passwd`, ACL file
  `/etc/mosquitto/fridge.acl`. ACL and password file were not read.
- Telegraf subscribes to `sensors/hydrom/#`, parses float values, overrides the
  measurement to `fermentation`, keeps batch/device/metric tags, and parses
  device and metric from `sensors/hydrom/+/+`. Client ID `telegraf-mqtt`, username
  `telegraf`. Active batch is the string `"null"`, not the example batch.
- Telegraf writes via `outputs.influxdb_v3` to `http://127.0.0.1:8181`, default
  database `telegraf`. `database_tag = "influxdb_database"` and
  `exclude_database_tag = true` implement additional routing. Secret assignment
  lines were redacted in tool output; values are not reproduced here.
- Debug file output uses `/tmp/telegraf-debug.out`, rotation 10MB, one archive.
- `/etc/telegraf/telegraf.d/fridge.conf` also consumes fridge temperatures,
  controller status and Shelly electrical telemetry, routed to database `fridge`.
  This shared workload is outside the original description and must survive.
- Telegraf vendor unit runs as `telegraf`, loads the main file and fragment
  directory, restarts on failure. Drop-ins load `telegraf.env` and `fridge.env`.
- InfluxDB config: node ID `primary-node`, file object store, data directory
  `/var/lib/influxdb3/data`, plugin directory `/var/lib/influxdb3/plugins`,
  query-file-limit `2000`. The vendor unit uses the Python launcher, state
  directory `/var/lib/influxdb3`, user/group `influxdb3`, umask 0027,
  restart on failure and substantial systemd sandboxing.
- Grafana directory `/var/lib/grafana` exists; active INI, plugin contents,
  datasource and dashboard state are inaccessible in this session.
- Only enabled nginx site observed is `grafana`. It listens on IPv4 and IPv6
  port 80, proxies to `127.0.0.1:3000`, and configures WebSocket upgrades for
  `/api/live/`. This does not establish Grafana's own bind address.
- Other host services include Immich, fridge-controller, fritz-monitor and
  Minecraft-related configuration. Docker/firewall/network changes have a
  potentially wider impact than this stack.

## Privileged report and targeted follow-up

The root-only report was read through approved sudo access. Both v2 dashboards
and reviewed source configurations have now been exported; private deployment
inputs were captured into ignored files. Datasource tokens remain encrypted in
Grafana's database and require operator-supplied runtime inputs.

- InfluxDB's latest log records a clean shutdown on November 5 after a WAL file
  already existed at the next write path. Its diagnostic mentions another
  writer, metadata problems or a WAL left by an older build as possibilities;
  the cause has not been established. Do not remove the conflicting WAL.
  Since it exited successfully, native `Restart=on-failure` did not restart it.
- Telegraf repeatedly fails writes with connection refused. Running status does
  not imply healthy ingestion. Historical completeness and buffer loss remain
  unknown.
- Grafana has SQL datasources UIDs `cfwn39p95v11cf` (database `telegraf`) and
  `bg210znarnif4c` (database `fridge`). Both use the standalone `influxdb` plugin
  version 13.1.3. Grafana itself is 13.2.0.
- Dashboards are in the SQLite unified `resource` table, not the empty legacy
  `dashboard` table. V2 resource `adpnqvv` (iSpindel) has two panels querying
  legacy mqtt_consumer; `652d5d20` (iSpindel new) has three fermentation panels
  and a Batch selector. That selector queries two days of data, retains static
  choices, allows custom values and currently selects `2026_test`, differing
  from ingestion's active `null` batch. Export without changing queries.
- Grafana's effective settings confirm its loopback bind and existing LAN
  domain/root URL. Restore its encryption key with its database.
- UFW is active: incoming/routed default deny, outgoing allow; all incoming
  traffic from the LAN subnet and on tailscale0 allowed, Minecraft port allowed,
  Tailscale-to-Ethernet forwarding configured. Tailscale Serve/Funnel have no
  configuration. Preserve this host-wide policy for the migration.
- All five broker accounts can read `#`; writes are restricted by namespace.
  Broad read access merits a later review, not an automatic migration change.
  Broker persistence is not enabled in its main config; do not promise durable
  MQTT queues during maintenance.
- True source owners: InfluxDB data/plugins 999:985 mode 0750; Grafana state
  103:106; broker credential/ACL root:105 mode 0640; Telegraf token env root:984
  mode 0640; fridge env root:root mode 0600. Container UID overrides preserve
  existing data ownership rather than recursively changing it.
- Application state totals roughly 93MB InfluxDB and 900MB Grafana. Root SD
  filesystem has approximately 14GB available; recheck before backups.
- No stack-specific backup timer appeared. This does not rule out cron/manual
  or off-host backups; restore evidence is still required.
- fridge-controller is disabled/inactive; telemetry collection remains
  configured. Do not enable the controller as part of this project.
- Origins match Debian (broker/nginx), InfluxData, Grafana APT, Docker CE APT
  and Tailscale APT. Available upgrades were not installed by this task.

## Original sandbox inspection limitations

Systemd bus and netlink access are denied by the session sandbox; Docker socket
access is denied. Protected Grafana config and Mosquitto ACL cannot be read.
Apparent file owners are mapped to nobody/nogroup by this environment, so those
observations must not be used to set production ownership.

The follow-up above resolves several earlier gaps. Initially missing were
running services and effective overrides; actual listeners;
firewall rules; Tailscale preferences relevant to routing/Serve/Funnel; package
origins; true numeric ownership and modes; complete protected configuration;
Grafana SQL datasource/plugin version, dashboard exports and variable queries;
persistent storage size, backup jobs and restore evidence; existing Docker
workloads and networks. No claims about these are inferred from defaults.

## Findings and disposition

| Finding | Why it matters | Disposition |
| --- | --- | --- |
| Shared broker, Telegraf and InfluxDB fridge workload | Replacing fermentation config alone loses telemetry or access | Preserve during migration |
| Batch is literal `null` | Historical attribution differs from prompt | Preserve; make variable, confirm next batch operationally |
| Credential assignment in main Telegraf config | Raw config cannot enter Git | Parameterize secret handling during IaC adoption |
| InfluxDB node ID and scan limit customized | Defaults change storage identity/query behavior | Preserve during migration |
| Broker listener has no explicit address | Potential network exposure; actual reachability unknown | Inspect firewall and device paths before changing |
| Grafana binding and backups unknown | Cannot assess exposure or recoverability | Resolve before migration |
| Batch selector historically scans fermentation | High file-scan cost | Propose batch index later; no production writes |
| Existing Ansible marker blocks | Earlier automation may own some settings | Identify ownership before overlapping management |
