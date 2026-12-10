# SSD storage preparation

Preparation only: no production mounts, files, service configuration or data have
been changed. Existing SSD workloads (Immich and Minecraft) must be preserved.

## Observed layout

The SD card is /dev/mmcblk0, 29.7 GiB total, with an approximately 29 GiB root
filesystem and 512 MiB boot partition. No unpartitioned expansion space was shown.
Root had 4.8 GiB available and about 23 GiB used on December 10, 2026.
The SSD is /dev/sda1, ext4, mounted at /mnt/ssd, about 201 GiB filesystem size,
8.1 GiB used and 183 GiB available. fstab selects it by UUID with defaults,nofail.
Do not format or repartition either disk.

Readable allocated SD usage (lower bounds where protected entries were skipped):

| Area | Approximate allocated size |
| --- | ---: |
| Project backup/recovery/restore artifacts | 3.17 GiB |
| Codex installation and state | 1.91 GiB |
| VS Code remote server | 0.43 GiB |
| /usr installed software | 3.86 GiB |
| System journals | 187 MiB |

Codex packages account for about 1.84 GiB of its footprint, split between the
standalone CLI and app-server daemon. Its session history was only about 11 MiB.
InfluxDB and Grafana state together measured about 0.99 GiB in the operator's
root-level check. These figures overlap parent directory totals; do not sum them
with /home or /var totals. Docker/containerd and root-owned older backups still
need complete accounting. Nothing is established as disposable by size alone.

Run the read-only diagnostic from a Pi terminal:

```sh
sudo python3 /home/josias/codex_proj/brewing-tick-stack/scripts/inspect-storage.py
```

It measures protected paths, reserved free space, unlinked open files, journals
and Docker object allocation. It does not prune, delete, restart or write reports.
Do not use docker system prune: shared workloads and rollback images exist.

## Proposed target layout

- /mnt/ssd/brewing-tick-stack: deployment definitions, private runtime inputs and
  persistent InfluxDB/Grafana state, in a new dedicated directory.
- A separate private SSD backup directory: newly captured archives before their
  verified transfer to encrypted Arch storage. Same-Pi SSD storage is not an
  off-host backup. The backup script now supports an explicitly mounted,
  UUID-checked external parent; see backup-to-arch.md. Its default remains the
  checkout-local directory. Do not bypass these checks with symlinks.
- Original native state remains on the SD card for rollback until acceptance.
  Moving the new state will not immediately free that original space.
- Existing rehearsal artifacts may later be moved after verification, preserving
  modes and a manifest. Obtain explicit cleanup approval before deleting copies.
- Docker/containerd storage stays unchanged for now because it is shared with
  other workloads. Database placement alone will not move image-layer storage.

## Startup safety implemented and VM integration-tested

Set stack_root via explicit private extra-vars for the SSD path; leave generic
project defaults suitable for the rehearsed fresh-host scenario. Require the
expected /mnt/ssd filesystem UUID before any role creates or restores paths.
The playbook now validates the exact mount/UUID before role changes. The
stack unit uses RequiresMountsFor, explicit mount-unit ordering and a UUID
preflight. A required read-only storage-identity file bind is added to both
containers with create_host_path:false. The role writes that file only after
storage preflight. There is no global Docker configuration or unrelated boot
unit change. Example SSD variables are in production-ssd-vars.example.yml;
pass them as extra-vars because site.yml vars_files overrides inventory values.

The stack's unless-stopped containers can also restart directly through Docker,
independently of the stack systemd unit. Mount ordering on that unit alone is
therefore insufficient. The required file bind and existing state binds use
create_host_path:false so absent sources must not be auto-created. Ensure no
shadow identity file or state directories exist on the SD filesystem beneath
the SSD mount. The marker is a bind-source guard; it is not an in-container
filesystem UUID verifier. Host preflight performs the actual UUID check.
Test missing-mount behavior and subsequent normal startup on the disposable VM,
using a disposable filesystem rather than the real SSD. Verify that neither
Docker's automatic restart nor a manual Compose invocation initializes SD-backed
state when the SSD is absent. Do not claim this guard is implemented or tested
by the original VM rehearsal.

Review SSD reliability/USB power and current shared workload usage before a
maintenance window. Cold-copy both application states with restrictive ownership,
verify them and retain the untouched native originals. Rehearse any revised
storage/backup helpers before requesting production cutover approval.

References:

- https://www.freedesktop.org/software/systemd/man/latest/systemd.unit.html
- https://docs.docker.com/compose/compose-file/05-services/#long-syntax-5
- https://docs.docker.com/engine/containers/start-containers-automatically/

## Copy existing artifacts without cleanup

The read-only diagnosis accounted for 22.78 GiB used on the SD filesystem:
containerd 7.46 GiB, project artifacts 4.94 GiB (backups 2.72, restores 1.96,
recovery 0.26), /usr 3.86 GiB and Codex packages 1.84 GiB. Journals were 187 MiB;
deleted open files accounted for 0.00 GiB. The ordinary-user free space was
4.72 GiB, with 1.20 GiB additionally reserved/unavailable. Docker reported
4.853 GB reclaimable, but no images have been selected for deletion.

Do not run backup or rehearsal writers while transferring old artifacts. The
following copies only the three private artifact trees to a unique new directory
on the expected SSD. It preserves ownership, permissions, ACLs, xattrs, symlinks
and hardlinks within each tree. It verifies with rsync checksums and a metadata
dry run; unexpected destination files fail verification. Incomplete historical
backups retain their original status. It never removes the source copies and
never stops services or changes Docker configuration.

```sh
sudo python3 /home/josias/codex_proj/brewing-tick-stack/scripts/copy-private-artifacts.py --copy
```

Expected destination: /mnt/ssd/brewing-tick-stack-artifacts/<unique-transfer-id>.
The script checks the SSD mount UUID, free space and running container mounts
before copying. Its private transfer-report.json records completion. Parent
folders are mode 0700 and the report is 0600. A failed/interrupted copy is kept
for inspection; it is not announced as verified. It does not resume or overwrite
an older transfer directory. The old SD copies remain available at their exact
original paths, so the existing guarded rehearsal helpers continue to work.

Review the verified transfer report before authorizing SD-copy removal. The
copy alone does not increase SD free space. A later cleanup must select exact
source paths and reconfirm the SSD copy; no broad prune or wildcard deletion is
part of this preparation. The SSD itself is not a replacement for the verified
Arch backup.

## Approved SD artifact cleanup

The operator verified transfer 20261210T153910Z-bb920bac and approved removal of
only the three original artifact trees. The cleanup mode first compares ALL
three copies again, including checksums and rsync metadata. It refuses report
mismatches, symlink source/destination roots, nested source mounts and running
containers with writable mounts covering the sources. A mismatch prevents all
source deletion. Do not run backup or rehearsal writers concurrently.

```sh
sudo python3 /home/josias/codex_proj/brewing-tick-stack/scripts/copy-private-artifacts.py --remove-source 20261210T153910Z-bb920bac
```

This removes only the contents of backups-private, recovery-private and
restore-private under the checkout. Their empty private top-level directories
and ownership are retained. The SSD contents and Arch backup are untouched.
The private transfer report records cleanup progress and completion. A partial
cleanup must be inspected rather than rerun blindly. Six local fixture tests
cover transfer integrity, metadata/symlinks/hardlinks, corruption detection,
unexpected destination files, all-or-nothing verification before removal and
preservation of SSD data/unrelated files. These fixtures do not delete real
artifacts. Actual cleanup completed on December 10, 2026. The operator ran the helper;
all three fresh comparisons passed, and the private report records
cleanup_complete=true with all three source trees removed. Independent df
verification showed SD free space 9.66 GiB (about 65% used), and SSD free space
about 178 GiB. Empty source directories remain owned by josias with mode 0700.
No service state, live database or container images were changed. The original
verified snapshot and rehearsal data now reside beneath the SSD transfer
directory, rather than at their historical checkout-relative locations.
Future use of helpers that require checkout-local archives needs an explicit
path/restore procedure; do not bypass their safeguards with symlinks.

## Validation and remaining acceptance

Source checks cover correct/missing/wrong mount identity, fallback directories,
symlink/outside paths, no directory creation by preflight, local/SSD unit rendering,
backup destination boundaries, lost mounts before and during a fake service pause,
and external restore checksum validation. Compose config verifies required file
bind settings. A read-only check accepted the real Pi SSD UUID; it created no paths.

The targeted disposable Debian 13.8 ARM64 rehearsal passed using a loop-backed
ext4 filesystem, without a source patch. The full second deployment reported
ok=60 changed=0 unreachable=0 failed=0 with no service/container restarts.
Normal reboot mounted storage before application startup; containers became
healthy and historical/new ingestion and Grafana checks passed. Wrong UUID and
missing backing-image tests blocked startup without fallback state. Docker
rejected the missing identity bind on manual start and the isolated probe's
post-reboot daemon restart. Restoring storage recovered preserved readings and
fresh ingestion. The VM shut down cleanly, QEMU exit 0.

These are operator-reported results for the current public working tree; see
validation.md. They do not test physical SSD reliability, USB power or production
reachability. Never unmount or remove identity files from a live database on the
Pi. Unexpected live USB removal is not a tested clean-shutdown mechanism.
No database relocation, live backup, production unit installation or reboot has
been performed by this source preparation.
