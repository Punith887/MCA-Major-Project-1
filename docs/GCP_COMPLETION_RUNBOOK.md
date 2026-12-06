# GCP testing, migration, deployment and rollback

## Status and scope

Prepared by static source review only on `deployment/gcp-linux`. Phase 1–5 working-tree changes were retained. No tests, builds, migrations, containers or deployments were run for Phase 6. Windows Docker Desktop must remain OFF. No reset, staging, commit, push or account promotion was performed.

The base deployment instructions remain in [GCP README](../deployment/gcp/README.md). This guide covers the optional HTTP, Gemini and logging overlays and their release gates. Actual remediation restart remains hard-disabled; no state-changing broker is installed or enabled.

## Phase 6 final integration order (authoritative for the combined release)

This section supersedes earlier environment-only log binding instructions below. It is a deployment procedure for a later authorized GCP session, not evidence that activation or tests passed. The broker is read-only; the demonstration is a private one-shot HTTP probe, not checkout failure or infrastructure recovery.

### Configuration inventory

Use a protected VM-only `.env.gcp`, never a committed credential file. Optional overlay variables are required only when that overlay is selected. All external secret files must exist and be readable by UID/GID 10001, not world-readable. Compose file-secret permissions come from host ownership/mode; YAML does not repair them.

| Layer | Required configuration and initial state |
| --- | --- |
| Base `compose.gcp.yml` | `POSTGRES_DB`, `POSTGRES_USER`, URL-safe `POSTGRES_PASSWORD`, independent random `SECRET_KEY` of at least 32 characters. `GCP_AUTO_DETECTOR_ENABLED=false`; `GCP_PREDICTIVE_MONITOR_ENABLED=false`; `GCP_PREDICTIVE_MONITOR_RESOURCE_ID` blank until current resource registration; `GCP_PREDICTIVE_MONITOR_INTERVAL_SECONDS=300` (300–3600). Global flags enable workers only; per-resource saved preferences are separate. |
| HTTP `compose.gcp-http.yml` | `GCP_MINISHOP_SECRET_FILE`: external 32–128 printable-ASCII-byte operator credential, optional trailing newline. Both MiniShop demo flags remain false unless the later demo overlay explicitly enables the private probe. Zero metric baselines do not require fault activation. |
| Gemini `compose.gcp-gemini.yml` | `GCP_GEMINI_KEY_FILE`: external API-key file; `GCP_GEMINI_MODEL`: approved accessible model; `GCP_INSIGHT_PROVIDER=deterministic` initially, explicitly `gemini` only after validation. Inline `GEMINI_API_KEY` remains empty. Missing/malformed credentials or unavailable provider use deterministic fallback. |
| Logging `compose.gcp-logging.yml` | `GCP_LOKI_IMAGE` and `GCP_ALLOY_IMAGE`: reviewed digest-pinned images; distinct random 32-lowercase-hex `GCP_BACKEND_LOG_STREAM` and `GCP_MINISHOP_LOG_STREAM`; `GCP_LOG_BINDING_FILE`: external JSON file, initially `{}`; `GCP_LOG_SEARCH_ENABLED=false` until ready. The authoritative JSON shape is `{"backend":"<resource-uuid>","minishop":"<resource-uuid>"}`. `GCP_LOG_SOURCE_RESOURCES` is legacy and is ignored when the file is configured. |
| Read-only remediation `compose.gcp-remediation-readonly.yml` | `GCP_REMEDIATION_TOKEN_FILE` (43–128 URL-safe token characters), `GCP_REMEDIATION_BINDING_FILE` (exact five-field manifest documented in [broker instructions](READONLY_REMEDIATION_BROKER.md)), `GCP_REMEDIATION_RESOURCE_ID`, full 64-hex `GCP_REMEDIATION_RUNTIME_ID`; `GCP_REMEDIATION_READONLY_ENABLED=false`, `GCP_REMEDIATION_EMERGENCY_DISABLED=true` initially. |
| Private demonstration `compose.gcp-demo.yml` | Requires the HTTP overlay first; `GCP_DEMO_RESOURCE_ID` is the authorized MiniShop resource UUID; `GCP_DEMO_ENABLED=false`, `GCP_DEMO_EMERGENCY_DISABLED=false` initially. No public port, checkout fault or restart is enabled. Global/project remediation emergency stops also block demo arm/probe: deliberately review them rather than bypassing them. |

The demo and remediation overlays require existing resource identifiers even while disabled. Bootstrap without those two overlays until registration is available; do not invent UUIDs to satisfy interpolation. Runtime pins in demo, prediction, remediation and log bindings must all refer to the same currently registered MiniShop where applicable. Existing historical resources and preferences remain for audit; do not rename them to hide replacements.

### Exact staged order

1. Preserve the release manifest, reviewed images, current configuration, database revision, database backup and a tested restore in a separate database. Run the focused validation below only in an approved isolated test environment. Do not use production secrets, databases or an inherited production environment for tests.
2. Provision the external logging volumes and quotas described below, and `gcp_demo_socket` if needed. Socket directory owner 10001:10001/mode 0700; MiniShop owns its mode-0600 socket and backend mounts the volume read-only. Provision the logging binding file as `{}`. Keep log search/workers/provider execution off. Do not add public Loki, Alloy, broker or demo ports.
3. Start the base PostgreSQL and telemetry dependencies using the approved images. Start MiniShop initially with the HTTP overlay, both demo flags false, and its final planned logging stream ID if logging is selected. Start Loki/Alloy only after quota, permissions and exact-image configuration validation. Backend remains stopped until migration is serialized. The read-only broker depends on the healthy reduced Docker-stats broker; there is no dependency cycle with backend. Alloy retries are finite, so startup is not proof of ingestion.
4. With all backend writers stopped, use the reviewed backend release image for exactly one migration owner: `docker compose --env-file .env.gcp -f compose.gcp.yml run --rm --no-deps backend alembic current`, then `docker compose --env-file .env.gcp -f compose.gcp.yml run --rm --no-deps backend alembic upgrade head`, then repeat `alembic current`. Inspect history/head before upgrade. Do not bypass failed migrations. Backend startup retains the idempotent migration gate; use one backend process/replica.
5. Start backend and frontend with base plus selected HTTP/Gemini/logging overlays, all optional actions still off. Verify health, login using existing authorized accounts, fresh container/HTTP telemetry and the GCP deployment label. Register the current full MiniShop runtime through Monitoring. Do not promote users or manually change resource IDs.
6. If demonstration is selected, first configure its existing resource UUID and the private socket overlay. Set the desired demo flag, but apply the MiniShop service change first while the backend still has its old disabled configuration. This recreation changes MiniShop identity: generate a new MiniShop log stream ID, register the replacement runtime, then update `GCP_DEMO_RESOURCE_ID`, the predictive resource UUID, remediation UUID/runtime and the broker manifest to the new runtime. Never reuse the retired registration. Apply the final backend/collector/broker configuration only after those pins agree.
7. Finalize backend flags, secrets and optional overlays; generate a new backend log stream ID for any backend recreation. Register that final backend runtime. Update `GCP_LOG_BINDING_FILE` **in place** to the final resource UUIDs without recreating backend. Compose file secrets bind the inode: an atomic host-file replacement may leave the old file mounted. Use a protected in-place write during a maintenance interval; transient partial JSON fails closed with 503, never falls back. Verify the mounted file content safely without exposing credentials. This reload-per-request binding avoids the former self-binding recreation loop.
8. Bring up/check the read-only broker after the final MiniShop binding and reduced-socket endpoint are available. Verify actual private DNS/socket permissions and fresh authenticated health/diagnostics; service startup alone is not readiness. Only then set read-only execution true and deliberately clear the global emergency flag if approved. Project stops remain effective. Any subsequent backend recreation requires a fresh backend stream ID and file rebinding again.
9. Enable only the selected workers after binding/freshness checks; enable per-resource preferences via existing authorized APIs. Require actual recorded fresh cycles. For the traditional demonstration select Manual and require verified `paused`; for AIOps require verified `active`. Follow [the Phase 5 sequence](DEMO_RUNBOOK.md#phase-5-controlled-gcp-http-probe-source-prepared-not-deployed). No metric, incident, recovery, or execution outcome is synthesized.
10. Enable log search and Gemini explicitly only after their gates pass. Inspect real evidence through Monitoring, Incidents, AI Insights, Knowledge Base, Logs and Operations. HTTP-only incidents may return `no_evidence` for AI: that is not a failed cloud call or a claim of AI analysis. Health/read-only/dry-run/preparation results never mean a restart occurred. Preserve the distinction between recorded history and current runtime status.

Apply selected overlays in this order: base → HTTP → Gemini → logging → read-only remediation → demonstration. Do not mix Windows/local logging overrides into this stack. Backend networks merge to `app,data,monitoring,logs,remediation` when both private overlays are selected. MiniShop retains `app,monitoring`; demo uses the shared private socket, not a network. Secrets/volumes merge by service/mount target; logging is the only overlay that changes backend startup command, preserving migration-before-Uvicorn. Keep optional services out of the selected file list when not provisioned.

### Focused validation commands (not executed)

Run these in a disposable source checkout with existing approved dependencies, no real `backend/.env`, and no inherited production flags/secrets. Activate its existing Python environment first. Each block has the stated working directory; do not run the PostgreSQL suite against an application database. No dependency installation or upgrade is implied.

From `backend/`:

```sh
PYTHONPATH=.. python -m pytest tests/test_config.py tests/test_automatic_detection.py tests/test_automatic_prediction_lifecycle.py tests/test_http_detection.py tests/test_demonstration_mode.py tests/test_demonstration_fault.py
PYTHONPATH=.. python -m pytest tests/test_insight_api.py tests/insights/test_service.py tests/test_knowledge.py tests/test_logging.py tests/test_file_log_reader.py tests/test_remediation.py tests/test_readonly_broker.py tests/test_dashboard.py
```

From `minishop/`, in a separate process to avoid its `app` module colliding with the backend package:

```sh
python -m pytest tests/test_shop.py tests/test_logging.py
```

From `frontend/`:

```sh
npm test -- --run src/tests/AutomaticDetection.test.tsx src/tests/AutomaticPredictiveMonitoring.test.tsx src/tests/DemonstrationMode.test.tsx src/tests/DemonstrationFault.test.tsx src/tests/ContainerMonitoring.test.tsx src/tests/AIInsightsPage.test.tsx src/tests/AutonomousOperationsPage.test.tsx src/tests/deployment.test.ts
```

PostgreSQL exclusion/concurrency gate, from `backend/`, **only** in the explicitly isolated disposable cluster expected by the fixture:

```sh
AIOPS_ISOLATED_POSTGRES=1 ENVIRONMENT=test SECRET_KEY=test-only-secret-key-not-for-production DATABASE_URL=postgresql+psycopg://aiops_test@127.0.0.1:5432/aiops_concurrency_test PYTHONPATH=.. python -m pytest --confcutdir=tests/postgres tests/postgres/test_incident_concurrency.py tests/postgres/test_automatic_worker.py
```

On the GCP VM, from the repository root, after populating the protected configuration and all selected external files (omit unselected `-f` pairs):

```sh
docker compose --env-file .env.gcp -f compose.gcp.yml -f compose.gcp-http.yml -f compose.gcp-gemini.yml -f compose.gcp-logging.yml -f compose.gcp-remediation-readonly.yml -f compose.gcp-demo.yml config --quiet
```

This checks interpolation/Compose consistency only, not readiness, quotas, UID permissions, image-native Loki/Alloy syntax, socket compatibility, telemetry freshness or cloud access. Do not print fully resolved Compose configuration into shared logs. Inspect release-specific Loki/Alloy validation commands against the selected image before activation; no image was selected or executed here.

### Combined rollback

Stop the private probe first; keep authenticated Stop available until confirmation or expiry. Disable saved monitoring preferences, preserve conflict-protected mode restoration, activate project/global remediation stops, disable read-only execution/log search, and select deterministic insights. In-flight requests may finish; unavailable status is not a verified pause. Do not remove credentials/socket before attempting Stop.

Restore only a schema-compatible reviewed image/configuration manifest; do not downgrade Alembic blindly. Restore an incompatible database only into a separate verified backup destination while writers are stopped. Keep failed database/audit data, log volumes, positions and resource history. Remove optional overlays/services without volume pruning, destructive teardown or account changes. Any recreated MiniShop/backend requires new log stream IDs and final resource rebinding; refresh prediction/demo/remediation pins explicitly, never transfer approvals or assert recovery. Recheck health, freshness, authorization and `actual_restart_enabled=false` before returning service.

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

## Phase 4 logging activation gates (source-reviewed, not executed)

- The logging overlay needs no public ports or extra network attachments. Layer only onto the standalone GCP base: backend retains `app`, `data`, `monitoring` and adds internal `logs`; Loki/Alloy remain on `logs` only. MiniShop writes its dedicated volume. Preserve the backend migration-before-start command and the non-root UID/GID 10001 for both writers and Alloy. No Compose or image-native validation was executed.
- Before activation, provision the four external volumes with enforced filesystem quotas: 3 GiB for Loki, and operator-selected finite quotas for each application log volume and Alloy positions. Allow at least the three rotated 2 MiB files plus record/headroom overhead per writer. Verify owner 10001:10001, directory mode 0750 and log mode 0640; no shared writable parent directories, symlinks or hardlinks. Retention deletes asynchronously (24 hours plus deletion delay), not at a hard byte limit. Do not enable ingestion without quota/headroom monitoring.
- Use one process per writer/volume: Python rotation is not multi-process safe. Do not use external copy-truncate rotation or share a writer volume between replicas. The writer rejects symlink/non-regular/hardlinked destinations on Linux and reapplies 0640 on open. Keep the current single-worker startup; stop the old writer before replacement.
- Keep `GCP_LOG_SEARCH_ENABLED=false` during setup. Select reviewed digest-pinned Loki/Alloy versions and validate their exact config syntax in a later authorized session. Generate distinct new stream IDs on writer recreation, register full current runtime IDs through the existing authorized workflow, and set `GCP_LOG_SOURCE_RESOURCES` to administrator-owned project resource UUIDs. Confirm writer IDs equal `LOG_SOURCE_STREAMS`; an ID is an operator binding, not a client credential. Do not reuse a stream ID across projects or runtimes.
- Both reader modes now filter configured stream IDs, including rotated file backups. Missing/old IDs are not returned; malformed records mark results incomplete. Runtime telemetry freshness and admin/project checks remain mandatory before reading. File mode is not a bypass for required bindings. Loki responses reject compression, enforce a 2 MiB body limit and elapsed-time checks between reads, with a five-second socket timeout; this is not a hard wall-clock interrupt of a blocking read.
- Later regression gates: redaction of nested API keys and multiline/truncated quoted secrets; stale/missing file streams; Loki slow-drip/compressed replies; Linux symlink/hardlink refusal; existing role, foreign-project, stale-runtime, JSON rotation and frontend empty/error/incomplete states. Tests have been authored but not executed. No logging services were started.
- On activation failure, disable search first and keep it disabled while restoring the last reviewed image/config pair. Stop optional Alloy/Loki if necessary without deleting external volumes. If any writer is recreated, issue fresh stream IDs and rebind full runtime IDs before re-enabling search. Retain current authorization and migration gates; do not restore historical stream IDs merely to make old records visible.

## Rollback

- Disable optional log search and Gemini first if their gates fail; select deterministic insights. Keep required database migrations in any restored backend startup configuration.
- Restore the last known-good image/configuration manifest only after checking compatibility with the current schema. Do not blindly downgrade Alembic or delete new tables. If incompatible, stop writers and restore the verified pre-migration database backup to a separate volume/database, validate it, then switch the approved deployment to that restored database. Preserve the failed database and audit history for investigation.
- Removing logging services must not delete application logs, Loki data or positions. Keep external volumes and backups; no volume-pruning or destructive stack teardown.
- Any recreated writer needs a new rollout stream ID and fresh full-runtime binding. Disable search during rebinding; never relax authorization or use a shortened ID.
- Verify health, fresh telemetry, original role assignments, deterministic operation and restart hard-disable after rollback. Record failures, versions, timestamps and operator decisions without secrets.
