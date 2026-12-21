# Core acceptance, 21 December 2026

Acceptance requires a real workflow, authorization checks, persisted results and visible failures. PARTIAL includes implemented controls awaiting verification. Missing evidence does not establish a defect. Route rendering alone does not establish acceptance.

[Inventory](CORE_INVENTORY.csv) lists static JSX definitions and decorated API handlers by file and line. Shared controls can render multiple times. Component names are syntax candidates. This scan cannot verify runtime bindings. See [route map](PHASE14.md), [production read checks](PHASE14A-LIVE-20261220.md), [staging gates](PHASE14B.md) and [recovery limits](PHASE13C.md). Retain 56fd1b7 and all subsequent evidence.

|Module|Status|Implemented|Missing or unverified acceptance|
|---|---|---|---|
|Dashboard|PARTIAL|Owner overview, incidents, deployments, charts|Compare fresh and stale panels with source records across accounts|
|Projects|PARTIAL|Monitoring creation and Settings metadata edits|Browser creation and stale edit conflict|
|Monitoring|PARTIAL|Job and resource registration, health, detection and modes|New target sampling over multiple cycles and threshold changes after reload|
|Anomalies|PARTIAL|Stored list and detection|Browser detection through persisted results and denied writes|
|Predictions|PARTIAL|Forecast, automatic configuration and history|Interval bounds, reload and subsequent scheduled results|
|Incidents|PARTIAL|Acknowledgement, resolution and knowledge links|Full browser lifecycle and concurrent transition checks|
|AI Insights|BLOCKED|Provider selection in server configuration and incident insights|Provider generation and error handling with authorized isolated credentials|
|Knowledge Base|PARTIAL|Search, create, edit, archive and links|Cross-account denial and incident linking|
|Logs|PARTIAL|Source, query and range selection|Isolated ingestion, source denial, empty and unavailable UI|
|Remediation|PARTIAL|Proposals, decisions, reconciliation, STOP and authorization|Supervised recovery remains blocked. Verify STOP across VM boot|
|Deployments|PARTIAL|GitHub commit and digest catalog, owner requests, claim, health, history and rollback gates|Protected runner and verified registry provenance, adapter-specific failure diagnostics, real approved rollout and rollback|
|Audit Logs|PARTIAL|Stored events, actor, time, action, outcome, project lookup, filters, cursors, page CSV and recovery evidence|Unlinked historical events, missing outcomes, full filtered export|
|Settings|PARTIAL|Display name, project metadata, modes, role changes, STOP and recovery link|Project-wide intervals and thresholds, AI configuration and recovery policy editing|
|Authentication|PARTIAL|Registration, login, session and sign-out|Fresh browser registration, expiration and role revocation across sessions|
|Boot recovery|BLOCKED|Prior isolated broker OFF startup and restore checks|Authorized isolated VM reboot and post-boot verification|

## Current GCP checks

Disposable limited containers on aiops-server-01. Backend tests used SQLite with no networking, test identities and independent sessions. No production database, service configuration or host Docker socket mounted. Four management tests passed including edits, validation, stale project rejection, viewer denial and cross-owner rejection. Salon test skipped intentionally. Frontend TypeScript and Vite build passed.

The management suite passed again with persisted health mismatch diagnostics. Release history now distinguishes unavailable health, missing catalog entry, service mismatch and version mismatch. CI adapter failures remain generic. Five management Vitest tests passed. A wider backend run passed 353 cases and skipped 18 before failing setup because its archive lacked broker modules. After including the modules, 78 tests across broker, recovery, remediation and simulation passed. These were separate runs.

Chromium used backend/tests/core_browser.py with a disposable SQLite database, a Vite build using /api, and the network disabled. Login, profile and project edits across reload, action filtering, CSV content, and knowledge creation, update, reload and archive passed. The first shared-connection fixture intermittently failed on reload and returned a remediation context 500. With independent SQLite connections the 500 did not recur. All twelve protected routes rendered. Host metrics, container metrics and host forecasts returned 503 without Prometheus. The log source was unavailable (404). No live telemetry acceptance is inferred from these checks.
