# Phase 14 operational management

Phase 13C remains [live BLOCKED](PHASE13C-LIVE-20261220.md). Its [isolated evidence](PHASE13C.md) is retained. No live demonstration is scheduled.

## Route and control audit

The router has 14 page destinations, two layout wrappers and a fallback redirect. The sidebar links to all 12 protected destinations. A TypeScript syntax tree inspection of application code counted 65 button definitions. Each had a click handler or belonged to a form with a submit handler. The scan counted 57 direct Axios calls, including shared methods that serve multiple paths. This is static coverage. The tests exercise selected user journeys.

| Route | Controls and API coverage |
|---|---|
| /login, /register | Submit credentials, register and navigate. Auth session uses /auth/me and clears expired sessions. |
| / | Dashboard overview, incidents, deployments and host charts. Deployment reads now filter by project owner. |
| /monitoring | Projects, Prometheus jobs, container registration, health and telemetry, automatic detection, demonstration mode and private opt-in fault controls. Docker health bindings have a separate label. |
| /logs | Project and source selection, query, time range and results through /logs. Availability depends on configured sources. |
| /anomalies | Stored anomaly list and detection under /anomalies. |
| /predictions | Host and MiniShop forecasts, automatic status/configuration and alert history under /predictions. |
| /incidents | Acknowledgement, resolution, explanation, simulation and related knowledge. |
| /ai-insights | Incident selection and provider-backed insights with existing availability handling. |
| /knowledge | Article search, create, edit, archive and incident links. |
| /operations | Remediation proposals, decisions, execution, reconciliation, emergency controls and separate autonomous authorization. |
| /deployments | Database history, CI status, latest staging health and guarded rollback requests. |
| /audit | Event IDs, actor, timestamps, exact action and free-text filters, cursor navigation and recent recovery evidence. Unknown outcomes remain explicit. |
| /settings | Project, mode, project STOP, recovery link, role assignment and application registration. |

Removed the inactive notification bell and placeholder pages. Navigation, sign-out and mobile drawer controls use existing handlers. The dashboard distinguishes recorded resource state from fresh telemetry. No seed releases or synthetic health values are added.

## Staging CI contract

Set RELEASE_PROJECT to one staging project UUID, RELEASE_HEALTH_URL to its operator-controlled version endpoint and RELEASE_TOKEN to a dedicated random secret of at least 32 characters. Supply the token through a secret manager to backend and protected CI only. Keep RELEASE_ROLLBACK unset unless explicitly enabling it with the value enabled. Never use the MiniShop restart credential. Production and monitoring-only applications are outside this integration.

In a protected job with httpx, set RELEASE_API to the HTTPS base ending in /api/management/ and STAGING_ADAPTER to a trusted absolute executable path. The adapter takes one version argument, resolves an approved immutable artifact, deploys only to staging and exits zero after rollout. The controller runs no deployment commands. Configure the job with the staging environment's own approval and concurrency restrictions.

- Run `python deployment/gcp/release-ci.py --version VERSION` for a release. The runner reports running and the terminal outcome using the same job UUID. Verification needs HTTP 200 JSON with status equal to ok and version matching the release.
- A project owner with admin or DevOps role may queue an earlier verified staging version against the current release ID. Run the same protected job without --version to claim once within five minutes. The server checks STOP, role and ownership again. A queued rollback has no effect until claimed. An accepted external rollout cannot be cancelled by the platform STOP.
- If the adapter outcome is uncertain, inspect CI first. Reconcile the existing running job via POST /api/management/ci with X-Release-Token and the original id, version and confirmed status (failed or deployed). Never blindly replay. No external pipeline or credentials were provisioned in production.

## Additional applications

Configure DOCKER_MONITORS as an operator-managed JSON array. Each entry requires project (owner project UUID), service (lowercase slug), runtime (full 64-character Docker ID) and health (trusted HTTP or HTTPS URL). Use private endpoints with no embedded credentials. The endpoint or operator sidecar must return HTTP 200 JSON with status equal to ok and container_id matching the pin. No browser-supplied URL is fetched. Registration fails on ambiguous bindings or mismatched identity.

Use Settings to register or check a binding. Schedule `python -m app.monitor_apps` in the backend environment at the desired interval with overlapping jobs disabled. Each invocation checks registered applications once. Missing bindings are shown as unbound. Health is the last observation, with its timestamp. New IDs require new registration. These resources use docker_health. They receive no restart, fault or Docker socket permissions.

## Reboot and restore

For a reviewed persistent OFF deployment only, put compose.gcp-off.yml last after the restart overlay, with STOP already present in RESTART_CONTROL_DIR. It requires Compose support for !override. Inspect the merged configuration before deployment. The restart broker gets only state, control and secrets. The startup guard rejects a missing STOP, an enabled flag or a Docker socket. Never append a live overlay. Set BACKEND_ID, MINISHOP_ID, BROKER_ID and RESOURCE_ID from reviewed pins and run `bash deployment/gcp/off-readiness.sh` after boot. It observes stable runtime epochs and uses the existing cold-start barrier (40 minutes maximum, two fresh 5/5 rounds, current workers, original thresholds). It never starts a demonstration or rewrites pins.

For a trusted backup, generate a custom-format pg_dump and run psql -XAtq -v ON_ERROR_STOP=1 with deployment/gcp/backup-manifest.sql against the same frozen snapshot. Protect both files. Run `bash deployment/gcp/verify-backup.sh ARCHIVE MANIFEST` with the cached PostgreSQL 17.5 Alpine image. Restore goes to a new network-isolated container with temporary storage. The manifest checks migration revision, each public table's row count and last audit ID. It is a consistency check, not a content checksum. Storage is sized for the small validation dataset.

## Isolated GCP evidence · 20 December 2026

- Vite build succeeded. Vitest passed 145 tests across 17 files. Targeted API, dashboard and management checks passed 27 distinct tests after correcting SQLite UUID comparison.
- A disposable PostgreSQL database migrated to 20261217_0009. The protected runner used a local version-file adapter and loopback health fixture. Verified releases v1 and v2 and one authorized rollback to v1. Job IDs were 17c0ae58-6f87-4564-8129-844a0acc84ac, 82ad5e88-24ca-4b11-bf71-629f45a46f8d and 22f05886-83e3-45ba-8304-89531e2bdf81. A separate monitored binding passed registration and a scheduled sample.
- A second disposable database restored the archive and matched the manifest including three deployments and ten audit records.
- Compose fixture merging removed the Docker socket. An isolated broker with disposable credentials rejected missing STOP and verified disabled state on initial boot and after container restart. No VM reboot, production rollout, external CI deployment or live recovery was performed.
