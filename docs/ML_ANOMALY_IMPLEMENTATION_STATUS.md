# ML anomaly implementation status — 23 November 2026

## Approved live validation update — 23:15 IST

**READY for the existing manually triggered ML demonstration:** exactly two authorized authenticated detection POSTs completed successfully using the existing deployed backend. The earlier partial-readiness assessment below is historical. No build, restart, deployment, migration, fault, tunnel or worker activation occurred.

Preflight confirmed 40 valid observations against the unchanged minimum 30 and 60-minute window. Resource ID: `fce0dc97-dc97-45e7-80c8-9ad9695cb139`; current MiniShop runtime ends `c484` as recorded below.

| Evidence | Before | After request 1 | After request 2 |
| --- | ---: | ---: | ---: |
| HTTP response | — | 200 | 200 |
| Observations processed | 40 at preflight | 41 | 44 |
| Newly persisted anomalies | — | 2 | 3 |
| Total database anomalies | 6 | 8 | 11 |
| Current MiniShop anomalies | 3 | 5 | 8 |
| Total incidents | 3 | 3 | 3 |
| New incidents | — | 0 | 0 |
| Duplicate resource/timestamp groups | 0 | 0 | 0 |
| Completion audit ID | latest 2498 | 4225 | 4226 |

Request 1 ran 23:12:19.634–23:12:21.246 IST. Request 2 ran 23:14:26.029–23:14:26.571 IST. Both were single fetch POSTs to `/api/anomalies/detect`, without retries, using the browser's existing authenticated session. New anomaly IDs:

- Request 1: `19018379-3735-46fe-83c0-dd5774595313`, `4b3cd7fe-4726-4ef3-8b34-daf4cfb400bf`.
- Request 2: `58dffa64-5559-402c-b1e9-6e79004f0b1c`, `80aaca9a-b290-48fe-9103-4f622d870e3d`, `fb36152a-9351-4a56-ae12-5e0b98976654`.

All five have correct MiniShop identity, finite scores, low severity and link to existing open incident `c9b43654-ec7a-4340-ae14-e090e14a400e`. Its pre-existing HTTP incident title remains unchanged: existing correlation groups by resource/project, not detector type. All three incident IDs, statuses, severities and updated_at values remained unchanged. New-incident creation was not exercised live; linking/reuse was.

Read-only PostgreSQL transactions independently verified persisted IDs, timestamps, scores, counts, duplicate checks and both completion audit payloads. Authenticated GETs returned all 11 anomalies and 3 incidents. The browser anomaly page rendered all five new records with their score, resource and incident ID. Existing records remained present.

Deduplication limit: no exact resource/timestamp duplicates or extra incidents were created. The second run is a moving-window query with 44 rather than 41 observations and different selected historical source timestamps, so three additional rows are not duplicate keys. This live test does not prove identical-input replay suppression; the prior isolated replay tests provide that coverage. Window refitting and unaligned evaluation times can change flagged observations between runs.

RAM: baseline 830.70 MiB free; last pre-request-1 743.06; between requests 902.35; pre-request-2 monitor first sample 778.09; final 863.64. The short first monitor started after request 1 finished (minimum 724.02 MiB), so its in-flight RAM minimum is not known. The second monitor spanned request 2 and observed minimum 726.00 MiB. No measured value was below 700 MiB; no unobserved peak claim is made. Final backend and PostgreSQL healthy, database connected; all eight application containers running.

Remaining limitations: manual trigger only; no ML scheduler, no forecasting, no guaranteed anomalies on normal traffic; nonnumeric preprocessing fix still source-only; low memory headroom; no new-incident creation or concurrent PostgreSQL replay test performed live. This approval for exactly two detection requests is now exhausted.

---

## Historical pre-approval audit

**PARTIALLY READY — isolated tests pass; real telemetry inference works; a new live persistence run requires approval.** No application container was restarted/replaced, no live database write was requested, and no fault was injected.

## Implementation map

| Component | Classification | Tests/evidence | Deployment and operation |
| --- | --- | --- | --- |
| Prometheus collection/history | Fully implemented | Query, identity, freshness and failure tests; 5/5 live targets healthy | Deployed; current MiniShop history reaches minimum |
| Feature preparation | Fully implemented for collected metrics; robustness fix tested | Missing/NaN/infinite/nonnumeric fixtures | Existing numeric path deployed; new coercion fix source-only |
| Isolation Forest | Fully implemented | 9 algorithm tests; actual deployed model scored 30 live samples | Deployed and callable; no persisted model artifact |
| Anomaly service | Fully implemented | Resource isolation, timestamp deduplication, severity, commit rollback | Deployed; existing stored records visible; new live writes unverified this audit |
| Incident correlation | Fully implemented | Active/acknowledged reuse, resolved replacement, severity escalation, repeated run | Deployed; all 6 retrieved anomalies have incident IDs |
| Authenticated API trigger | Fully implemented | SQLite API pipeline, auth/ownership and history errors | POST exists; no live POST performed this audit |
| Frontend anomaly view | Fully implemented | 5 new component tests; authenticated page inspected | Deployed; existing data loads; browser Run detection withheld |
| Scheduled/autonomous ML execution | Missing | Call-site and startup inspection | No ML scheduler deployed; no enabling setting exists |
| Failure forecasting | Missing / outside scope | Existing model scores observed history | Must not be presented as future-failure prediction |

The last verified stage was isolated inference/persistence plus insufficient live history. This audit reached read-only inference on sufficient current real metrics. The next unverified transition is a newly approved API inference result persisted to PostgreSQL and then refreshed in the browser.

## Architecture and actual inputs

[Collector](../monitoring/docker-stats/collector.py) samples every 15 seconds. [Prometheus](../monitoring/prometheus/prometheus.yml) scrapes every 15 seconds. [History queries](../backend/app/services/prometheus_service.py) evaluate 60-second steps over the configured 60-minute lookback.

Container resources use **CPU cores and memory working-set bytes only**. CPU percent is divided by 100; memory is bytes, not percent. Identity includes project, service and full container ID. Query requires a current matching runtime, unique series, finite nonnegative values, complete aligned fields, running/success flags, and source timestamps no more than 60 seconds old at each evaluation. Reused source timestamps are deduplicated. Missing collection periods are not invented. Replacing a container requires registering the new runtime; historical records remain valid history.

Application Prometheus jobs use process CPU cores, resident memory bytes, HTTP request rate and HTTP 5xx rate. Required CPU/memory/request timestamps must intersect; absent 5xx series defaults to zero. **Network traffic is not a model feature.** MiniShop's container workflow does not use its shopping HTTP counters as ML features.

[Detector](../ai_engine/anomaly_detector.py) creates an N-by-feature numeric matrix and filters rows with missing/nonfinite features. The source fix coerces nonnumeric input to NaN before the existing filter, instead of raising a batch-wide ValueError. It does not fill invalid observations with zero. There is no normalization stage or imputation model.

Every execution fits and scores the observed window with the existing scikit-learn IsolationForest: 100 estimators, random_state=42, n_jobs=1, contamination=0.05. Minimum configured sample count is **30**, unchanged. Labels -1 are anomalous; score is the negated decision_function, not a probability. Relative outliers can be flagged during healthy operation. This is retrospective anomaly detection, not forecasting or proof of an operational fault.

## Trigger, API and persistence

[AnomaliesPage](../frontend/src/pages/AnomaliesPage.tsx) loads resources and anomalies on mount and refreshes them after successful Run detection. It displays resource, timestamp, status, score, observed features and incident ID. Empty/loading/error states exist. It does not poll or run ML automatically.

- `GET /api/monitoring/resources`: owned resource selection.
- `GET /api/anomalies`: owned persisted observations.
- `POST /api/anomalies/detect`: authenticated `{ "resource_id": "existing UUID" }` action; query → fit/score → persist → response.
- `GET /api/incidents`: existing owned incident records.

The [API](../backend/app/api/routes/anomalies.py) enforces ownership, reports insufficient history as 422, telemetry failure as 503 and unknown/unowned resource as 404. Its response contains sample_count, lookback_minutes, anomaly_count (newly persisted), incidents_created and anomaly records. Repeating a run can report zero new records despite scoring outliers already stored.

[Persistence](../backend/app/services/anomaly_service.py) locks the resource, deduplicates resource/timestamp pairs, and uses the existing database unique constraint. It attaches new anomalies to an open/acknowledged incident for that resource/project or creates one; severity comes from metric thresholds, not score magnitude. A new event after resolution creates a new incident. Anomalies, incident changes and completion audit commit together; SQLAlchemy errors roll back. PostgreSQL-specific concurrent execution was not retested live; sequential SQLite tests are not proof of PostgreSQL concurrency.

Structured backend request logs and persisted `anomaly_detection_completed` audit entries are existing evidence paths. There is no additional ML logging service.

## Automatic execution finding

Only the authenticated anomaly route calls detect_anomalies in application code. [Startup](../backend/app/main.py) optionally starts [AutomaticDetector](../backend/app/services/automatic_detection.py), which calls the rule-based HTTP detector, not Isolation Forest. Turning AUTO_DETECTOR_ENABLED on would not enable ML scheduling. No backend replacement or flag change can activate nonexistent scheduled ML code. Adding a scheduler would expand the current execution design; none was added or claimed operational. The existing supported demo trigger is the authenticated API/UI action.

## Read-only live evidence

At **23:01:14 IST** (17:31:14 UTC), the running backend's unmodified model processed:

| Item | Result |
| --- | --- |
| Runtime | `minishop:d016fb5e516e0890a52dafb89d46f5b97e23ea9dc300882cadbc597c7693c484` |
| Valid observations / minimum | 30 / 30 |
| First source timestamp | 2026-11-23T17:01:01.498247+00:00 |
| Last source timestamp | 2026-11-23T17:30:59.046886+00:00 |
| Features | cpu_cores, memory_bytes; all finite |
| Scored / flagged | 30 / 2 |
| Score range | -0.2511887105148645 to 0.1934042799817315; all finite |
| Database persistence from this check | None; direct query/model call only |

Earlier in this audit the same pipeline returned 26 observations; normal collection reached 30 without changing thresholds or creating load. Query alignment may select different source samples across runs; results are tied to the recorded snapshot.

Authenticated live GETs returned HTTP 200: 6 anomalies (6 incident-linked), 3 incidents. Browser displayed their resource names, timestamps and scores. Backend health returned database connected. All eight application containers remained up; seven have passing healthchecks. Source/deployed hashes match for anomaly route, persistence and Prometheus service. Detector differs only by the tested preprocessing edit.

## Tests actually executed

| Stage | Passed | Failed | Skipped | Deselected |
| --- | ---: | ---: | ---: | ---: |
| Added algorithm regression, before fix | 8 | 1 | 0 | 0 |
| Algorithm after fix | 9 | 0 | 0 | 0 |
| Prometheus/container/API/service/incident selected tests | 102 | 0 | 0 | 2 |
| Frontend anomaly page | 5 | 0 | 0 | 0 |

Final selected checks: **116 passed, 0 failed, 0 skipped, 2 deselected**. Initial expected regression failure is recorded separately, not hidden. The backend selection was six files with `-k 'not register and not login'`; this is not a full-suite result. One existing Starlette/AnyIO deprecation warning occurred. Editor reported no diagnostics in changed Python/test files; git diff --check and prepared Compose config validation passed.

Backend files: [algorithm tests](../backend/tests/test_anomaly_detection.py), [Prometheus tests](../backend/tests/test_prometheus_service.py), [container metrics tests](../backend/tests/test_container_metrics.py), [container detection tests](../backend/tests/test_container_detection.py), [anomaly service tests](../backend/tests/test_anomaly_service.py), [incident service tests](../backend/tests/test_incident_service.py), [API tests](../backend/tests/test_api.py). Frontend: [AnomaliesPage tests](../frontend/src/tests/AnomaliesPage.test.tsx).

Tests used existing images with network disabled, read-only source mounts and temporary scratch space. Backend database was in-memory SQLite with ENVIRONMENT=test and DATABASE_URL=sqlite://. One test process at a time; BLAS/OpenMP threads set to one. Frontend used one worker with file parallelism disabled. No dependency installation, project build or synthetic live telemetry.

## Files changed in this task

- [Detector](../ai_engine/anomaly_detector.py): one-line nonnumeric coercion fix.
- [Algorithm tests](../backend/tests/test_anomaly_detection.py): invalid/missing features, normal-history majority and deterministic output.
- [Service tests](../backend/tests/test_anomaly_service.py): failed transaction leaves no anomaly/incident.
- [Container detection tests](../backend/tests/test_container_detection.py): insufficient/unavailable history writes no anomaly/incident.
- [Frontend tests](../frontend/src/tests/AnomaliesPage.test.tsx): load, empty, inference/refresh, failure, preservation of history.
- [Optional Dockerfile](../backend/Dockerfile.ml-fix) and [Compose override](../compose.ml-fix.yml): prepared narrowly scoped deployment, not built or applied.
- This status, [RAM audit](ML_ANOMALY_RAM_AUDIT_2026-11-23.md), and [demo guide](ML_ANOMALY_DEMO_GUIDE.md).

Earlier changes, including the automatic HTTP test correction and readiness overrides, were preserved and are not part of this task's new changes. No production schema, authentication, frontend implementation, model threshold or monitoring configuration changed.

## Memory and approval boundary

Windows: initial 6979.58 / 7975.30 MiB used (87.51%), final 7244.02 MiB (90.83%); available 995.72 → 731.28 MiB. Docker total 699.81 → 728.88 MiB. See timestamped [audit](ML_ANOMALY_RAM_AUDIT_2026-11-23.md). These are snapshots, not peaks or attribution of memory growth to ML.

No deployment occurred. The numeric live path works in the current image, so replacement is unnecessary for the immediate live persistence check. The preprocessing fix remains source-only. The single next action is approval for one authenticated current-MiniShop detection POST and one repeat for deduplication verification, including its normal anomaly/incident/audit writes. This may link to or escalate an existing active incident; no existing records will be deleted or manually resolved.
