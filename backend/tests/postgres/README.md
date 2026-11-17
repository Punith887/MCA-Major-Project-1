# Isolated PostgreSQL concurrency verification

These opt-in tests must run in a disposable PostgreSQL cluster, never the
application Compose database. They create tables from SQLAlchemy metadata and
insert synthetic records; they do not validate or execute Alembic migrations.
The regular SQLite test configuration must be excluded with `--confcutdir`.

## Isolation used for Phase D2

- PostgreSQL 17.12 from the already-local `postgres:17-alpine` image.
- A new container with `--network none`, no published ports, no host bind mounts,
  and tmpfs storage at `/var/lib/postgresql/data` (128 MiB) and
  `/var/run/postgresql` (8 MiB).
- Database `aiops_concurrency_test`, user `aiops_test`; trust authentication is
  confined to this disposable, externally unreachable cluster.
- PostgreSQL memory cap 192 MiB, one CPU, 16 MiB shared buffers, 20 connections.
- A separate test runner using the local project backend image and an explicitly
  overridden Python entrypoint. The normal backend startup command is never run.
- Runner shares only the disposable PostgreSQL network namespace, has a 384 MiB
  memory cap and one CPU, and receives no production environment or volumes.
- Current `backend/app`, `ai_engine`, and this test directory are copied into
  `/test/app`, `/test/ai_engine`, and `/test/postgres` in the runner.

Required runner environment:

```text
AIOPS_ISOLATED_POSTGRES=1
DATABASE_URL=postgresql+psycopg://aiops_test@127.0.0.1:5432/aiops_concurrency_test
ENVIRONMENT=test
SECRET_KEY=test-only-secret-key-not-for-production
PYTHONPATH=/test
PYTHONDONTWRITEBYTECODE=1
OPENBLAS_NUM_THREADS=1
OMP_NUM_THREADS=1
```

Runner command, with working directory `/test`:

```text
python -B -m pytest --confcutdir=/test/postgres -p no:cacheprovider -v -s /test/postgres/test_incident_concurrency.py
```

The fixture refuses any other database URL and skips without explicit opt-in.
Network isolation is an infrastructure requirement, not established by the URL
guard alone. Remove only the newly created test containers after verification;
never attach, remove, or reset application volumes.

## Results and interpretation

Phase D2: **14 passed in 8.31 seconds**, Python 3.13.18, PostgreSQL 17.12,
pytest 8.4.0, READ COMMITTED isolation.

- Duplicate acknowledgement races, including incidents without a resource.
- Acknowledgement/resolution races in both lock acquisition orders.
- Detection/resolution races in both acquisition orders, including new incident
  creation after resolution, severity escalation and timestamp deduplication.
- Stale ORM identity maps across independent sessions.
- Resource and incident lock timeouts for lifecycle and anomaly services:
  SQLSTATE `55P03`, rollback, release of earlier resource locks, session reuse.
- Real PostgreSQL NOT NULL failures on audit insertion for acknowledgement,
  resolution and detection, with rollback of incident/anomaly writes.

The race harness pauses the first transaction after acquiring a real row lock,
then uses `pg_blocking_pids` to prove the second connection is blocked before
releasing the first. Events control ordering; short polling only observes the
database lock graph. Duplicate/invalid lifecycle requests produce no extra audit.

## Lock and transaction contract

Lifecycle operations first read an owner-scoped incident resource identifier
without locking, then lock the resource (`FOR UPDATE`), then re-query the
owner-scoped incident (`FOR UPDATE OF incidents`, `populate_existing=True`).
Resource-less incidents acquire only the incident lock. Anomaly persistence
locks the resource before querying and locking the active incident, also with
`populate_existing=True`. Locks are held through commit/rollback.

Lifecycle status, actors, timestamps and audit insert share one commit. Lifecycle
exceptions roll back the session. Detection commits anomalies, incident changes
and its audit together, and rolls back SQLAlchemy errors or a missing resource.
Detection refreshes returned anomalies after commit; a failure in that refresh
would occur after durable writes. Lifecycle services require request-scoped
sessions without unrelated pending writes and an authenticated actor.

## Remaining limits

These are controlled two-session interleavings, not load testing or proof for all
possible schedules. They assume READ COMMITTED and the current immutable resource
association/owner workflow. Future reassignment, deletion or bulk-write paths must
preserve lock order and be tested separately. Role changes during an in-flight
request, network loss during commit, and stronger transaction isolation are not
covered. The tests do not verify API HTTP mappings or frontend behavior.

Lock timeouts are deliberately configured by the test connections; normal
application connections do not yet impose a dedicated lifecycle lock timeout.
