# Disposable ARM64 VM on the Arch workstation

The workstation reports x86_64, 31 GiB RAM with 11 GiB available, and 566 GiB
free disk space. The proposed guest uses 4 GiB RAM, two software-emulated
Cortex-A72 CPUs and a sparse 24 GiB qcow2 disk. This matches Debian 13 ARM64
userspace; it does not model Raspberry Pi hardware or its exact kernel.

Only Arch-local files and a userspace QEMU process are needed. There is no
libvirt daemon, host bridge, host firewall change, shared host directory, or
connection to the production Pi from the guest. Guest outbound internet is
available for Debian package installation. SSH and the future nginx endpoint
are forwarded only on 127.0.0.1, using ports 2222 and 8080.

## Install tools on Arch

Review the normal Arch update transaction before confirming:

```sh
sudo pacman -Syu --needed qemu-system-aarch64 qemu-img edk2-aarch64 libisoburn curl python openssh
```

`-Syu` refreshes repositories and performs a full system upgrade as well as the
requested installation. `--needed` skips reinstalling already-current packages.
Use the usual Arch upgrade procedures and account for any reboot required by
that update. libisoburn provides the xorriso executable used to build the
cloud-init seed ISO. These commands must run on Arch, not in the Pi SSH shell.

## Obtain the helper and prepare files

The script is public project source and needs no production secrets or backup.
From a local Arch terminal:

```sh
mkdir -p "$HOME/brewing-tick-stack-tools"
scp josias@192.168.178.29:/home/josias/codex_proj/brewing-tick-stack/scripts/prepare-arch-vm.py \
  "$HOME/brewing-tick-stack-tools/prepare-arch-vm.py"
python "$HOME/brewing-tick-stack-tools/prepare-arch-vm.py" --plan
python "$HOME/brewing-tick-stack-tools/prepare-arch-vm.py" --prepare
```

The default folder is ~/.local/share/brewing-tick-stack-vm. Preparation refuses
an existing folder, occupied forwarded ports or insufficient disk space. To use
a different new folder or free ports, pass --directory, --ssh-port or --http-port
consistently when preparing it. It does not automatically install software or
start QEMU. A failed preparation keeps its files for inspection; do not blindly
rerun it over an existing folder or delete your separate backup directory.

It downloads Debian's official generic ARM64 qcow2 and SHA512SUMS over HTTPS,
checks the image bytes, records the digest and QEMU version, and makes a writable
overlay while keeping the base read-only. This verifies transfer integrity
against the HTTPS manifest; independent OpenPGP signature verification is not
implemented. The latest image is frozen locally by the recorded digest and
backing file. A change to the upstream latest alias between downloads fails the
checksum rather than booting inconsistent bytes.

It creates a VM-only Ed25519 key, private file permissions and a CIDATA seed
containing the public key. The guest ansible account has public-key-only login,
locked password and passwordless sudo for this disposable machine. The private
key stays on Arch, outside the repository. A unique marker in
/etc/brewing-iac-rehearsal distinguishes this guest from the production Pi.

## Boot, connect and verify basic readiness

Keep this running in its own Arch terminal:

```sh
"$HOME/.local/share/brewing-tick-stack-vm/start.sh"
```

This launches qemu-system-aarch64 in the foreground with ARM software emulation,
UEFI, the writable disk/firmware-variable copies and a serial console. CPU
emulation and first-boot package installation can be slow; watch console output.
It does not boot or write a physical disk.

In a second local terminal, once SSH is ready:

```sh
"$HOME/.local/share/brewing-tick-stack-vm/ssh.sh" cloud-init status --wait
"$HOME/.local/share/brewing-tick-stack-vm/ssh.sh" 'uname -m; cat /etc/debian_version'
```

Compare the initial SSH host-key fingerprint with the local VM console before
accepting it. The helper uses a separate known_hosts file and keeps normal host
key verification. Retry after more boot progress if SSH is not ready yet.
Expected results are aarch64 and Debian 13.x. Keep the QEMU terminal open.

Shut down cleanly when needed:

```sh
"$HOME/.local/share/brewing-tick-stack-vm/ssh.sh" sudo poweroff
```

Start it again using start.sh. The same writable disk and UEFI variables persist;
prepare is only for creating a new VM. Do not use an abrupt emulator exit as a
normal shutdown while testing database services.

## Before any deployment test

Preparation also writes inventory.json and rehearsal-vars.json in the private VM
folder. All production deployment gates in the repository remain false. The
VM vars do not enable deployment. They set the guest NAT subnet 10.0.2.0/24 so
a future guest UFW setup permits the forwarded SSH connection; the production
LAN subnet must not be applied blindly to this NAT guest.

After transferring the current public project to Arch and installing its isolated
Ansible environment, this playbook verifies only the target identity and facts:

```sh
ansible-playbook -i "$HOME/.local/share/brewing-tick-stack-vm/inventory.json" \
  playbooks/verify-rehearsal-host.yml \
  -e @"$HOME/.local/share/brewing-tick-stack-vm/rehearsal-vars.json"
```

It refuses the production inventory before connecting, then matches the unique
cloud-init marker and Debian 13 ARM64 facts. It does not install packages or run
site.yml. Full host rehearsal requires a separate VM-state/secret preparation
step, review of fresh-host numeric user ownership, then two deployments and a
reboot. Do not copy production MQTT server addresses into guest collector inputs.
Prefer disposable test credentials/state for that host test; production backup
restoration has already been validated separately on isolated copies.

## Current validation

Five fixture tests cover command flags/loopback forwarding, SSH-only cloud-init
configuration, target marker, image-manifest selection and checksum rejection.
The helper plan was inspected on the Pi without downloads or VM creation.
Actual QEMU boot and guest execution passed on the Arch workstation: Debian
13.8 aarch64, cloud-init done, matching guest marker and console-verified SSH
host key. The subsequent deployment/idempotence/reboot/ingestion rehearsal also
passed; see [validation](validation.md). The existing VM is powered off and
preserved on Arch.

References:

- https://www.qemu.org/docs/master/system/arm/virt.html
- https://www.qemu.org/docs/master/system/invocation.html
- https://archlinux.org/packages/extra/x86_64/qemu-system-aarch64/
- https://archlinux.org/packages/extra/x86_64/qemu-img/
- https://archlinux.org/packages/extra/any/edk2-aarch64/files/
- https://archlinux.org/packages/extra/x86_64/libisoburn/files/
- https://docs.cloud-init.io/en/latest/reference/datasources/nocloud.html
- https://cloud.debian.org/images/cloud/trixie/latest/SHA512SUMS
- https://wiki.archlinux.org/title/System_maintenance#Partial_upgrades_are_unsupported
