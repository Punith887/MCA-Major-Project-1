# Phase 14C core acceptance, 21 December 2026

Baseline 788e5e5. PASS covers the specified isolated acceptance checks. Earlier evidence is retained below. The production release gate is closed.

|Module|Status|Evidence and limits|
|---|---|---|
|Dashboard|PASS|Chromium rendered a real host capture and rejected it when the newest three minutes were withheld. A measured latency warning appeared for the owning project only.|
|Projects|PASS|Browser creation followed by an accepted metadata change and HTTP 409 for a stale edit. Prior reload and ownership checks retained.|
|Monitoring|PASS|Registered a disposable HTTP target. Immediate scheduled collection skipped it. After 15 seconds a measured response over 50 ms produced a warning. The operator still has to schedule app.monitor_apps for deployed bindings.|
|Anomalies|PASS|Browser detection persisted three anomalies from 61 read-only Prometheus observations. Viewer detection returned 403.|
|Predictions|PASS|Saved a 625 second minimum and reloaded status. AutomaticPredictor.tick persisted a successful forecast, then suppressed an early tick. Isolated replay used a single-worker lease. No long-running scheduler or live alert was enabled.|
|Incidents|PASS|Chromium acknowledgement and resolution persisted. All 16 PostgreSQL 17.5 concurrency cases passed including races, lock timeouts and audit rollback.|
|AI Insights|PARTIAL|Existing Gemini binding generated READY with HTTP 200 using gemini-3.1-flash-lite. No incident data sent. A real incident-shaped generation through the complete insights API and provider failure UI remain unverified.|
|Knowledge Base|PASS|A new article retained its incident link on reread. Another account received 404. Earlier browser editing and archive evidence retained.|
|Logs|PASS|Disposable Loki accepted a real push. API returned the matching event ID, zero for an absent search, 404 for unbound source and 403 for viewer. Chromium confirmed blank and unbound source states.|
|Remediation|PARTIAL|Project STOP lock persisted and denied clearing with 409. Prior isolated recovery retained. Supervised activation remains unconfirmed.|
|Deployments|PARTIAL|Two digest-pinned releases and authorized rollback verified in isolation. External protected runner and a signed GHCR build remain unverified.|
|Audit Logs|PARTIAL|Second-page full filtered download contained 52 unique persisted events. Cross-owner denial and STOP attribution passed. Missing historical actor and outcome fields cannot be reconstructed reliably.|
|Settings|PASS|Browser saved and reloaded policies. API rejected invalid latency and interval bounds, viewer writes and locking an inactive STOP. AI choice restricts the operator provider to deterministic incident insights. The policy lock cannot enable execution.|
|Authentication|PASS|Chromium registration and login, immediate role revocation on an existing token, sign-out, expired-token cleanup and redirect passed in an isolated database.|
|VM reboot|BLOCKED|Only production VM available, no nested KVM device. User retained no-cost limit and explicitly deferred reboot.|

## Phase 14C execution record

The GCP tests used disposable containers with resource limits. No Docker socket was mounted. The deployment adapter ran from the host. The read-only Prometheus captures went directly to isolated tests. The Gemini probe used the existing backend binding without printing credentials. No production write, deployment, fault, restart, recovery grant or additional VM. No Windows Docker. TypeScript and Vite build passed.

The browser suites in backend/tests/phase14c_*.py use the disposable core_browser fixture, an isolated /tmp database and a Vite build with /api as base. The analytics and session suites take read-only samples from tests/phase14c/metrics_read.py and host_read.py on stdin. The services suite uses an isolated Loki and a local HTTP probe. Registration and role mutations used disposable test accounts only.

The Phase 14B adapter served two Git-tracked documentation revisions at 4966b0b and 788e5e5 on isolated-core-docs. The loopback registry was temporary. The harness checked digest pulls, version labels, HTTP content, runtime identity and two health samples before requesting owner approval through the isolated API. The API reauthorized each switch and independently checked health. The second image digest was sha256:f99abdd615d793405e524a5ba81680264ce450864d9f5e3fe283d7354206c74b. Verified second job 89fca5c4-8d97-4e89-821f-276df57e91cb and rollback 9bbd074c-fe4d-412e-9337-77c63a1710fa. No GHCR publication. The Git revisions identify the served documents, not signed builds of the application.

The protected GHCR path requires an operator-configured CATALOG_BUILD_WORKFLOW filename, the allowlisted repository and authenticated GitHub CLI. [GitHub attestation verification](https://cli.github.com/manual/gh_attestation_verify) binds the image, source revision and workflow before activation. The negative CLI contract test uses a simulated rejection. The local registry is a test-only exception. No production runner was provisioned.

Audit actor source distinguishes a recorded snapshot, a current account lookup, a system action and unknown attribution. Names in old records are current account names unless a snapshot exists. No event was backfilled. CSV export reads all matching descending cursor pages into browser memory.

The [earlier supervised run](PHASE13C-LIVE-20261220.md) never established sustained activation. The API checks runtime identity, project STOP, mode and detector baseline before persisting intent. Missing activation evidence cannot distinguish a cancelled confirmation from a rejected or undelivered request. No fault retry or safety change was made. The previously passed isolated OFF checks do not establish VM reboot recovery.

---

## Prior baseline

### Core acceptance at 788e5e5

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
