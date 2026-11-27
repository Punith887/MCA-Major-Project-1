> **Verified deployment update ‚Äî 22 November 2026:** The approved MiniShop-only
> replacement is complete using the previously tested image. Current container:
> `d016fb5e516e0890a52dafb89d46f5b97e23ea9dc300882cadbc597c7693c484`.
> Health, three products, cart, simulated INR 999 checkout, and empty cart passed.
> Prometheus MiniShop target is UP; cart/checkout HTTP 200 counters are present.
> Fresh CPU/RAM samples carry the new ID (observed CPU 0.31465%, working set
> 33,439,744 bytes; sample age about 16 seconds). These are point-in-time readings.
> Private secret mount, loopback control listener, dedicated network, hardening,
> 0.5 CPU / 256 MiB limits and rollback image are preserved. Other seven container
> IDs, start times and mounts are unchanged. All four historical table fingerprints
> still match. Demo is unarmed and demo HTTP 500 counter is zero. No intentional
> fault was triggered. Registration awaits existing-owner authentication; no
> account or token was created. Earlier deployment-pending and live-scrape-failure
> statements below are superseded by this update. HTTP incident detection and
> automatic recovery remain unfinished. Execution stopped before fault testing.

# Verification √¢‚Ç¨‚Äù 22 November 2026

Tests used the existing backend Python 3.13 image as a network-disabled, read-only,
resource-limited disposable interpreter. No production database was attached.

- PASS: 25 MiniShop tests, including shopping, authentication, one-shot faults,
  expiry, concurrency, listener isolation, emergency disable after rate exhaustion,
  and histogram scrape with empty fast buckets. One existing Starlette deprecation warning.
- PASS: 83 backend tests across `test_container_metrics.py`,
  `test_container_detection.py`, `test_incident_api.py`, `test_incident_service.py`.
  One existing Starlette deprecation warning. These verify existing behavior, not a new HTTP detector.
- PASS: `git diff --check`; editor diagnostics for both changed Python files.
- PASS: live catalog has three products; add and simulated checkout returned INR 999.
- PASS: fresh CPU/RAM metrics for current MiniShop ID.
- PASS: PostgreSQL dump created and `pg_restore --list` read successfully.
- FAIL reproduced then fixed in source: disable returned 429 after rate exhaustion.
- FAIL reproduced then fixed in source: histogram scrape raised KeyError for empty 0.005 bucket.
- FAIL live: MiniShop Prometheus target returns HTTP 500; source fix awaits deployment.
- NOT TESTED: backup restore, live authenticated registration, live intentional fault,
  HTTP incident ingestion/deduplication, automatic recovery, ON/OFF, phone/LAN access,
  frontend regression suite, 30-user performance, PostgreSQL concurrency suite.

Latest database baseline: 2 resources, 3 anomalies, 1 incident, 4 audit records.
Historical incident b908e2ec-03b8-42b6-8d6e-bd745afeb243 is LOW/OPEN.
Row-content fingerprints are saved privately under `.local-backups/20261122`.
No application write to PostgreSQL was performed by this session.
Final comparison PASS: all four table counts and complete row-content fingerprints
matched the saved baseline (resources, anomalies, incidents, audit logs).

Reproduce MiniShop tests from repository root:

```powershell
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges:true --memory 256m --cpus 1 --pids-limit 64 --tmpfs /tmp:rw,size=32m -e PYTHONDONTWRITEBYTECODE=1 -v D:/Projects/MCA-Major-Project-1/minishop:/work:ro -w /work --entrypoint python mca-major-project-1-backend:latest -m pytest tests -q -p no:cacheprovider
```

## Phase F6 ó PASS (22 November 2026, 11:20 UTC / 16:50 IST)

- Deployed MiniShop source hashes match the source tested in isolation: 25 tests
  passed, one existing Starlette deprecation warning. Tests include one-shot
  concurrency, TTL, authorization, rate limiting and emergency disable after exhaustion.
- Runtime control listener verified at container loopback 127.0.0.1:9110 only;
  no host control-port binding. Secret mount remains read-only. Unauthenticated
  status returned 401; authorized preflight status was unarmed.
- Live preflight: eight containers running, seven health checks healthy, frontend
  in its previously verified running state. HTTP target UP; fresh CPU/RAM available.
- Exactly one live activation at 11:20:01.554893 UTC returned 200 with 60-second TTL.
  First probe returned controlled 500 at 11:20:01.561469 UTC; second probe returned
  200 at 11:20:01.563906 UTC. Final status: unarmed, zero seconds remaining.
- Prometheus demo_probe HTTP 500 counter changed from 0 to exactly 1; HTTP 200
  probe counter is 1. Prometheus MiniShop target remained UP.
- Normal health, three-product catalog, add-to-cart and simulated INR 999 checkout
  passed after the fault. Fresh container sample age was approximately 14 seconds.
- Current resource fce0dc97-dc97-45e7-80c8-9ad9695cb139 remains registered to the
  current runtime d016fb5e516e0890a52dafb89d46f5b97e23ea9dc300882cadbc597c7693c484.
- Complete pre/post fingerprints match for all 3 resources, 3 anomalies, 1 incident,
  and 4 audit records. No incidents created or resolved.
- All eight container IDs, image IDs, start times, host configurations and mounts
  are unchanged. No runtime recreation or exposure change.
- No automatic recovery implemented or executed. The successful second probe is
  the designed one-shot consumption behavior, not evidence of autonomous repair.
- Stopped after verification; no further activation or probe retries.

## Phase G1 ó source/tests PASS; live deployment pending approval

Implemented authenticated owner-scoped POST resource HTTP detection. Durable
append-only audit checkpoints and incident creation commit atomically. First
counter observation and process/counter resets baseline without historical replay.
No dependency, migration, control-endpoint access or automatic recovery added.

- 103 targeted/regression tests passed (HTTP detector, existing container ML,
  container metrics, incident API/service and Prometheus suites).
- 14 HTTP detection tests passed against the built candidate image's packaged code.
- One existing Starlette deprecation warning in each test run.
- Live read-only Prometheus queries validated actual labels, process marker and
  coherent scrape timestamps. Existing controlled counter remains 1.
- Editor diagnostics clear; Compose overlay validation and git diff --check passed.
- Database fingerprints unchanged; all eight original containers remain running.
- PostgreSQL lock concurrency under simultaneous polls is not runtime-tested;
  isolated API tests use SQLite. Live new-fault detection is NOT TESTED.
- Candidate mca-major-project-1-backend:g1 built; rollback image retained.
  No running service recreated. Backend replacement and a later new fault require
  separate explicit approvals. See HTTP_DETECTION_G1.md for API usage and limits.

## G1 approved backend deployment ó PASS (22 November 2026, 11:34 UTC)

- Verified current PostgreSQL backup archive listing, unchanged historical row
  fingerprints, rollback image match, Compose configuration and unchanged environment.
- Recreated only backend using mca-major-project-1-backend:g1 and the explicit
  Uvicorn command. Running process verified as Uvicorn, with no Alembic startup.
- New backend ID: 39282835fd75f97c8ee4af8129529998ab2b00f85807b4399be62a6f531f927d.
- Health returned status ok/database connected; Docker health healthy.
- Existing authenticated session: /api/auth/me returned 200. No credentials exposed.
- New endpoint present in OpenAPI. Owner-scoped resource read confirmed current
  MiniShop resource fce0dc97-dc97-45e7-80c8-9ad9695cb139 unchanged.
- First authenticated detection returned 200, baseline, counter 1, zero errors,
  null incident_id. Exactly one new checkpoint audit row (ID 5) was recorded.
- Two later polls returned 200, unchanged, zero errors and no incident; no additional
  audit rows. Historical 3 resources, 3 anomalies, 1 incident and 4 audit records
  retain identical fingerprints. Total audit rows now 5, as expected.
- Authenticated container metrics returned 200 with fresh CPU/RAM samples for
  current MiniShop and replacement backend. MiniShop scrape UP; HTTP 500 counter 1.
- All eight running; other seven IDs, images, start times, host configurations and
  mounts unchanged. No new fault, migration, recovery action or rollback performed.
- Existing Windows Exporter unavailable state remains unrelated and unchanged.
- Stopped. New-fault-to-incident live verification still requires explicit approval.

## G2 implementation ó PASS in isolated tests; deployment not authorized yet

22 November 2026: 105 backend regression tests passed; 20 focused tests passed
against packaged G2 backend image; one disposable PostgreSQL worker exclusion /
restart test passed. 27 frontend tests, TypeScript no-emit and production Vite
build passed. Existing Starlette deprecation warning remains.

G2 adds opt-in lifespan worker, durable owner-scoped per-resource controls,
PostgreSQL advisory exclusion, persisted due times / cycle results, and monitoring
UI. No deployment configuration changed and no live worker enabled. Both G2 images
built and current backend/frontend images retained under g2-rollback tags.

Final resources/anomalies/incidents/audit counts remain 3/3/2/6 with identical
row fingerprints. All original eight container IDs unchanged. Broker briefly
exceeded its existing 5-second health timeout during this work, then recovered
without intervention; fresh MiniShop sample age approximately 19 seconds.
No new live fault, recovery, schema migration, deletion or application-container
restart occurred. Disposable test PostgreSQL used tmpfs, no exposed ports or
persistent data volume, and was stopped after the test.

See AUTOMATIC_DETECTION_G2.md for boundaries, exact proposed override, audit growth,
worker status semantics, approval gates and rollout / rollback expectations.
