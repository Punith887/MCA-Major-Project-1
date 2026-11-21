# Resume prompt

## Stage 10 complete — 2026-11-21

Stages 1–10 are complete for the current local prototype scope. Read
`docs/DEMO_RUNBOOK.md` for exact safe commands and browser steps. Final evidence:
137 backend tests passed with one existing deprecation warning (excluding the
opt-in PostgreSQL concurrency suite), 24 React tests passed, and the TypeScript /
Vite production build passed. Kubernetes readiness rendered locally with
`kubectl kustomize deployment/kubernetes`.

Stage 9 browser verification used separate ports 8001/5174, in-memory SQLite,
real local Prometheus telemetry and a demo-only `ANOMALY_MINIMUM_SAMPLES=10`
override because only 12 real observations were available. It created one linked
incident, rendered the deterministic explanation, completed an approval-gated
simulation with no executor, and confirmed duplicate approval returns 409 while
the incident remains open. Read-only Docker inspection confirmed no real service
or volume changes.

Do not restart implementation from Stage 1. If continuing, start with a targeted
review or explicitly requested enhancement. Preserve all current changes, Docker
volumes, PostgreSQL data and healthy containers. Do not commit, push, deploy to
cloud, invoke paid APIs, run real remediation, or claim the optional Ollama path
was verified. Current limitations: Windows Exporter is DOWN; local model inference
was not run; Kubernetes/cloud assets are readiness-only; the standard detector
minimum is 30 samples.

## Latest milestone — Stage 9 live detection and regressions

137 backend tests (excluding opt-in PostgreSQL concurrency), 24 React tests and
TypeScript check passed. Isolated browser fixture on ports 8001/5174 uses test
SQLite and real Prometheus. Browser registered backend and detected **2 anomalies
from 35 live samples, creating 1 incident** only in memory. No production writes.
Next: verify explanation and simulation in browser, finalize Stage 9 evidence and
Stage 10 demo documentation. Temporary fixture account is demo@example.com /
DemoOnly-Local-12345 and must never be used as a production account.

## Latest milestone — Stage 8 readiness render passed

Kubernetes backend template and cloud-readiness documentation added. Local
`kubectl kustomize deployment/kubernetes` passed; no cluster or cloud operations.
Next Stage 9: backend/frontend regressions, integrated workflow and security
checks. Then Stage 10 final demonstration documentation. Recheck live history
scoring without writing PostgreSQL. No running image has been redeployed.

## Latest milestone — Stage 7 simulation verified

Audited simulation plans and explicit role/owner-gated approval implemented;
**4 tests passed**. No executor, no infrastructure actions, no incident mutation.
React plan/approval UI added. Next Stage 8: Kubernetes/cloud-readiness files only,
no cluster apply or cloud deployment. Then Stage 9 integration/security tests and
Stage 10 demonstration documentation, with candid runtime limitations.

## Latest milestone — Stage 6 explanation API verified

Deterministic incident explanations plus optional disabled-by-default local Ollama
adapter and incident UI button implemented. **7 backend tests passed**. No model
download/inference performed; mocked provider path only. Next Stage 7: durable
approval-controlled remediation simulation, no shell/Docker/cloud action executor.

## Latest milestone — Stage 5 source verified

React live container panel added with bounded session charts, registration and
existing anomaly/incident navigation. **3 React tests and TypeScript check passed**.
No containers rebuilt/deployed. Next: Stage 6 local optional incident explanations
with deterministic fallback, then simulation/readiness/security/demo stages.

## Latest milestone — Stage 4 unit/API verified

Stage 4 implemented: owned container-runtime registration, scoped CPU/RAM history,
two-feature existing Isolation Forest and existing incident persistence. **56 tests
passed** across new container and existing API/Prometheus suites. Live history
read succeeded with 18 samples; live scoring requires 30 and remains pending.
No production database writes, migrations or container changes.

Next: Stage 5 live React snapshot polling/charts, registration and anomaly/incident
navigation, reusing current pages. Then Stages 6–10 sequentially. Recheck live
read-only scoring when history reaches minimum. See latest progress entry for
changed files and coverage; older next-task entries are superseded.

## Latest verified milestone — Stage 3

Stage 3 source implementation validated: **24 targeted tests passed** after fixing
live Prometheus sub-millisecond evaluation timestamp rounding; **9 host API tests
passed**. Existing live Prometheus verifier and current source snapshot client
read all five real services successfully. Broker/collector health probes time
out despite fresh metrics; no runtime changes made. Running backend image was
not redeployed; authenticated API checks used TestClient, not the deployed image.

Exact next task: Stage 4 per-container-runtime resource registration and CPU/RAM
history -> existing Isolation Forest -> existing anomaly/incident persistence.
Use only real CPU/RAM features, preserve runtime IDs and resource ownership,
exclude stale/failed samples, reuse deduplication and incident lifecycle. Then
continue Stages 5–10. Use `.venv313`; preserve all existing work and services.

## Current session — environment recovered, live Stage 3 pending

Use existing `.venv313` (Python 3.13.17); dependencies are installed. User reports
verified Stage 3 targeted tests: **22 passed, 1 warning in 0.68s**. Docker is now
accessible. Broker and collector are unhealthy; other project services are
healthy/running. Next: diagnose health failures read-only, validate live Stage 3,
then Stage 4 ML/incident integration and subsequent stages in the specified order.
Do not repeat environment recovery or recreate healthy containers. Older blockers
below are historical. No runtime changes have been made in this session.

## Latest continuation — environment recovery blocked, 2026-11-19

This section supersedes older continuation instructions below. Python 3.13 was
not found via the launcher, PATH, registry, standard installation locations or
common uv/pyenv/conda locations. Only Python 3.15 is registered. Existing `.venv`
uses 3.15.2 and contains only pip; preserve it. Docker's Linux-engine pipe is
still absent. No dependencies or interpreter were installed, no runtime changed,
and Stage 3 tests remain unexecuted.

Required installation: **standard Windows x64 CPython 3.13 with pip and venv**,
alongside the existing 3.15 installation. Use its exact executable path or verify
launcher discovery. Do not change pinned project dependencies to fit 3.15.

Exact next task after installation:

1. Read checkpoints and Git status; verify Python 3.13 and check whether
   `.venv313` already exists before creating/reusing a separate environment.
2. Install unchanged `backend/requirements.txt` only into that compatible venv.
3. Run `backend/tests/test_container_metrics.py` and
   `backend/tests/test_prometheus_service.py`, then existing host-metrics API
   regression tests. Fix failures; verify authentication, identities, units,
   freshness and missing data. Mark Stage 3 complete only after passing tests.
4. Docker unavailability blocks live integration, not safe unit-tested work.
5. Continue in the user-specified order: Stage 4 ML anomaly/incident integration;
   Stage 5 React monitoring; Stage 6 GenAI explanations; Stage 7 approval-controlled
   remediation simulation; Stage 8 Kubernetes/cloud readiness; Stage 9 testing
   and security; Stage 10 demonstration documentation. Reuse existing features.

Preserve venvs, data, volumes, containers and uncommitted work. No commit/push,
destructive operations, paid services or real remediation. Remain resource-efficient
for 8 GB RAM. Update both checkpoints after each meaningful milestone. Original
detailed acceptance criteria have not been recovered; consult existing relevant
documentation before extending a stage rather than claiming invented criteria.

## Current continuation (supersedes recovery-only instructions below)

The user linked the README and authorized ongoing implementation. Container
monitoring is the next selected increment under roadmap item 2. The authenticated
read-only `/api/monitoring/container-metrics` endpoint, schemas, fixed-scope
Prometheus query and focused tests are now written but **not test-verified**.
Do not recreate them or claim the increment complete.

**Exact next task:** use an available Python 3.13 test runtime and the existing
pinned requirements in an isolated environment, then run:

```text
python -m pytest backend/tests/test_container_metrics.py backend/tests/test_prometheus_service.py -q
python -m pytest backend/tests/test_api.py -k host_metrics -q
```

Current blockers: only Python 3.15 is installed; existing `.venv` contains only
pip, pytest cannot start, and a binary-only dependency dry-run cannot resolve
numpy==2.3.2 for this runtime. Docker Desktop's Linux-engine pipe is absent.
Do not upgrade dependency pins or overwrite the existing venv to work around it.
No dependencies were installed. Editor diagnostics were clear; tests have not run.
Python syntax compilation of all four changed/new Python files and
`git diff --check` passed; these do not substitute for the blocked tests.

API semantics: shared authenticated local telemetry, exactly five allowlisted
services, full container IDs, source timestamps, CPU percent (nullable warm-up,
may exceed 100), RAM usage/working-set/limit bytes. Invalid, incomplete, stale,
failed or ambiguous replacement data returns 503; no zero fabrication, writes,
ML integration or remediation.

Once verified, integrate this endpoint into the existing Monitoring page and add
focused UI tests. Subsequent README roadmap headings need concrete acceptance
criteria. Preserve all existing changes and update both checkpoints at each
milestone. See the latest section of IMPLEMENTATION_PROGRESS.md for details.

Resume the MCA AIOps project in `C:/Users/Public/MCA-Major-Project-1`.

Read [IMPLEMENTATION_PROGRESS.md](./IMPLEMENTATION_PROGRESS.md), this file and
`git status --short` first. These are recovered checkpoints created 2026-11-19:
the originals were missing and had no Git history. Do not assume this recovery
record contains the original roadmap.

Last locally documented milestone: Phase G Stage 2, Prometheus integration,
recorded complete in [STAGE2.md](../monitoring/docker-stats/STAGE2.md).
Historical result: 16 Linux tests passed. Recovery inspection found matching
collector/configuration/test code; merged Compose validation passed. Live
verification and test rerun remain incomplete because Docker Desktop's Linux
engine pipe was absent. Do not report historical tests as freshly passed.

The first unfinished implementation task is not established. The user has been
asked for the original checkpoint contents/location. Obtain that information or
the intended next task before inventing backend/ML integration requirements.
If supplied, reconcile it with the existing work and continue without repeating
completed stages. When Docker is available, use the existing isolated Stage 1/2
suite and read-only Prometheus probe to finish milestone verification.

Preserve the existing modified Prometheus configuration and untracked
monitoring/docker-stats directory, PostgreSQL data, Docker volumes, existing
services, unrelated containers and all other uncommitted changes. Do not perform
a full repository audit. Use targeted checks, and update both checkpoints after
each small milestone, including accurate blockers if interrupted.

Do not commit, push, perform destructive operations, deploy to paid cloud
services or execute real infrastructure remediation. Recovery made no runtime
changes and created only these two checkpoint files.
