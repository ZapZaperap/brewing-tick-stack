# Production cutover, December 11, 2026

The operator approved the application-only cutover and explicitly extended its
maintenance window. The deployment completed with ok=33, changed=11,
unreachable=0 and failed=0. The operator subsequently confirmed browser acceptance.

InfluxDB 3 Core 3.11.2 and Grafana 13.2.0 now run in Docker Compose under
`/mnt/ssd/brewing-tick-stack`, with state on the external ext4 SSD (UUID
`325b958e-06c4-4d4b-8cc7-7982b90fd67f`). Both containers were healthy with
zero Docker restart counts at acceptance. Direct application ports remain bound
to host loopback; nginx provides browser access.

The Compose unit is enabled and active. Native Grafana and InfluxDB units are
disabled and inactive. Telegraf resumed; Mosquitto, nginx and Docker remain active.
Shared native configuration, packages, firewall and unrelated workloads were
outside this application-only deployment.

## Evidence and limits

- Cold staged data, plugins and Grafana matched native sources by rsync checksum,
  metadata and ownership checks. Grafana SQLite integrity passed. The generated
  native plugin `.venv` alone was excluded from the copy.
- Fixed historical windows preserved 433 fermentation and 30 fridge rows.
  New post-baseline fridge readings arrived after collector restart.
- Local InfluxDB/Grafana health and data checks passed. The operator confirmed
  the requested browser datasource/dashboard and remote access checks looked good.
- Telegraf was stopped from 18:47:07 to 19:13:26 CET: 26 minutes 19 seconds,
  within the explicitly extended window. Readings sent during this interruption
  may have been missed; historical preservation does not establish zero loss.
- No production Pi reboot was performed. VM reboot and missing-storage tests
  passed earlier, but physical SSD/USB reliability and a production reboot remain
  separate checks requiring an appropriate maintenance window.

## Retained checkpoints and follow-up

The earlier native checkpoint `20261211T131936055031Z` passed all eight checksums
on both Pi and Arch. The final cold checkpoint is:

`/mnt/ssd/brewing-tick-stack-backups/20261211T174733673304Z`

Its cold backup verification completed in 33 seconds while native services
remained stopped. Copy this complete directory to Arch and verify `SHA256SUMS`
there; that off-device verification remains pending at this record's creation.

Original SD application state and configurations are retained. The native state
is frozen at cutover and does not include subsequent container writes. Any later
rollback must account for those newer readings; do not overwrite live state or
blindly resume the old databases.

For future backups of the live installation, use the Compose procedure in
[operations](operations.md). `backup-native.py` archives retained native paths;
it does **not** back up the current SSD-backed container state. A fresh live
checkpoint requires a separately approved pause of the current writers.

The [runbook](cutover-runbook.md) remains a historical procedure, not authorization
to repeat deployment or rollback. Private baselines, logs, credentials and
archives remain excluded from Git.
