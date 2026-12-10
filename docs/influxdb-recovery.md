# InfluxDB incident: recovery investigation

Native ingestion was restored on November 15, 2026, following isolated-copy
tests and approval of the precise recovery action. No IaC migration was applied.

## Recovery result

Verified snapshot `20261115T183357059166Z` contained 1,032 WALs, with exactly
one empty entry: sequence 28453, the highest sequence. An unchanged copy
reproduced the failure on write. A second copy with only that empty entry
quarantined passed write/query/restart tests on the identical 3.11.2 binary.
Ten sampled historical aggregate queries matched before/after quarantine and
after restart, including 433 fermentation rows on October 22 and 2,624 Shelly
rows on November 4–5. The test probe survived a clean restart and subsequent
writes succeeded. Tests ran without host networking or production mounts.

Production recovery rechecked every captured file against the verified snapshot,
confirmed the exact native version, stopped state and active firewall, then moved
only `/var/lib/influxdb3/data/primary-node/wal/00000028453.wal` (zero bytes) to
`/var/lib/influxdb3/recovery-quarantine/00000028453.wal`. It started the existing
native service at 19:43 CET without changing credentials, configuration or
packages. Subsequent WAL sequence numbers advanced normally and recent
Telegraf logs showed no write errors.

Authenticated production verification confirmed the same 433 historical
fermentation rows and 11 recent Shelly telemetry rows through 18:52 UTC.
There were no fermentation rows in that ten-minute window, so resumed Hydrom
transmission has not been established. No synthetic records were written to
production, and the outage's historical data gap has not been reconstructed.

The original archive, per-file manifest, test results and production receipt are
private and ignored by Git. This recovery removes the immediate obstruction;
it does not patch InfluxDB's empty-WAL sequence handling. Keep the quarantined
file and backup. Never repeat the procedure without revalidating the condition.

## Evidence

The November 5 startup journal records successful replay through WAL sequence
28452, then skips `primary-node/wal/00000028453.wal` because its size is zero
bytes. The server subsequently tries to write sequence 28453, collides with the
existing pathname, and shuts down successfully. `Restart=on-failure` therefore
does not restart it. Current process and Docker listings show no InfluxDB writer.

This points to an empty-WAL sequence handling problem rather than establishing
a competing-writer diagnosis. The journal describes file state at that time;
current file sizes and sequence ordering still need to be verified.

Related upstream investigation:
[InfluxDB issue 26970](https://github.com/influxdata/influxdb/issues/26970).
The matching sequence-reuse explanation is also documented in
[proposed fix 27305](https://github.com/influxdata/influxdb/pull/27305), which was
closed without merging. Do not assume a later release fixes this incident.
Do not generalize an empty-tail workaround to arbitrary corrupt WAL files.

## Safe snapshot

From the source Pi terminal:

```sh
cd /home/josias/codex_proj/brewing-tick-stack
sudo python3 scripts/snapshot-influxdb.py
```

The script requires the service to be inactive, checks for InfluxDB processes
and containers with writable mounts of native state, and refuses otherwise.
It archives all native InfluxDB state and configuration, compares source hashes
before/after, verifies each archived file against the source hash, and collects
private diagnostics. It changes no production files or services.

Artifacts go into an ignored, mode-0700 `recovery-private/<timestamp>/` directory;
files are mode 0600 and owned by the invoking sudo user, permitting analysis
without ongoing root access. The directory contains tokens/catalog state and
must never be committed or shared wholesale. A local snapshot protects against
a recovery mistake, not SD-card failure; copy it to an encrypted off-host
destination before production recovery.

## Next gates

1. Verify the snapshot and current WAL sequence/sizes. Preserve every original
   file, including zero-byte entries.
2. Extract into an isolated private copy. Start the exact installed 3.11.2
   version with no network access or production mounts. Establish baseline
   queries, then test only a justified recovery on a separate copy.
3. If the sole offending entry is an empty trailing WAL and upstream analysis
   applies, test quarantining that entry in the copy. Never delete arbitrary
   WALs. Verify historical queries and a durable write across a clean restart.
4. Present the exact production action, expected impact, backup and rollback
   before touching the source WAL or restarting the native service.
5. After approved recovery, verify Telegraf write success and both databases.
   Historical ingestion gaps cannot be assumed recoverable from finite buffers.

The snapshot archive was verified against the stable source and its checksum
was verified again before tests and production recovery. It remains a local
safety copy, not proof of off-host disaster recovery.
