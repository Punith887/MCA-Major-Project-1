# ML anomaly demonstration guide

**Update, 23 November 23:15 IST:** The two approved live requests are complete. Existing manual ML workflow is verified through PostgreSQL persistence, incident reuse, authenticated retrieval and browser display. Requests processed 41 and 44 observations and persisted 2 and 3 anomalies. No new incidents or duplicate resource/timestamp keys were created. All five anomalies linked to the existing current-MiniShop incident. This two-request authorization is exhausted; do not automatically execute the earlier proposed steps again. Details and limitations are in the [updated implementation status](ML_ANOMALY_IMPLEMENTATION_STATUS.md). No deployment is needed for the verified numeric telemetry workflow.

The following preparation notes describe the pre-approval state and procedure:

Status: **PARTIALLY READY**. Real-history inference succeeds. New live persistence and browser refresh after that write require approval. Scheduled ML execution is not implemented.

## Presenter workflow

1. Keep existing services running; close unused Chrome/editor windows. Check RAM before testing; below 700 MiB available, defer intensive work. Start normal metric collection at least 30–35 minutes before the demonstration.
2. Open `http://localhost:5173/anomalies` using the existing authenticated account. Select the **current** MiniShop runtime ending `c484`, not the older resource ending `40c5`. Verify identity again if containers have changed.
3. Explain: container CPU cores and memory bytes are sampled from Prometheus; 30 valid historical observations are required. Thirty shoppers are not required. The model detects unusual observations, not future failures.
4. Read-only demonstration is already possible: display the six existing anomaly records and linked incident IDs. Label these as historical records.
5. **Only after approval for live database writes**, press Run detection once. This calls `POST /api/anomalies/detect` for resource ID `fce0dc97-dc97-45e7-80c8-9ad9695cb139` (verify that ID still belongs to the selected current runtime before use). It can insert anomalies, create/link/escalate incidents and append audit evidence.
6. Verify successful sample_count, newly persisted anomaly_count and incidents_created. Inspect refreshed anomaly records and related incidents. Zero new records can be valid. Do not fabricate anomalies or change thresholds.
7. If approved as part of the same validation, repeat once and compare timestamp/resource keys to check deduplication. A rolling window may contain genuinely new source timestamps, so require no duplicates rather than insisting every second run has zero new events.
8. Recheck backend health, PostgreSQL health, container status and RAM. Record actual outputs in the status and memory documents. No live write was executed during the current audit.

Existing permissions are preserved: the anomaly action requires authentication and resource ownership; incident lifecycle actions have separate role restrictions. Do not elevate a viewer or acknowledge/resolve historical incidents just to make the demo appear successful.

## Interpretation and limitations

- At 23:01:14 IST the deployed model scored 30 real observations and flagged 2. Those results were not persisted. Future windows can differ.
- Scores are negated decision-function values, not percentages/probabilities. High anomaly score does not imply critical severity; metric thresholds determine severity.
- HTTP automatic detection is a separate rule-based subsystem. The previous worker-enablement override does not schedule ML; do not apply it for this task.
- There is no automatic ML scheduler or future-failure forecaster. Present the supported manual API/UI workflow accurately.
- Container replacement invalidates old runtime queries. Keep the working MiniShop unchanged.
- A 422 insufficient-history response needs more valid normal collection; a 503 needs telemetry/identity inspection. Do not lower the sample threshold.

## Optional preprocessing-fix deployment — not authorized or executed

This fix is not necessary to process currently valid numeric telemetry. Prefer finishing the approved live inference check without a restart. If deployment is later approved, remeasure RAM first and preserve the current image. No full dependency rebuild is needed.

From the repository root, after explicit build/replacement approval:

```powershell
docker tag sha256:0cc0c057263b3b21d4412bc4601dc7dcd3fcd5ae7a5bcb32d18f24bc7273a02a mca-major-project-1-backend:ml-audit-base
docker build --pull=false -f backend/Dockerfile.ml-fix -t mca-major-project-1-backend:ml-validation-fix .
docker compose -f docker-compose.yml -f compose.logging-deploy.yml -f compose.ml-fix.yml up -d --no-deps --no-build --pull never backend
```

The [Dockerfile](../backend/Dockerfile.ml-fix) reuses existing installed dependencies and copies only the detector. The [override](../compose.ml-fix.yml) starts uvicorn directly, bypassing Alembic, and keeps the unrelated HTTP worker disabled. No MiniShop, PostgreSQL, monitoring or frontend service is targeted. The derivative build is prepared but untested; record candidate image ID and rerun the focused algorithm tests against it before deployment. Confirm current source diff is still exactly the reviewed fix before building.

After replacement, check `/api/health`, Docker health, Prometheus targets, authenticated anomaly GET, and RAM. Backend container ID changes; do not silently register it or change historical records. MiniShop identity should remain unchanged. Production configuration/replacement approval is distinct from permission for inference database writes.

## Rollback

No deployment or live database write happened in this task, so no runtime rollback is currently needed.

If the optional replacement is approved and later needs rollback:

```powershell
docker compose -f docker-compose.yml -f compose.logging-deploy.yml -f compose.demo-readiness-rollback.yml up -d --no-deps --no-build --pull never backend
```

The existing [rollback override](../compose.demo-readiness-rollback.yml) pins the audited image ID and disabled HTTP worker; it deliberately retains migration-free uvicorn startup instead of the original migration-running shell command. This is a functional image/config rollback, not restoration of the old container ID. It does not delete anomaly/incident/audit records produced by approved inference. Do not run destructive SQL as a rollback.

To reverse only the source fix, replace `.apply(pd.to_numeric, errors="coerce").astype("float64")` with `.astype("float64")` in [the detector](../ai_engine/anomaly_detector.py). Preserve other staged work; do not git reset the repository.

For evidence, see [implementation status](ML_ANOMALY_IMPLEMENTATION_STATUS.md) and [RAM measurements](ML_ANOMALY_RAM_AUDIT_2026-11-23.md).
