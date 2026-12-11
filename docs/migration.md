# Migration gates

For the first native-to-container handover, use the reviewed
[application-only cutover runbook](cutover-runbook.md). Its entry point shares
all deployment guards and runs only tick_stack, leaving native broker,
collector configuration, proxy, packages and unrelated workloads unchanged.
The full site.yml remains the fresh-host/full-adoption playbook.

No production replacement is authorized by this repository. The task requires
explicit approval before overwriting existing configuration or persistent state.

The native InfluxDB WAL incident was recovered separately; see
docs/influxdb-recovery.md. Use a new consistent backup of the now-running state
for migration rather than treating the pre-recovery snapshot as current.
Do not repeat WAL quarantine during normal deployment.

The [November 18 restore/ingestion rehearsal](restore-rehearsal.md) passed on
copied state. It also demonstrated that datasource file provisioning without
secureJsonData clears saved tokens in this Grafana release. Before cutover,
choose and test the production credential procedure: provide valid query tokens
to the existing provisioning YAML, or explicitly review a state-preserving
adoption procedure. The rehearsal's offline URL edit is limited to its copy.

The source plugin directory contains only a generated native Python `.venv`.
Its absolute interpreter symlinks are not portable into the Docker image.
Preserve the original in the backup and recreate the runtime environment only
in staged container state after reviewing dependencies. Isolated WAL recovery
tests omitted that native virtual environment and used the image runtime; no
custom plugin source files were found there. This does not replace a plugin or
trigger compatibility check against restored catalog state.

1. Complete protected inspection and review architecture. Export the working
   Grafana dashboards through an authorized read-only API or local database
   inspection; sanitize credentials and URLs before adding exports to Git.
2. Identify every client of MQTT, InfluxDB and Grafana, including fridge jobs,
   retention policies, plugins, tokens and service accounts. Capture numeric
   ownership, mounts, free space, startup configuration and package sources.
3. Prepare Ansible adoption and fresh-install modes. Adoption must not replace
   shared files blindly. Validate rendered configs before handlers execute.
   Keep all deployment disabled until the review is complete.
4. Establish a recoverable baseline: encrypted off-host copies of MQTT password
   hashes/ACLs, all effective configs, service overrides, Grafana config/plugins
   and a consistent Grafana database backup, and a supported consistent backup
   of the entire InfluxDB state including token/catalog/WAL/plugin state.
   A live recursive file copy is not a proven database backup.
5. Rehearse restoration into isolated directories/services. Prevent replay or
   duplicate MQTT ingestion. Verify historic fermentation and fridge queries,
   datasource auth, dashboards, batch selector and Grafana Live.
6. Present concrete cutover commands, downtime, backup results and rollback
   commands for approval. Never start native and container InfluxDB against the
   same directory. Use staged copies; retain original data unmodified.
7. After approval, perform a short controlled cutover and verify ingestion,
   queries and LAN/Tailscale access. Account for Telegraf's finite in-memory
   buffering and MQTT QoS during downtime; do not promise zero data loss.
8. On failure, stop replacement writers before restarting the exact native
   versions against retained original state. Reconcile post-cutover writes;
   rollback is not automatic data synchronization. Never downgrade a modified
   database in place. Keep original packages/configuration until acceptance.

Upgrades require new backups and isolated restore tests before image/version
changes. Do not combine service migration with a major application upgrade.
