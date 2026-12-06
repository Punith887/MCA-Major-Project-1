# GCP testing, migration, deployment and rollback

## Status and scope

Prepared by static source review only. No tests, builds, migrations, containers or deployments were run for this completion. Windows Docker Desktop must remain OFF. Work targets branch `deployment/gcp-linux`; inspection found a clean checkout at `8c4d67b`, not the earlier 40 tracked/7 untracked snapshot. No reset, staging, commit or account promotion was performed.

The base deployment instructions remain in [GCP README](../deployment/gcp/README.md). This guide covers the optional HTTP, Gemini and logging overlays and their release gates. Actual remediation restart remains hard-disabled; no state-changing broker is installed or enabled.

## Static findings

- Alloy reads dedicated sanitized files, preserves the complete JSON line and extracts only its timestamp. LokiReader selects the low-cardinality source label, then applies `| json | stream_id="..."`. It independently rejects missing or mismatched stream IDs in returned records. Rollout IDs must NOT become indexed labels. Alloy may add a filename label; there are only two fixed paths. Validate syntax against the exact pinned Alloy image before deployment; compatibility here is source-level, not a running integration result.
- Log access requires ADMIN plus ownership of the bound resource's project. GCP additionally requires a Docker resource, a configured stream ID and an exact match to current fresh container telemetry. A replacement runtime yields 409 and requires explicit operator rebinding. Missing telemetry fails closed. Do not alter roles to make logging work. Existing shared-process logs are platform-admin data, not tenant-isolated logs.
- Backend lifespan configures sanitized Uvicorn logging; MiniShop configures it after Uvicorn configuration and before server startup. Access logs are disabled. Both request middlewares emit sanitized JSON. Logs rotate at 2 MiB with two backups (about 6 MiB per writer plus bounded record overshoot). New files use mode 0640; both application users and Alloy use UID/GID 10001. Existing files must also have correct ownership and modes. Initial open failures may prevent startup; runtime write failures are suppressed, so absence of events must not be called healthy.
- The logging override retains Alembic upgrade-before-server ordering using shell AND; migration failure prevents serving. Do not replace it with a bare Uvicorn command.
- Backend retains app/data/monitoring networks when the logs network is added by Compose merge. Only backend, Loki and Alloy need the private logs network. MiniShop writes a volume and does not need Loki connectivity. Loki and Alloy publish no ports. Alloy has no Docker socket.
- Dashboard health is actual stored status, explicitly labeled as recorded, not a live application health check. Unknown stays unknown. Fresh running-container CPU/RAM telemetry is separately identified and does not prove application health. Short IDs are display-only; registration and authorization use full IDs.
- Frontend layout, sidebar and dashboard consume `VITE_DEPLOYMENT_LABEL`, defaulting to Local environment. The GCP frontend Dockerfile supplies GCP private environment. Vite reads it at startup/build time, not from backend settings.

## Later test gates (not run in this session)

Use already approved isolated test environments; never point tests at production databases or real Gemini credentials.

1. Run MiniShop tests, especially zero HTTP baselines with both demo controls disabled, per-instance isolation, request accounting, logging and fault controls.
2. Run backend configuration, insights, logging, dashboard, HTTP detection, Knowledge Base and remediation suites. New coverage includes bounded secret-file reads, invalid/missing secret fallback without provider calls, stable deterministic content, JSON rollout filtering, returned-entry validation, non-admin denial before reader access, current-runtime binding and operator-owned stream IDs.
3. Run frontend Vitest coverage for deployment labels, resource formatting, recorded health and ContainerMonitoring, then the existing dashboard-related/host chart tests. The registration assertion must include the full expected runtime ID.
4. Run repository-required static/type/build checks only in the later authorized validation session. Do not interpret authored tests as passed.
5. On the GCP VM, validate the merged Compose configuration and the exact pinned Alloy/Loki configs without starting the production workload. Check migration command, image digests, environment, no public log ports, retained database network, read-only mounts, resource bounds and secrets. Avoid printing resolved secrets to shared logs.

## Provisioning and rollout order (GCP VM only, later authorized session)

1. Preserve a release manifest with image digests, configuration checksums, current database revision and last known-good application version. Back up PostgreSQL and verify restoration to a separate database before migration.
2. Use standalone `compose.gcp.yml`, not Windows overrides. Add only the reviewed optional `compose.gcp-http.yml`, `compose.gcp-gemini.yml` and `compose.gcp-logging.yml`. Keep project scope `mca-major-project-1`. Follow the base guide for SSH tunnels; do not expose services publicly.
3. Provision external named volumes `gcp_backend_logs`, `gcp_minishop_logs`, `gcp_loki_storage`, `gcp_alloy_positions` on quota-bound storage. They are explicit external names, not project-prefixed names. Owner must be 10001:10001; directories must allow owner write/traverse and group read/traverse. Verify application write and rotation plus Alloy read access under the actual UIDs. Never use mode 0777. Enforce the Loki 3 GiB quota externally; 24-hour retention is not a disk quota. Bound positions storage and reserve headroom.
4. Set reviewed digest-pinned Alloy and Loki images. Generate distinct random 32-lowercase-hex backend/MiniShop stream IDs per rollout. Keep log search false until binding is complete. Never derive stream IDs from a client request. Recreating a writer means rotate its stream ID and rebind its resource explicitly.
5. The HTTP override requires an external MiniShop secret file even though demo flags remain false. Mount a protected operator-generated file; do not enable demo endpoints to obtain zero baselines.
6. For optional Gemini, mount the external key file readably for UID 10001 and inaccessible to other users, select an approved model, and keep the inline API key empty. Never commit credentials. Missing, unreadable, oversized, blank or malformed files select deterministic fallback; confirm the UI's fallback reason. Explicit deterministic mode must make no provider request. Changing a mounted key requires backend restart to reload cached settings.
7. In a maintenance window, stop competing backend writers/workers and serialize schema migration. Inspect Alembic history/current/head using the release image. Source revisions include Knowledge Base `20261204_0007` and remediation `20261206_0008`; confirm these against the actual release. Apply upgrade once under operator supervision, inspect current revision, then start the backend. Its startup upgrade is retained as an idempotent gate. If migration fails, stop; do not start a migration-bypassing command.
8. Start the reviewed services following the base guide. Verify database readiness, backend health, MiniShop health, Prometheus target freshness and full Docker identities. Register current containers using the normal authorized application workflow. Configure source-to-resource UUID bindings for an existing administrator-owned project; never automatically promote accounts.
9. Enable log search only after bindings are verified. Confirm a sanitized event from each writer reaches Loki with the expected JSON stream ID. Check old/missing stream IDs cannot be returned, unauthorized users get 403, foreign projects get 404, and replacement identities get 409. Check denied requests do not query Loki.
10. Check log directory permissions, rotation during controlled non-sensitive traffic, positions persistence, ingestion gaps after Alloy restart, bounded disk usage, and backend-to-Loki/Alloy-to-Loki private DNS connectivity. No-loss delivery is NOT guaranteed: Alloy retries are finite and has no disk WAL. Keep application health and telemetry availability distinct.
11. Verify UI labels, full-ID tooltips, unknown/empty/error states, deterministic fallback, Knowledge Base provenance and controlled remediation dry-run behavior. Actual restart must remain disabled in API and UI; preparation is not execution.

## Rollback

- Disable optional log search and Gemini first if their gates fail; select deterministic insights. Keep required database migrations in any restored backend startup configuration.
- Restore the last known-good image/configuration manifest only after checking compatibility with the current schema. Do not blindly downgrade Alembic or delete new tables. If incompatible, stop writers and restore the verified pre-migration database backup to a separate volume/database, validate it, then switch the approved deployment to that restored database. Preserve the failed database and audit history for investigation.
- Removing logging services must not delete application logs, Loki data or positions. Keep external volumes and backups; no volume-pruning or destructive stack teardown.
- Any recreated writer needs a new rollout stream ID and fresh full-runtime binding. Disable search during rebinding; never relax authorization or use a shortened ID.
- Verify health, fresh telemetry, original role assignments, deterministic operation and restart hard-disable after rollback. Record failures, versions, timestamps and operator decisions without secrets.
