# Production cutover preparation

Status: preparation only. No production service/configuration/state changes or
cold backup are authorized by this record. Do not run deployment commands until
the remaining gates and maintenance window have been reviewed.

## Read-only findings, December 10, 2026

- Telegraf, Grafana, InfluxDB, Mosquitto, nginx and Docker were active.
- Grafana 13.2.0 reported database=ok. Authenticated InfluxDB health returned
  HTTP 200. A read-only fridge_shelly query found 30 rows in the last 30 minutes.
- Installed versions match the project pins, including nginx/nginx-common
  1.26.3-3+deb13u7 and the original container account mappings: Grafana 103:106,
  InfluxDB 999:985. No account ownership migration is proposed on this Pi.
- Root filesystem had 4.8 GiB available. Readable prior artifacts account for
  about 0.96 GiB of backups, 0.25 GiB of recovery files and 1.96 GiB of restore
  workspaces. Some older root-owned backup directories could not be measured.
  Nothing was deleted. Database size and staging capacity remain unverified.
- Native InfluxDB listens on 0.0.0.0:8181. The target Compose publishes only on
  127.0.0.1:8181. Remote clients must be inventoried before adopting this change.
  Listening does not establish firewall reachability.
- Native Grafana listens on loopback; nginx and MQTT listen on IPv4/IPv6.
- The local, unrefreshed apt cache lists nginx deb13u9 as candidate versus
  installed deb13u7. This is not a current security assessment. No package lists,
  packages or holds were changed. unattended-upgrades was not found as a unit.
- The existing Grafana datasource tokens were subsequently recovered in memory
  from the checksum-verified November 18 backup using the captured key and
  matching encrypted data keys. Both passed current authenticated health and
  bounded recent-data SQL queries. They were saved to ignored secrets/runtime.env
  with mode 0600. No tokens were created, rotated or printed. Complete scopes
  were not established; query success alone does not establish least privilege.
  The health input now explicitly reuses the existing Grafana fermentation
  credential after another HTTP 200 check. All seven private inputs pass format
  and permission validation. No token was created/rotated or given new rights;
  credential reuse does not establish least privilege. Telegraf's write token
  was not substituted for either Grafana datasource.
- sudo requires an interactive password. Protected database sizes and current
  UFW policy could not be inspected from this session.

The agreed storage direction is a separate SSD deployment; see
[SSD preparation and space accounting](ssd-storage.md). Root-space capacity alone
is no longer the proposed database placement criterion.

## Storage cleanup completed

After a verified copy to the SSD, the operator explicitly approved SD artifact
cleanup. The helper rechecked checksums and metadata for all three trees before
removal. Transfer 20261210T153910Z-bb920bac records cleanup_complete=true.
Independent checks confirmed 9.66 GiB available on the SD card and about 178 GiB
available on the SSD; the original artifact directories are empty, private and
retained. Live native database state and Docker images were not changed.
Earlier space figures above describe the pre-cleanup state. Backups and recovery
artifacts now reside under the SSD transfer directory; the off-host Arch backup
is unchanged. SSD deployment startup guards and explicit external backup/restore support
have now been implemented and fixture-tested in source. The targeted Arch SSD
rehearsal passed deployment, idempotence (ok=60 changed=0 failed=0), reboot,
wrong/missing-mount refusal, Docker bind refusal, recovery and ingestion. No
source patch was required. Physical USB/SSD reliability remains unverified.

## Preparation status and remaining gates

1. Capacity/firewall evidence was supplied by the operator: application state
   was 115855360 bytes InfluxDB and 948674560 bytes Grafana, about 0.99 GiB total.
   UFW was active with default-deny ingress, trusted LAN and Tailscale allowances,
   plus unrelated Minecraft/forwarding rules. Those rules have not been changed.
   After approved artifact cleanup, the SD had 9.66 GiB available and the SSD
   about 178 GiB. Recheck space and firewall before the approved window.

2. The current established InfluxDB connection observed by ss was loopback-only.
   Readable local project/service references pointed to native configuration;
   protected files could not all be inspected. A point-in-time socket snapshot
   does not exclude periodic, remote or future clients. Operator confirmation of
   any direct port-8181 client outside the Pi remains required before cutover.
   The browser's Grafana access is not a direct InfluxDB client. Inspect current
   plugins/triggers and dependencies privately from the fresh backup as well.

3. All seven controller credential inputs are now present with private modes and
   pass validation. Existing Grafana query tokens passed recent-data queries;
   the health input explicitly reuses the existing fermentation datasource
   token, which passed health HTTP 200. No permissions were changed or tokens
   issued/rotated. Full scope review or a separately scoped health credential
   can be performed separately; no least-privilege claim is made. Preserve the
   exact Grafana encryption key and token catalog with state. Compare captured
   broker/collector credentials to the fresh backup before using them at cutover.

4. Migration package policy: keep upgrades separate. No nginx package holds,
   upgrades or downgrades are introduced by this preparation. Installed nginx
   and nginx-common still match tested deb13u7. Recheck immediately before the
   window and stop to review any drift rather than downgrade or silently switch
   pins. apt-daily and apt-daily-upgrade timers are enabled/active, while the
   unattended-upgrades service was not found. This is not a guarantee against
   other update mechanisms or a current security assessment; review security
   updates as a separate task, not an indefinite version freeze.

5. Next maintenance action requires explicit approval for a NEW cold native SSD
   backup, leaving Mosquitto running. The reviewed command is:

   ```sh
   sudo python3 scripts/backup-native.py --create --max-pause-seconds 600 \
     --backup-root /mnt/ssd/brewing-tick-stack-backups \
     --storage-mount /mnt/ssd \
     --storage-uuid 325b958e-06c4-4d4b-8cc7-7982b90fd67f
   ```

   Run from the project directory only after approval. Telegraf, native Grafana
   and native InfluxDB are paused, up to 600 seconds for cold-copy/verification
   plus service startup. November 18 took about 160 seconds total, which is an
   observation, not a promise for the next run. Telemetry can be missed; this
   does not migrate state. Pull the newly reported backup ID to Arch and check
   every SHA256SUMS entry. Backups remain private/encrypted at rest. The previous
   backup and VM fixtures do not substitute for this fresh native backup.

## Proposed cutover sequence for later approval

- Record actual service states, package versions, current Git revision and the
  complete set of native configuration files that the roles will replace/create.
  Match those files and service drop-ins to the verified backup; explicitly list
  newly introduced paths that rollback would need to remove. Render/compare
  shared broker, collector and proxy changes before adoption.
- Validate private inputs, restored-state compatibility, client compatibility,
  firewall protection, disk budget and rollback resources. Keep all Git defaults
  false; approval flags belong in a private cutover-specific extra-vars file.
- Stop Telegraf, native Grafana and native InfluxDB during the approved window;
  leave the broker running. Verify no remaining application writer. Capture the
  final consistent backup and copy current native state to separate staged paths
  under /mnt/ssd/brewing-tick-stack/state. A preparation backup taken earlier does
  not cover writes since it was created.
- Preserve originals, numeric owners and restrictive modes. Validate the staged
  data, matching Grafana key, tokens and container plugin runtime before creating
  state-restored. Never share writable directories between native and container
  applications. Recheck free space after staging.
- Run the reviewed site.yml with explicit deployment/state/migration approvals.
  Validate Compose health, historical records, naturally arriving telemetry,
  both datasource queries/dashboards and actual LAN/Tailscale clients. Do not
  publish synthetic control messages to production fridge/Shelly topics.
- Define the acceptance timeout and failure criteria before starting. Confirm
  restart/boot behavior in a separately approved reboot window if needed; a
  VM rehearsal does not authorize rebooting this shared Pi.

## Rollback sequence to finalize before approval

Stop the collector first, then the replacement application stack. Confirm both
replacement containers are stopped before starting native applications. Never
run native processes against container-modified state or restore an archive over
running applications.

Use the retained original native database directories and exact native versions.
Restore only reviewed native configuration/drop-in changes from the final
verified backup, remove only explicitly recorded newly introduced configuration
paths, reload systemd if necessary, and disable the replacement boot unit so it
cannot compete after reboot. Restore each service to its recorded prior state,
starting native InfluxDB/Grafana before the collector when previously active.
Verify authenticated health, queries and ingestion.

Post-cutover records exist in the container copy and are not automatically copied
back to the retained native database. Preserve both copies and reconcile those
writes separately. The exact restoration/removal commands cannot be finalized
until the configuration diff and final backup manifest have been reviewed.
