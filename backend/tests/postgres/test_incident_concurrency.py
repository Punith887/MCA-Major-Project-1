"""Opt-in tests for a dedicated network-isolated PostgreSQL cluster only.

Run with --confcutdir=backend/tests/postgres to exclude the SQLite conftest.
Requires AIOPS_ISOLATED_POSTGRES=1 and the exact disposable DATABASE_URL below.
Never point these tests at an application database. No migrations are executed.
"""
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Event
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import sessionmaker

from app.database.base import Base
from app.models import Anomaly, AuditLog, Incident, InfrastructureResource, Project, User
from app.models.incident import IncidentSeverity, IncidentStatus
from app.models.user import UserRole
from app.services.incident_service import (
    acknowledge_incident, resolve_incident, InvalidIncidentTransitionError,
)
from app.services.anomaly_service import persist_anomalies
from ai_engine.anomaly_detector import ScoredObservation


@pytest.fixture(scope="module")
def sessions():
    if os.environ.get("AIOPS_ISOLATED_POSTGRES") != "1":
        pytest.skip("Requires explicitly isolated PostgreSQL")
    assert os.environ["DATABASE_URL"] == "postgresql+psycopg://aiops_test@127.0.0.1:5432/aiops_concurrency_test"
    engine = create_engine(os.environ["DATABASE_URL"], pool_size=5, max_overflow=0,
                           connect_args={"options": "-c statement_timeout=10000 -c lock_timeout=5000"})
    with engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT current_database()").scalar_one() == "aiops_concurrency_test"
        assert conn.exec_driver_sql("SHOW transaction_isolation").scalar_one() == "read committed"
        print("PostgreSQL:", conn.exec_driver_sql("SHOW server_version").scalar_one())
    Base.metadata.create_all(engine)
    yield sessionmaker(engine, autoflush=False, expire_on_commit=False)
    engine.dispose()


@pytest.fixture
def record(sessions):
    with sessions() as db:
        actor = User(full_name="Concurrency owner", email=f"{uuid4()}@example.test",
                     hashed_password="test-only", role=UserRole.ADMIN)
        project = Project(name="Isolated concurrency test", owner=actor)
        resource = InfrastructureResource(project=project, resource_name="test", resource_type="prometheus_job")
        incident = Incident(project=project, resource=resource, title="Test", severity=IncidentSeverity.LOW)
        db.add(incident)
        db.commit()
        return actor.id, resource.id, incident.id


def operate(db, record, operation):
    actor_id, resource_id, incident_id = record
    if operation == "detect":
        sample = ScoredObservation(datetime(2026, 1, 1, tzinfo=timezone.utc),
                                   {"cpu_cores": 3.0}, 0.5, True)
        return persist_anomalies(db, actor_id, db.get(InfrastructureResource, resource_id), [sample])[1]
    function = acknowledge_incident if operation == "ack" else resolve_incident
    try:
        function(db, incident_id, db.get(User, actor_id))
        return "ok"
    except InvalidIncidentTransitionError:
        return "invalid"


def audits(db, record):
    return db.scalars(select(AuditLog).where(AuditLog.user_id == record[0]).order_by(AuditLog.id)).all()


def race(sessions, record, first, second):
    """Hold the first real row lock until PostgreSQL proves the rival is blocked."""
    held, release, second_ready = Event(), Event(), Event()
    second_pid = []
    def winner():
        with sessions() as db:
            conn = db.connection()
            def pause(conn, cursor, sql, parameters, context, many):
                if "FOR UPDATE" in sql and not held.is_set():
                    held.set()
                    assert release.wait(8), "Controller failed to release lock"
            event.listen(conn, "after_cursor_execute", pause)
            return operate(db, record, first)
    def rival():
        with sessions() as db:
            second_pid.append(db.scalar(text("SELECT pg_backend_pid()")))
            second_ready.set()
            return operate(db, record, second)
    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(winner)
        try:
            assert held.wait(5), "First operation did not acquire row lock"
            b = pool.submit(rival)
            assert second_ready.wait(3)
            deadline = time.monotonic() + 3
            blocked = False
            with sessions.kw["bind"].connect().execution_options(isolation_level="AUTOCOMMIT") as observer:
                while time.monotonic() < deadline:
                    blocked = observer.execute(text("SELECT cardinality(pg_blocking_pids(:pid)) > 0"),
                                               {"pid": second_pid[0]}).scalar_one()
                    if blocked:
                        break
                    time.sleep(0.02)
            assert blocked, "No real PostgreSQL lock contention observed"
        finally:
            release.set()
        return a.result(timeout=5), b.result(timeout=5)


@pytest.mark.parametrize("legacy", [False, True])
def test_concurrent_acknowledgements(sessions, record, legacy):
    if legacy:
        with sessions() as db:
            db.get(Incident, record[2]).resource_id = None
            db.commit()
    assert race(sessions, record, "ack", "ack") == ("ok", "invalid")
    with sessions() as db:
        incident = db.get(Incident, record[2])
        entries = audits(db, record)
        assert incident.status == IncidentStatus.ACKNOWLEDGED
        assert incident.acknowledged_by_id == record[0]
        assert incident.acknowledged_at == incident.updated_at == entries[0].created_at
        assert len(entries) == 1 and entries[0].action == "incident_acknowledged"
        assert entries[0].details["previous_status"] == "open"


@pytest.mark.parametrize("first,second,expected", [("ack", "resolve", ("ok", "ok")),
                                                    ("resolve", "ack", ("ok", "invalid"))])
def test_acknowledge_resolution_race(sessions, record, first, second, expected):
    assert race(sessions, record, first, second) == expected
    with sessions() as db:
        incident = db.get(Incident, record[2])
        entries = audits(db, record)
        assert incident.status == IncidentStatus.RESOLVED
        assert incident.resolved_by_id == record[0]
        assert incident.resolved_at == incident.updated_at
        assert [e.action for e in entries] == (["incident_acknowledged", "incident_resolved"] if first == "ack" else ["incident_resolved"])
        assert entries[-1].details["previous_status"] == ("acknowledged" if first == "ack" else "open")
        assert entries[-1].details["new_status"] == "resolved"
        assert operate(db, record, "resolve") == "invalid"
        assert len(audits(db, record)) == len(entries)


@pytest.mark.parametrize("first,second", [("detect", "resolve"), ("resolve", "detect")])
def test_detection_resolution_race(sessions, record, first, second):
    result = race(sessions, record, first, second)
    assert result == ((0, "ok") if first == "detect" else ("ok", 1))
    with sessions() as db:
        original = db.get(Incident, record[2])
        anomaly = db.scalars(select(Anomaly).where(Anomaly.resource_id == record[1])).one()
        assert original.status == IncidentStatus.RESOLVED
        assert (anomaly.incident_id == original.id) == (first == "detect")
        linked = db.get(Incident, anomaly.incident_id)
        assert linked.severity == IncidentSeverity.CRITICAL
        if first == "resolve":
            assert linked.status == IncidentStatus.OPEN
        entries = audits(db, record)
        assert sorted(e.action for e in entries) == ["anomaly_detection_completed", "incident_resolved"]
        assert operate(db, record, "detect") == 0
        assert len(db.scalars(select(Anomaly).where(Anomaly.resource_id == record[1])).all()) == 1


def test_stale_identity_maps(sessions, record):
    with sessions() as stale, sessions() as fresh:
        cached = stale.get(Incident, record[2])
        assert operate(fresh, record, "ack") == "ok"
        assert cached.status == IncidentStatus.OPEN
        assert operate(stale, record, "detect") == 0
        assert cached.status == IncidentStatus.ACKNOWLEDGED
        assert cached.severity == IncidentSeverity.CRITICAL
        assert operate(fresh, record, "resolve") == "ok"
        assert operate(stale, record, "ack") == "invalid"
        assert stale.get(Incident, record[2]).status == IncidentStatus.RESOLVED
        assert len(audits(stale, record)) == 3


@pytest.mark.parametrize("lock_table", ["resource", "incident"])
@pytest.mark.parametrize("operation", ["ack", "detect"])
def test_lock_timeout_rolls_back_and_releases_locks(sessions, record, lock_table, operation):
    with sessions() as blocker, sessions() as victim:
        model, identity = (InfrastructureResource, record[1]) if lock_table == "resource" else (Incident, record[2])
        blocker.scalar(select(model).where(model.id == identity).with_for_update())
        victim.execute(text("SET LOCAL lock_timeout = '150ms'"))
        with pytest.raises(OperationalError) as exc:
            operate(victim, record, operation)
        assert exc.value.orig.sqlstate == "55P03"
        assert not victim.in_transaction()
        with sessions() as check:
            assert check.get(Incident, record[2]).status == IncidentStatus.OPEN
            assert audits(check, record) == []
            assert check.scalars(select(Anomaly).where(Anomaly.resource_id == record[1])).all() == []
            # If the incident lock timed out, the victim's earlier resource lock must be gone.
            if lock_table == "incident":
                check.scalar(select(InfrastructureResource).where(InfrastructureResource.id == record[1]).with_for_update(nowait=True))
        blocker.rollback()
        assert operate(victim, record, operation) == ("ok" if operation == "ack" else 0)


@pytest.mark.parametrize("operation", ["ack", "resolve", "detect"])
def test_database_audit_failure_rolls_back_all_writes(sessions, record, operation):
    def violate_not_null(mapper, connection, audit):
        audit.action = None
    event.listen(AuditLog, "before_insert", violate_not_null)
    try:
        with sessions() as db:
            with pytest.raises(IntegrityError):
                operate(db, record, operation)
            assert not db.in_transaction()
    finally:
        event.remove(AuditLog, "before_insert", violate_not_null)
    with sessions() as db:
        incident = db.get(Incident, record[2])
        assert incident.status == IncidentStatus.OPEN
        assert incident.acknowledged_at is None and incident.resolved_at is None
        assert incident.severity == IncidentSeverity.LOW
        assert audits(db, record) == []
        assert db.scalars(select(Anomaly).where(Anomaly.resource_id == record[1])).all() == []


@pytest.mark.parametrize("action", ["acknowledge", "resolve"])
def test_api_real_lock_timeout_is_safe_503(sessions, record, action):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.routes.incidents import router
    from app.core.security import create_access_token
    from app.database.connection import get_db

    application = FastAPI()
    application.include_router(router, prefix="/api")
    def isolated_db():
        with sessions() as db:
            yield db
    application.dependency_overrides[get_db] = isolated_db
    with sessions() as blocker:
        blocker.scalar(select(Incident).where(Incident.id == record[2]).with_for_update())
        with TestClient(application) as client:
            response = client.post(f"/api/incidents/{record[2]}/{action}",
                                   headers={"Authorization": "Bearer " + create_access_token(record[0])})
        assert response.status_code == 503
        assert response.json() == {"detail": "Incident is temporarily unavailable. Please try again."}
        with sessions() as check:
            assert check.get(Incident, record[2]).status == IncidentStatus.OPEN
            assert audits(check, record) == []
            check.scalar(select(InfrastructureResource).where(InfrastructureResource.id == record[1]).with_for_update(nowait=True))
        blocker.rollback()
