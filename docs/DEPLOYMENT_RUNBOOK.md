# Phase 9 operations

Use an authorized operator account over IAP to aiops-server-01 in asia-south1-a. Keep ports private. On the Linux VM only, from the deployment owner's home directory, use the exact deployed wrapper.

```bash
cd ~/projects/aiops-validation-74cced5/phase8e-final || exit 1
stack() { bash ./stack.sh "$@"; }
stack config -q && stack ps -a
stack images
stack stats --no-stream
stack ps -aq | xargs -r sudo docker inspect -f '{{.Name}} {{.Id}} {{.Image}}' | sort | diff deployed -
```

Stop on drift, missing containers, missing mounts or interpolation errors. Check the four logging filesystems are mounted with free space and PostgreSQL has its original data volume. Keep the complete release tree and external secrets in restricted backups. Preserve phase7e/.env.gcp, phase8b/provider.env, logging.env and readonly.env outside Git. Check secret ownership and container UID access without displaying contents. Never publish resolved Compose output, raw inspection JSON or tokens.

## Release files and VM-only dependencies

Git archives the four Phase 7F files under `deployment/gcp/phase7f`. Only broker.yml participates in the final stack. The retry and probe scripts target an older release and can change containers. Keep them out of final-stack operations.

For offline reconstruction in a separate LF checkout of 74cced5, use the handover copy of `deployment/gcp/phase8b/config.patch` with `git apply` from the checkout root. Compare the resulting backend/app/core/config.py SHA-256 with the [manifest](FINAL_VALIDATION_REPORT.md) before provisioning. The archived compat.yml expects this file at /opt/aiops-phase8b/config.py and follows compose.gcp-gemini.yml. The patch is an unapplied deployment artifact. No new build or recovery exercise was performed.

The generated Python file, external credentials, environment files, log and remediation bindings, volume mounts, space timer, release images and runtime evidence stay on the VM. Preserve the VM wrapper and its phase7e candidate and phase8e-final monitor, nocopy and broker overlays separately. The repository does not contain the entire provisioned stack.

## Planned maintenance only

These procedures were not executed in Phase 9. Obtain a maintenance window, drain users, confirm a recent encrypted backup and isolated restore test. Record revision, image and runtime IDs, worker settings and bindings. Backend startup can migrate the database. Require a matching schema and a single backend.

```bash
# Shutdown in order, checking each step
stack stop -t 60 frontend backend
stack stop -t 60 remediation-broker minishop docker-stats-collector prometheus node-exporter docker-stats-broker
stack stop -t 60 alloy loki postgres
stack ps -a
```

For startup of the same stopped containers, repeat preflight. Run one group at a time. Wait for PostgreSQL, stats broker and Loki readiness before dependents. Check MiniShop identity, current metrics, collector health, broker bindings and log paths before backend startup.

```bash
stack start postgres docker-stats-broker node-exporter loki
stack start minishop docker-stats-collector prometheus alloy
stack start remediation-broker
stack start backend
curl -fsS http://127.0.0.1:8000/api/health
stack start frontend
curl -fsS -o /dev/null http://127.0.0.1:5173/
stack ps -a
stack exec -T prometheus wget -qO- localhost:9090/api/v1/targets | jq -e '(.data.activeTargets|length)==5 and all(.data.activeTargets[]; .health=="up" and .lastError=="")'
```

Require database connected, expected health and image manifest, fresh samples, both Loki sources, successful worker cycles and unchanged safety controls before reopening access. Start preserves existing container configuration. Editing env files alone does not change it.

## Recovery

Keep traffic closed on failure. Capture sanitized health, timestamps, disk usage and alarms. Check mounts, quota, UID access and dependencies before starting an existing stopped service. Never prune, remove volumes, replay deployment scripts or run a blanket Compose up. For suspected corruption stop writers, preserve the original volume and restore a verified backup into an isolated database. Compare revision, history and permissions before an approved cutover. Do not downgrade schema blindly.

For replacement or rollback, validate the complete matching image set, overlays, secrets and schema in isolation. Use [staged provisioning](GCP_COMPLETION_RUNBOOK.md) and [broker binding requirements](READONLY_REMEDIATION_BROKER.md). Keep workers, demo, log search and remediation disabled during rebinding. Register replacement runtimes, rotate affected log stream IDs, update log source mappings, prediction UUID, broker manifest and remediation UUID/full runtime pin together. Preserve old registrations. Recheck gates before approved reactivation. Never reuse a stale pin or assume Phase 7 rollback scripts cover Phase 8 services.
