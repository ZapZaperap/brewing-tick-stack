# brewing-tick-stack

Reproduce the inspected Raspberry Pi brewing telemetry stack with Ansible
and Docker Compose, restoring persistent application state separately.

**No production IaC deployment has been performed.** InfluxDB was recovered from its
November 5 WAL collision using a verified backup and isolated-copy tests.
Native ingestion is working again; see the [recovery record](docs/influxdb-recovery.md).
Migration still requires its separate backup/restore review and approval.

```mermaid
flowchart LR
  Hydrom --> MQTT[Mosquitto: native shared broker]
  Fridge[Fridge telemetry] --> MQTT
  MQTT --> Telegraf[Telegraf: native systemd]
  Telegraf --> Influx[InfluxDB 3 Core: Compose target]
  Influx --> Grafana[Grafana: Compose target]
  Grafana --> nginx[nginx: native reverse proxy]
  nginx --> Clients[LAN and Tailscale clients]
```

Mosquitto, Telegraf and nginx remain native because they integrate with the host
and support other workloads. InfluxDB and Grafana have pinned ARM64 images,
separate persistent bind mounts, restart policies and health checks. Application
ports publish only to loopback; Grafana uses internal Compose DNS for InfluxDB.
Tailscale authentication and the host firewall retain their existing management.
The source installation currently runs both applications natively.

The actual configuration includes a shared fridge database and MQTT ACL, the
literal batch string `"null"`, InfluxDB node ID `primary-node` and a query-file
limit of 2000. These are preserved rather than replaced with prompt examples.

## Repository

- `inventory/`, `group_vars/`, `playbooks/`: target and guarded deployment.
- `roles/`: native services, Docker installation and application deployment.
- `docker/`: Compose and Grafana provisioning/dashboard exports.
- `scripts/`: read-only capture and isolated/offline validation tools.
- `secrets/`: ignored controller inputs and setup instructions.

## Workflow

For a reusable host-level test environment, follow the [disposable ARM64 VM setup on Arch](docs/arch-vm.md). The helper prepares files; it does not start or deploy a VM automatically.

The [restore and MQTT ingestion rehearsal](docs/restore-rehearsal.md) passed against the November 18 backup. The disposable Debian 13.8 ARM64 VM also passed deployment, idempotence, reboot and ingestion checks; see [validation](docs/validation.md). Production migration approval remains pending. The subsequent [SSD rehearsal](docs/ssd-storage.md) also passed missing-mount protection, Docker restart refusal and recovery.

The December 11 native checkpoint is verified on SSD and Arch; its isolated
restore passed with both datasources and all three current dashboards, including
red_ale. The proposed first production switch is documented in the
[application-only cutover runbook](docs/cutover-runbook.md). It requires separate
window approval and leaves shared native configurations unchanged.

[Back up to Arch](docs/backup-to-arch.md) describes the guarded native backup and SSH pull procedure.

1. Complete [source capture](secrets/README.md), keeping private files out of Git.
2. Review [inspection](docs/inspection.md), [architecture](docs/architecture.md)
   and [migration gates](docs/migration.md).
3. Follow [operations](docs/operations.md) to prepare a fresh Pi, restore state,
   validate configuration and deploy after approval.

All deployment gates default to false. Existing native application services must
be stopped in an approved cutover before the playbook proceeds. Ansible does not
migrate, repair, delete or initialize production databases.

## Checks

With the isolated tools from requirements-dev.txt installed:

```sh
ANSIBLE_HOME=/tmp/brewing-ansible-home /tmp/brewing-iac-venv/bin/ansible-playbook --syntax-check playbooks/site.yml
ANSIBLE_HOME=/tmp/brewing-ansible-home PATH=/tmp/brewing-iac-venv/bin:$PATH ansible-lint --offline playbooks/site.yml
/tmp/brewing-iac-venv/bin/python scripts/validate.py
python3 scripts/check-compose.py
```

`scripts/smoke-images.py` additionally starts disposable containers with
synthetic credentials, tmpfs data, no network and no published ports. It tests
image startup, health tooling, UID compatibility and dashboard provisioning.
It requires completed exports and Docker access; it does not establish that
existing InfluxDB state is recoverable.

The root-only discovery report is ignored under `inspection-private/`.
Never commit it. [Validation results](docs/validation.md) distinguish completed
checks from migration and restore testing still pending.
