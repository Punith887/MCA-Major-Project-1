# G2 automatic HTTP detection — tested, not deployed

22 November 2026. Builds: `mca-major-project-1-backend:g2` and
`mca-major-project-1-frontend:g2`. Existing deployment configuration is unchanged.
The running G1 system remains manual. Do not call it autonomous recovery.

## Implementation

FastAPI lifespan starts one lightweight sequential thread only when
`AUTO_DETECTOR_ENABLED=true` (default false). Resources are separately opt-in;
owner-scoped settings default to disabled with interval 15 seconds (range 15–300).
No Redis, scheduler dependency, fault control access, new table, or migration.

The thread does not depend on an open browser. It discovers registered MiniShop
resources and reuses the G1 service with the actual project owner, only while
that owner remains active. Temporary failures are recorded with safe error codes;
the loop continues. No arbitrary exception text or secrets are recorded.

A PostgreSQL transaction advisory lock on a separate connection covers each
cycle across backend processes. The existing G1 resource lock and atomic incident
checkpoint transaction remain the final duplicate guard. The saved last-cycle
time prevents a second instance immediately repeating work after lock release.
SQLite worker operation fails closed; SQLite tests explicitly inject a test lease.

Resource settings use append-only `http_monitor_config` audit records. Each due
cycle appends `http_monitor_success` or `http_monitor_failure`, including start/end,
result, and safe error code. Existing audit records are never updated or removed.
One enabled resource at 15 seconds generates up to 5,760 cycle rows per day; this
is suitable for the short demo, not a long-term retention strategy. Pause when idle.

Existing checkpoint 2 is retained. Enabling at unchanged counter 2 creates no
incident. First observation/reset semantics remain G1's conservative baseline;
unobserved faults across a process restart may be missed rather than replayed.
After database connection loss, a cycle can be retried; the G1 checkpoint still
prevents duplicate incidents even if a cycle-status write was interrupted.

Pause is durable and takes effect after any in-flight cycle. Interval is measured
from the last completed cycle, avoiding overlaps/catch-up bursts. No automatic
recovery is performed. Resource replacement requires new registration/enablement;
an old enabled runtime becomes degraded instead of receiving unrelated metrics.

## API and UI

Owner-authenticated GET/POST:
`/api/monitoring/resources/{resource_id}/automatic-detection`

POST body: `{"enabled":true,"interval_seconds":15}`. Disabling uses false.
These controls follow the existing owner-scoped detection policy; they do not
grant incident resolution or remediation permission to viewer accounts.

Infrastructure contains an Automatic MiniShop HTTP detection panel, scoped to
the selected project's resources. Browser polling only reads status; it does not
drive detection. It shows configuration, last success, last result/error, incident
count, worker responsiveness, and last telemetry connectivity assessment.

- Paused: resource disabled.
- Active: enabled and recent successful backend cycle.
- Degraded: enabled and recent failed backend cycle.
- Unavailable: disabled worker deployment, unsupported database, missing/stale
  cycle evidence, or unreachable status API.

Worker evidence expires after interval + 60 seconds. Status is heartbeat-based,
not instantaneous proof of thread liveness. Prometheus status is the last cycle's
assessment, not a new connectivity probe. Historical DB resource health is not changed.
Incident count includes prior G1 HTTP incidents; last result identifies a new one.

## Verification

- 105 backend regression tests passed; background thread operated without browser
  detection calls, checkpoints survived new worker instances, and failures/resets
  did not create incidents or terminate the loop.
- Disposable PostgreSQL concurrency test passed: real advisory lock excluded a
  rival worker before telemetry fetch; a restarted worker did not duplicate the
  incident. Test cluster had no network/host ports, no persistent data volume,
  bounded memory, and was stopped afterward. Production DB was not used for tests.
- 27 frontend tests passed, including unavailable/degraded states and enable/pause.
- TypeScript no-emit check and Vite production build passed.
- No production fault, new live incident, worker activation or container replacement.

## Proposed deployment — requires explicit approval

Expected new override (NOT applied or written as deployment configuration):

```yaml
services:
  backend:
    image: mca-major-project-1-backend:g2
    command: [uvicorn, app.main:app, --host, 0.0.0.0, --port, "8000"]
    environment:
      AUTO_DETECTOR_ENABLED: "true"
  frontend:
    image: mca-major-project-1-frontend:g2
```

Preserve current bindings, networks, credentials, volumes and all existing Compose
layers. Direct Uvicorn avoids the image's default Alembic command. Target only
backend/frontend with --no-deps --no-build; brief API/UI interruption and new
backend/frontend runtime IDs are expected. Six other services remain untouched.
Then enable only current MiniShop resource through its owner-authenticated API.
Expected DB changes: one configuration audit event plus cycle audit events; no
incident at unchanged counter 2. Observe at least two cycles with browser closed,
reopen status, and compare historical rows before any separately approved fault.

Rollback images: `mca-major-project-1-backend:g2-rollback` and
`mca-major-project-1-frontend:g2-rollback`. Pause resource first; any container
rollback also needs approval. No database restore or data deletion is needed.
Current backup: `.local-backups/20261122/g2/database-before.dump`.

## Deferred scope

No live G2 end-to-end claim until approved deployment/enablement. No new live fault
is authorized. Existing deterministic/local-model explanations and simulation
are retained; HTTP-specific AI explanations and safe live recovery need their own
implementation and approval steps. The supplied master prompt ended during G2.5.
