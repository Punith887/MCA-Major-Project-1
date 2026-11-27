# G1 HTTP detection — implementation and deployment gate

Source and isolated tests are ready; not deployed or live-fault verified.
No new fault or production incident was created during implementation.

## Operator workflow after approved deployment

Use the existing project-owner session and authenticated API:

`POST /api/monitoring/resources/fce0dc97-dc97-45e7-80c8-9ad9695cb139/http-detect`

No request body. Use existing API authentication; never copy tokens into reports.
The API docs at http://localhost:8000/docs expose the operation after deployment.
There is no automatic poller in G1. Invoke once to establish `state=baseline`,
then poll at 15-second intervals during the demo, using the supported API workflow.
Baseline must succeed before asking approval for a new controlled fault.
The existing historical counter 1 produces no incident on initialization.
Prometheus scrapes every 15 seconds, so detection typically occurs within one
scrape plus one polling interval, excluding request latency and failures.
No new fault is authorized by this document.

After an approved new fault, `state=detected` includes incident_id and errors_detected.
Repeated polls return `unchanged` with no new incident. Open the existing Incidents
page (refresh if needed) to see LOW/OPEN, resource ID, detection time and JSON
evidence. Evidence explicitly labels the rule as non-ML; CPU/RAM ML is unchanged.

## Persistence, resets and limits

Existing AuditLog rows store append-only `minishop_http_checkpoint` events, scoped
to resource ID. PostgreSQL locks that resource before reading the checkpoint and
fetching telemetry. Incident and checkpoint commit in the same transaction.
Failed writes roll back both. No existing audit/incident/anomaly row is updated.
Backend restarts retain the checkpoint; unchanged polls do not append audit rows.
Concurrent PostgreSQL polls are serialized by the resource lock (5-second lock
timeout); executable tests use isolated SQLite and do not certify PG concurrency.

The client validates exactly one series per selector, healthy target, actual
scrape timestamps within 45 seconds, matching scrape times, finite integer counter,
process start marker, and fresh current container identity. Missing/stale data
returns 503 without advancing the checkpoint; wrong registered runtime returns 409.
Owner scoping returns 404 for foreign resources, before fetching telemetry.

A changed process start or decreased counter establishes a new baseline, with no
backfill. This conservatively misses faults before initial/restart baseline; it
does not invent an event from the old cumulative count. An unobserved decrease
without a changed process marker cannot be distinguished from an ordinary increase.
Multiple increments between polls produce ONE incident with the measured delta,
not fabricated per-request timestamps. Later distinct deltas create new incidents.
sample_time and previous_sample_time bound observation; detected_at is processing time.

## Deployment requires approval

Only backend needs recreation; no frontend, MiniShop, collector, or database change.
Candidate image: `mca-major-project-1-backend:g1`.
Rollback image: `mca-major-project-1-backend:g1-rollback`.
The image's default startup runs Alembic. The dedicated
[overlay](../backend/compose.http-demo.yml) instead starts Uvicorn directly, so
this deployment performs no migration. Existing bindings, networks, environment
and volumes are inherited unchanged. Validate the merged backend service before use.

After explicit approval, from repository root:

```powershell
docker compose -f docker-compose.yml -f monitoring/docker-stats/compose.stage1.yml -f monitoring/docker-stats/compose.stage2.yml -f backend/compose.http-demo.yml up -d --no-deps --no-build --pull never backend
```

Expect a brief API interruption and a new backend container identity. Existing
backend monitoring resource remains historical; CPU/RAM history starts anew for
the replacement. MiniShop's identity and current registration remain unchanged.
Verify backend health, authenticated baseline, unchanged-counter behavior, eight
running services and unchanged historical rows before requesting fault approval.

Rollback after approval: use a backend-only image override selecting the retained
rollback image, keeping the direct Uvicorn command. No database restore is needed;
new checkpoint/incident rows remain valid existing-model data. Do not delete them.

G1 baseline and backup are private under `.local-backups/20261122/g1`.
The custom PostgreSQL dump listing was verified; restore was not performed.
