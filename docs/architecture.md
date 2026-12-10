# Architecture and migration proposal

Keep Mosquitto, nginx and Telegraf native. Telegraf already runs under systemd
and consumes both fermentation and fridge MQTT workloads. Keep shared broker
configuration independent of fermentation. Leave Tailscale authentication and
network settings unchanged until their effective configuration is understood.

Evaluate moving InfluxDB and Grafana to Compose after verifying the existing
Grafana plugin and InfluxDB storage compatibility. Preserve InfluxDB version,
node identity, plugin directory, token state and scan limit. Preserve all
databases, including fridge. Bind published ports 8181 and 3000 to loopback;
Grafana can use the internal Compose InfluxDB hostname while native Telegraf
continues to use loopback. nginx continues to expose the existing LAN/Tailscale
entry point. Port/interface changes still require review against actual usage.

Use explicit verified arm64 image versions (and record digests), dedicated
staged persistent directories, restart policies and health probes supported
by the selected images. Do not assume a shell, curl or wget exists in an image.

Implemented repository structure: inventory and group variables, playbooks/site.yml,
roles for shared host services and application deployment, Compose and Grafana
provisioning, versioned sanitized dashboards, ignored secrets and operations
documentation. Avoid separate roles for incidental tasks.

The candidate Compose deployment pins the exact installed InfluxDB 3.11.2 and
Grafana 13.2.0 releases to ARM64 digests and pins the observed standalone InfluxDB
plugin to 13.1.10 (as found in the November 18 backup). Source numeric data owners are explicitly used inside containers.
This is a staged target, not a deployed replacement. Native and container data
paths are separate, and missing state fails deployment rather than initializing
empty databases. The November 5 WAL incident was recovered separately after
isolated-copy tests. Migration still needs its own current-state backup and
restoration rehearsal.

Dashboard provisioning deliberately makes exported dashboards read-only in the
UI and disables deletion when files disappear. Review this workflow change
before cutover; subsequent edits go through Git. Both existing dashboard UIDs and
datasource UIDs are preserved, including the old mqtt_consumer dashboard.

The batch-index proposal is a small `fermentation_batches` table containing a
batch identifier and start/end metadata. A deliberate new-batch operation would
record the index and update Telegraf's batch variable. Historical backfill,
schema, selector compatibility and failure recovery need review first. No index
or backfill has been created.
