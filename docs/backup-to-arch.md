# Back up the native stack to Arch

The Arch machine pulls a verified private directory over the existing SSH
connection. It does not need an SSH server. The backup includes both native
application data directories, broker credentials/ACLs, collector/proxy configs,
Grafana defaults needed for its encryption-key configuration, effective service
units, private running Grafana environment/file inputs, package versions and a separate archive of the public project source.
No credentials or database archives enter Git.

## On the Pi

Run only when the chosen telemetry/UI maintenance window is acceptable.
The original two-minute limit was insufficient on this Pi: on November 18 it
interrupted the copy at about 911 MiB. All services were restored, but the
partial archive was not verified. Retain that directory as unverified; do not
transfer it as a usable backup.

For a retry, the following explicitly permits up to ten minutes for the cold
copy and verification, plus service startup time. Choose an acceptable window
before running it; this is longer than the original brief pause:

```sh
cd /home/josias/codex_proj/brewing-tick-stack
sudo python3 scripts/backup-native.py --create --max-pause-seconds 600
```

The script pauses Telegraf, Grafana and InfluxDB, leaving Mosquitto, nginx,
Tailscale and unrelated workloads running. The cold-copy/verification phase is
bounded by `--max-pause-seconds` (default 120, explicitly 600 above), with
additional startup time. The independent systemd watchdog is scheduled for
that chosen limit plus 30 seconds and attempts to resume previously active
services if the script is interrupted. The normal error path also resumes them.
Services that were already inactive are not started. Verify the printed states;
if startup fails, the backup is not announced as successful.

GNU tar verifies the archive against the stopped source. Services resume before
checksums are generated. Any cold-copy timeout or concurrent writer invalidates
the backup. No token, configuration, package or database content is changed by
the script apart from normal application shutdown/startup activity.

Telegraf's MQTT subscriptions are not durable queues; messages during its pause
may be missed. This backup does not promise zero ingestion loss. It also does
not fix or migrate any database. Retain the original recovery snapshot.

Successful output prints exact Arch transfer/checksum commands and names a
unique directory under `backups-private/`. It contains
`native-stack.tar`, `project-source.tar`, metadata, `VERIFIED` and `SHA256SUMS`.
Files are mode 0600 and the directory mode 0700, owned by your invoking account
for SSH transfer. This is still on the Pi until copied to Arch. Allow roughly
1–2 GB per backup initially and check actual size and Arch free space first.
`grafana-environment.json` is also private: it preserves running GF_* overrides
and base64-encoded contents of referenced __FILE inputs. Base64 is not encryption;
these values must be restored with the Grafana database when applicable.

## Explicit SSD destination (prepared; maintenance approval still required)

The default backup parent remains checkout-local. For the agreed SSD layout,
use the following only in an explicitly approved cold-backup window:

```sh
sudo python3 scripts/backup-native.py --create --max-pause-seconds 600 \
  --backup-root /mnt/ssd/brewing-tick-stack-backups \
  --storage-mount /mnt/ssd \
  --storage-uuid 325b958e-06c4-4d4b-8cc7-7982b90fd67f
```

The external parent must be beneath that exact mounted filesystem, outside the
public checkout, and have no symlink ancestors. UUID validation precedes parent
creation and service operations, and is repeated before pausing and before tar.
A lost mount detected after the pause follows the existing service-resume path.
Capacity checks use the external filesystem. Metadata records the actual parent,
mount and UUID; archives remain private and off-host transfer is still required.
No symlinks replace the existing private backup paths. The script prints the
correct Arch pull command for the resulting external directory.

External restore rehearsal also requires explicit storage identity:

```sh
python3 scripts/rehearse-restore.py /mnt/ssd/brewing-tick-stack-backups/BACKUP_ID \
  --storage-mount /mnt/ssd \
  --storage-uuid 325b958e-06c4-4d4b-8cc7-7982b90fd67f
```

Replace BACKUP_ID with a verified directory. The helper still checks VERIFIED,
SHA256SUMS and regular checksum members before extraction. It creates private
writable rehearsal copies under the checkout, not inside the backup. It starts
isolated test containers; it is not a health-only production command. Check space
on both the SSD and SD card, and keep production services untouched.

## On Arch, in a separate local terminal

Replace `BACKUP_ID` below with the timestamp printed by the Pi script. Run these
commands on Arch, not inside your SSH shell on the Pi:

```sh
umask 077
mkdir -p "$HOME/backups/brewing-tick-stack"
brewing_backup_id=BACKUP_ID
rsync -a --info=progress2 \
  "josias@192.168.178.29:/home/josias/codex_proj/brewing-tick-stack/backups-private/$brewing_backup_id/" \
  "$HOME/backups/brewing-tick-stack/$brewing_backup_id/"
cd "$HOME/backups/brewing-tick-stack/$brewing_backup_id"
sha256sum -c SHA256SUMS
```

Use the same SSH host/alias you normally use if different. rsync must be present
on both machines. Existing SSH host-key verification and authentication apply;
do not disable host-key checks. Every checksum must report OK. A failed or
partial transfer is not an off-host backup; rerun rsync and check again.

These archives contain credentials and are not encrypted at rest by this
procedure. Store them on Arch's encrypted filesystem or encrypt the backup
there with your existing key before copying it elsewhere. SSH encrypts the
transfer. Keep private permissions, sufficient free space and the immutable
backup timestamp. Do not delete the Pi copy as part of this step.

Tell Codex the backup ID and whether every checksum passed. Next, perform an
isolated application restore test. Checksums establish transfer integrity, not
application recoverability. A later production migration needs another fresh
consistent backup for the final cutover.

## Script validation

`scripts/test-backup-native.py` uses fake services and real temporary fixture
files. It tests tar's content verification, restoration after write failure and
timeout, rejection of a writer resuming mid-backup, preservation of previously
inactive services and leaving Mosquitto untouched. Additional tests check that
an extended window also extends the watchdog, invalid limits fail before service
operations, and timeout diagnostics leave the backup explicitly unverified. It does not stop live services
or prove restoration of the real application state.
