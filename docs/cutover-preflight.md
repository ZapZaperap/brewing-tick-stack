# Production cutover preparation

Historical preparation record. The separately approved production cutover has
completed; see [the execution record](cutover-record.md). This document is not
authorization for another deployment.
Use [the application-only runbook](cutover-runbook.md) for the proposed window.
It leaves native broker/collector/proxy configuration and packages unchanged.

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
   does not exclude periodic or future clients. The operator subsequently
   confirmed InfluxDB is directly accessed only by apps on the Pi, clearing the
   remote-client question. Both database processing-engine trigger counts are
   zero. The fresh backup contains no custom plugin files outside the generated
   native virtual environment, which remains in backups/original state.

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

5. Fresh checkpoint 20261211T131936055031Z completed with cold archive verified,
   all three native services resumed active, and pause/resume 54.4 seconds.
   All eight checksums passed locally and after the Arch transfer. The subsequent
   isolated restore verified 433 historical fermentation rows, 2880 fridge sample
   rows, both saved datasource credentials, all three current dashboard definitions
   and restart persistence. The staging probe survived restart. Production was
   not modified; test containers/networks were removed.

6. Fresh-backup drift review found and preserved the additional read-only
   fridge-monitor account, the working tilt query filter 0 < value < 25, and
   additional dashboard adtls6d (red_ale). Private broker hashes now match the
   fresh backup; existing hashes were not regenerated. Encryption key, encrypted
   datasource credentials, collector environments/fridge fragment and nginx
   configuration match. Native Grafana root URL/domain and the active 30s recording-rule timeout
   are preserved in prepared runtime inputs.
   The extra ispindel-funnel nginx site is left untouched.

7. Exact application images were already cached; no existing target-project
   containers were found. Native/shared services were all active and enabled.
   Final window approval remains required. Do not use the full fresh-host role
   set for the first switch; the application-only entry point reuses identical
   shared guards and the rehearsed tick_stack role, and requires Telegraf stopped.

## Final proposed procedure

[cutover-runbook.md](cutover-runbook.md) contains exact command phases, a fresh
fixed-window data baseline, an additional final cold checkpoint while writers
remain stopped, verified SSD staging, application-only deployment and acceptance.
Native data stays at its original SD paths. Reserve a 15-minute window; take
rollback if readiness/acceptance fails without an immediate fix. No reboot,
package upgrades or changes to shared native configs are included.

The runbook also provides concrete rollback: stop collector and replacement
containers, disable the Compose boot unit, verify no replacement writers remain,
restore native app enablement and start the untouched native databases before
the collector. Docker can be stopped by project label even if the SSD's unit
working directory is missing. Post-cutover writes are not synchronized back
automatically; preserve both copies for any reconciliation.

This review is not approval to execute those operational phases.
