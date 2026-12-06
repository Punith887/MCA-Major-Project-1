# Controlled remediation source checkpoint

Source implementation only. Migration and tests have **not been executed**. No
containers, deployments, environment installations or infrastructure were changed.
The existing Knowledge Base frontend and legacy simulation API are retained.

## Persistence and transitions

Migration `20261206_0008` follows `20261204_0007`. It adds proposals, executions,
project emergency controls and resource admission guards. References retain
incident, predictive alert, knowledge article, resource and operator identities.
Foreign keys use RESTRICT to preserve evidence/history; deletion of referenced
application records therefore requires a future explicit retention policy.

- PENDING -> APPROVED or REJECTED; PENDING/APPROVED -> CANCELLED.
- APPROVED -> RUNNING -> SUCCEEDED, FAILED or CANCELLED.
- Emergency disable cancels pending, approved and running work; clearing the stop
  cannot revive cancelled work. An already-sent read-only request may finish, but
  its result cannot overwrite cancellation. No state-changing transport exists.
- Approval and execution revalidate the 15-minute proposal expiry, pinned identity,
  incident state/version, predictive evidence freshness (30 minutes), and active
  knowledge article version. Stale proposals require replacement.
- CAS version/state predicates protect approvals. One execution per proposal is
  enforced by a unique constraint, plus an atomic resource guard shared by all
  proposals for that resource. The project control row serializes admission and
  emergency-stop changes across processes.
- Creation keys are unique per project; reusing a key with different content is a
  conflict. Execution retries with the same key/mode return the existing record;
  a different key conflicts. There is no automatic execution retry.
- A dry-run consumes its proposal and cooldown too. SUCCEEDED means the selected
  mode completed, **not** that a service was restarted or recovered.
- Execution claims and start audits commit before I/O. Finish, proposal state,
  cooldown and final audit commit together. An interrupted request remains RUNNING
  until explicit timeout reconciliation; reconciliation never invokes the executor.
- Default cooldown is 300 seconds (30–3600 configurable). Default total I/O deadline
  is 10 seconds (1–30 configurable). Locks and database availability can affect
  HTTP response latency; the deadline is not a guarantee of database availability.

## API

All paths are under `/api/remediation`. GETs require authentication and project
ownership. Mutations additionally require admin or devops_engineer role, including
dry-runs and emergency controls. Existing project ownership semantics are retained;
being an admin does not grant access to another owner's projects. This version
allows the project owner to propose and approve; it does not implement two-person
approval.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/context?project_id=UUID` | Bounded owned resource/evidence selection (100 each) |
| GET | `/proposals?project_id=UUID&limit=20&offset=0` | Proposal history |
| POST | `/proposals` | Create/idempotently retrieve proposal |
| POST | `/proposals/{id}/decision` | Approve, reject or cancel with expected version and reason |
| POST | `/proposals/{id}/execute` | Explicit dry-run (default), read-only check or preparation |
| GET | `/executions?project_id=UUID&limit=20&offset=0` | Execution/health history |
| GET | `/projects/{id}/control` | Durable and effective emergency state |
| POST | `/projects/{id}/control` | Set stop with expected control version |
| POST | `/projects/{id}/reconcile` | Fail expired RUNNING records without retries |

Create accepts `project_id`, `resource_id`, `action`, `request_key`, optional
`incident_id`, `predictive_alert_id`, `knowledge_article_id`. At least one incident
or predictive alert is required. Actions are exactly `health_check`,
`resource_diagnostics`, `minishop_restart_prepare`. No command/URL field is accepted.
Execute accepts `expected_version`, `request_key`, `dry_run` (default true).
Decision accepts `expected_version`, `decision` (approve/reject/cancel), `reason`.
Control accepts `expected_version` (0 before first initialization), `disabled`.

## Restricted broker boundary

Default `REMEDIATION_READONLY_ENABLED=false`. Actual restart is **hard-disabled**:
there is no environment toggle, HTTP restart POST, Docker SDK/socket, subprocess,
shell, cloud or Kubernetes administration adapter. `BrokerExecutor.restart` always
raises `actual_restart_disabled`. The API cannot select an actual restart action.

Policy requires an operator-provisioned `REMEDIATION_RESOURCE_ID` and full 64-hex
`REMEDIATION_RUNTIME_ID`, matching a `docker_container` resource named
`minishop:<full runtime ID>`. Configuration is not modified by this implementation.
Knowledge/model/user prose never supplies executable actions. PostgreSQL,
Prometheus, backend and cloud targets are excluded, even from these operations.

Future provisioning of read-only broker access requires an independently trusted
broker at the fixed allowlisted `REMEDIATION_BROKER_URL` and a private
`REMEDIATION_BROKER_TOKEN`. No broker is started or installed here. The client only
GETs `/v1/minishop/health` or `/v1/minishop/diagnostics` with resource/runtime IDs.
No redirects, environment proxies or arbitrary destinations. Responses are bounded
to 8 KiB and validated for MiniShop service, pinned identities, finite numeric
diagnostics and timestamps no older than 30 seconds. Post-operation health must
have been observed after this execution started. HTTP 200 alone is not health.

The response contract is `resource_id`, `runtime_id`, `service: minishop`, timezone-
aware ISO `observed_at`, boolean `healthy`/`running`, optional `cpu_percent` and
`memory_bytes`. The future broker must compute these from live, independently
verified inventory and application health, never merely echo client-supplied IDs.

Restart preparation performs two read-only checks and records a non-executable
plan. It does not produce a restart authorization token. A future separately
approved restart broker must enforce authenticated access, broker-owned project
and service labels/full runtime identity, single-use execution IDs, deadlines,
cooldowns, emergency cancellation and bounded health verification. It must not
offer generic container operations or accept commands. Implementing that broker
and enabling real remediation require a separate source/security/runtime approval.
The AIOps backend must never receive unrestricted Docker socket access.

## UI

The existing Operations route/sidebar now exposes proposal/evidence selection,
policy results, review confirmation/reasons, approvals/rejections/cancellation,
dry-run/read-only/preparation controls, paginated histories and health verification.
All mutations are explicit. No polling drives execution. Emergency disable remains
available during a pending execution request. Ambiguous execution errors retain
the request key; users refresh history before retrying. Simulated, read-only and
preparation modes are labeled separately; actual execution is unavailable.

## Tests written, not run

- `backend/tests/test_knowledge.py`: CRUD/archive/audits, stale versions,
  ownership/roles, cross-project references, outcome requirements, bounded retrieval,
  deterministic and fake Gemini integration, rejection of model-forged knowledge.
- `backend/tests/test_remediation.py`: authorization/isolation, invalid actions and
  identities, state/version/expiry checks, idempotency, cooldowns, emergency stops,
  predictive/knowledge evidence, audit rollback, restart preparation, broker contract,
  timeout/failing health, interrupted-request reconciliation, concurrent approval
  and execution on separate disposable SQLite connections.
- `frontend/src/tests/AutonomousOperationsPage.test.tsx`: explicit approval/rejection,
  viewer restrictions, duplicate-click protection, dry-run vs read-only outcomes,
  emergency controls during execution, loading/empty/error and failed-health states.

SQLite concurrency tests do not certify PostgreSQL locking. PostgreSQL concurrency,
migration upgrade/downgrade, live broker integration and browser verification remain
unverified. No actual executor is available for these tests to enable.

### Manual test commands (not executed)

Use an existing dependency-complete environment; do not install or start anything.
From the repository root in PowerShell, if the existing interpreter is `.venv313`:

```powershell
& .\.venv313\Scripts\python.exe -m pytest backend/tests/test_knowledge.py backend/tests/test_remediation.py -q
Push-Location frontend
npm test -- --run src/tests/AutonomousOperationsPage.test.tsx src/tests/AIInsightsPage.test.tsx
Pop-Location
```

If that interpreter is elsewhere, substitute its existing absolute path. Tests use
disposable SQLite and mocked HTTP/provider adapters, not a deployed DB, Docker or
Gemini. No migration/deployment command is part of this checkpoint. Keep Docker
Desktop OFF and actual remediation disabled.
