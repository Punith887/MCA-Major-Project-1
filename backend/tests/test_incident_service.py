import pytest
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import event, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import SQLAlchemyError

from app.models.audit_log import AuditLog
from app.models.incident import Incident, IncidentSeverity
from app.models.infrastructure_resource import InfrastructureResource
from app.models.project import Project
from app.models.user import User, UserRole
from conftest import TestingSessionLocal, test_engine

from app.models.incident import IncidentStatus
from app.services.incident_service import (
    InvalidIncidentTransitionError,
    validate_incident_transition,
    acknowledge_incident,
    resolve_incident,
    IncidentNotFoundError,
    IncidentPermissionError,
)


@pytest.mark.parametrize(
    ("current_status", "requested_status"),
    [
        (IncidentStatus.OPEN, IncidentStatus.ACKNOWLEDGED),
        (IncidentStatus.OPEN, IncidentStatus.RESOLVED),
        (IncidentStatus.ACKNOWLEDGED, IncidentStatus.RESOLVED),
    ],
)
def test_validate_incident_transition_allows_supported_transitions(
    current_status,
    requested_status,
):
    validate_incident_transition(current_status, requested_status)


@pytest.mark.parametrize(
    ("current_status", "requested_status"),
    [
        (IncidentStatus.OPEN, IncidentStatus.OPEN),
        (IncidentStatus.ACKNOWLEDGED, IncidentStatus.OPEN),
        (IncidentStatus.ACKNOWLEDGED, IncidentStatus.ACKNOWLEDGED),
        (IncidentStatus.RESOLVED, IncidentStatus.OPEN),
        (IncidentStatus.RESOLVED, IncidentStatus.ACKNOWLEDGED),
        (IncidentStatus.RESOLVED, IncidentStatus.RESOLVED),
    ],
)
def test_validate_incident_transition_rejects_unsupported_transitions(
    current_status,
    requested_status,
):
    with pytest.raises(InvalidIncidentTransitionError):
        validate_incident_transition(current_status, requested_status)


@pytest.fixture
def incident_data(client):
    with TestingSessionLocal() as db:
        actor = User(full_name="Owner", email="owner@example.com", hashed_password="test", role=UserRole.ADMIN)
        other = User(full_name="Other", email="other@example.com", hashed_password="test", role=UserRole.ADMIN)
        project = Project(name="Lifecycle test", owner=actor)
        resource = InfrastructureResource(project=project, resource_name="backend", resource_type="prometheus_job")
        incident = Incident(project=project, resource=resource, title="Test incident", severity=IncidentSeverity.HIGH,
                            updated_at=datetime(2020, 1, 1, tzinfo=timezone.utc))
        db.add_all([actor, other, incident])
        db.commit()
        return actor.id, other.id, incident.id


@pytest.mark.parametrize("role", [UserRole.ADMIN, UserRole.DEVOPS_ENGINEER])
@pytest.mark.parametrize("initial,operation,target", [
    (IncidentStatus.OPEN, acknowledge_incident, IncidentStatus.ACKNOWLEDGED),
    (IncidentStatus.OPEN, resolve_incident, IncidentStatus.RESOLVED),
    (IncidentStatus.ACKNOWLEDGED, resolve_incident, IncidentStatus.RESOLVED),
])
def test_lifecycle_persists_actor_timestamps_and_audit(incident_data, role, initial, operation, target):
    actor_id, _, incident_id = incident_data
    with TestingSessionLocal() as db:
        actor = db.get(User, actor_id)
        actor.role = role
        incident = db.get(Incident, incident_id)
        incident.status = initial
        old_ack = datetime(2021, 1, 1, tzinfo=timezone.utc)
        if initial == IncidentStatus.ACKNOWLEDGED:
            incident.acknowledged_at = old_ack
            incident.acknowledged_by_id = actor_id
        db.commit()
        operation(db, incident_id, actor)
    with TestingSessionLocal() as db:
        incident = db.get(Incident, incident_id)
        audit = db.scalars(select(AuditLog)).one()
        assert incident.status == target
        assert incident.updated_at.year >= 2026
        timestamp = incident.acknowledged_at if target == IncidentStatus.ACKNOWLEDGED else incident.resolved_at
        recorded_actor = incident.acknowledged_by_id if target == IncidentStatus.ACKNOWLEDGED else incident.resolved_by_id
        assert recorded_actor == actor_id
        assert timestamp == incident.updated_at == audit.created_at
        assert audit.user_id == actor_id
        assert audit.resource_id == str(incident_id)
        assert audit.action == "incident_" + target.value
        assert audit.details == {"incident_id": str(incident_id), "resource_id": str(incident.resource_id),
                                 "previous_status": initial.value, "new_status": target.value}
        if initial == IncidentStatus.ACKNOWLEDGED:
            assert incident.acknowledged_at.replace(tzinfo=timezone.utc) == old_ack
            assert incident.acknowledged_by_id == actor_id
        elif target == IncidentStatus.RESOLVED:
            assert incident.acknowledged_at is None and incident.acknowledged_by_id is None


@pytest.mark.parametrize("operation", [acknowledge_incident, resolve_incident])
def test_missing_and_foreign_incidents_are_indistinguishable(incident_data, operation):
    actor_id, other_id, incident_id = incident_data
    with TestingSessionLocal() as db:
        for identity, target in [(other_id, incident_id), (actor_id, uuid4())]:
            with pytest.raises(IncidentNotFoundError, match="^Incident not found.$"):
                operation(db, target, db.get(User, identity))
        assert db.get(Incident, incident_id).status == IncidentStatus.OPEN
        assert db.query(AuditLog).count() == 0


@pytest.mark.parametrize("operation", [acknowledge_incident, resolve_incident])
@pytest.mark.parametrize("inactive", [False, True])
def test_viewer_or_inactive_actor_cannot_mutate(incident_data, operation, inactive):
    actor_id, _, incident_id = incident_data
    with TestingSessionLocal() as db:
        actor = db.get(User, actor_id)
        actor.role = UserRole.ADMIN if inactive else UserRole.VIEWER
        actor.is_active = not inactive
        db.commit()
        with pytest.raises(IncidentPermissionError):
            operation(db, incident_id, actor)
        assert db.get(Incident, incident_id).status == IncidentStatus.OPEN
        assert db.query(AuditLog).count() == 0


@pytest.mark.parametrize("operation", [acknowledge_incident, resolve_incident])
def test_duplicate_requests_do_not_add_audits(incident_data, operation):
    actor_id, _, incident_id = incident_data
    with TestingSessionLocal() as db:
        actor = db.get(User, actor_id)
        first = operation(db, incident_id, actor)
        timestamp = first.updated_at
        with pytest.raises(InvalidIncidentTransitionError):
            operation(db, incident_id, actor)
        assert db.query(AuditLog).count() == 1
        assert db.get(Incident, incident_id).updated_at.replace(tzinfo=timezone.utc) == timestamp


def test_stale_session_cannot_acknowledge_resolved_incident(incident_data):
    actor_id, _, incident_id = incident_data
    with TestingSessionLocal() as stale, TestingSessionLocal() as current:
        cached = stale.get(Incident, incident_id)
        resolve_incident(current, incident_id, current.get(User, actor_id))
        assert cached.status == IncidentStatus.OPEN
        with pytest.raises(InvalidIncidentTransitionError):
            acknowledge_incident(stale, incident_id, stale.get(User, actor_id))
        assert stale.get(Incident, incident_id).status == IncidentStatus.RESOLVED
        assert stale.query(AuditLog).count() == 1


@pytest.mark.parametrize("failed_statement", ["INSERT INTO audit_logs", "UPDATE incidents"])
def test_write_failure_rolls_back_incident_and_audit(incident_data, failed_statement):
    actor_id, _, incident_id = incident_data
    def fail(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith(failed_statement):
            raise SQLAlchemyError("Injected write failure")
    with TestingSessionLocal() as db:
        event.listen(test_engine, "before_cursor_execute", fail)
        try:
            with pytest.raises(SQLAlchemyError, match="Injected"):
                acknowledge_incident(db, incident_id, db.get(User, actor_id))
        finally:
            event.remove(test_engine, "before_cursor_execute", fail)
        incident = db.get(Incident, incident_id)
        assert incident.status == IncidentStatus.OPEN
        assert incident.acknowledged_at is None and incident.acknowledged_by_id is None
        assert incident.updated_at.year == 2020
        assert db.query(AuditLog).count() == 0
        # Session remains usable after rollback.
        acknowledge_incident(db, incident_id, db.get(User, actor_id))


def test_resource_then_incident_lock_order_and_legacy_incident(incident_data):
    actor_id, _, incident_id = incident_data
    statements = []
    def observe(state):
        if state.is_select:
            statements.append(str(state.statement.compile(dialect=postgresql.dialect())))
    with TestingSessionLocal() as db:
        event.listen(db, "do_orm_execute", observe)
        acknowledge_incident(db, incident_id, db.get(User, actor_id))
        locks = [s for s in statements if "FOR UPDATE" in s]
        assert len(locks) == 2
        assert "FROM infrastructure_resources" in locks[0]
        assert "FOR UPDATE OF incidents" in locks[1]
        incident = db.get(Incident, incident_id)
        incident.resource_id = None
        db.commit()
        statements.clear()
        resolve_incident(db, incident_id, db.get(User, actor_id))
        locks = [s for s in statements if "FOR UPDATE" in s]
        assert len(locks) == 1 and "FOR UPDATE OF incidents" in locks[0]


def test_detection_with_cached_incident_preserves_lifecycle_and_escalation(incident_data):
    from ai_engine.anomaly_detector import ScoredObservation
    from app.services.anomaly_service import persist_anomalies

    actor_id, _, incident_id = incident_data
    with TestingSessionLocal() as detection, TestingSessionLocal() as lifecycle:
        cached = detection.get(Incident, incident_id)
        resource = detection.get(InfrastructureResource, cached.resource_id)
        actor = lifecycle.get(User, actor_id)
        acknowledge_incident(lifecycle, incident_id, actor)
        sample = ScoredObservation(
            timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
            features={"cpu_cores": 3.0}, anomaly_score=0.5, is_anomaly=True,
        )
        anomalies, created = persist_anomalies(detection, actor_id, resource, [sample])
        assert created == 0 and anomalies[0].incident_id == incident_id
        assert cached.status == IncidentStatus.ACKNOWLEDGED
        assert cached.acknowledged_by_id == actor_id
        assert cached.severity == IncidentSeverity.CRITICAL
        resolved = resolve_incident(lifecycle, incident_id, actor)
        assert resolved.severity == IncidentSeverity.CRITICAL
        next_sample = ScoredObservation(
            timestamp=datetime(2026, 1, 2, tzinfo=timezone.utc),
            features={"cpu_cores": 3.0}, anomaly_score=0.5, is_anomaly=True,
        )
        anomalies, created = persist_anomalies(detection, actor_id, resource, [next_sample])
        assert created == 1 and anomalies[0].incident_id != incident_id
        repeated, created = persist_anomalies(detection, actor_id, resource, [next_sample])
        assert repeated == [] and created == 0
        detection.refresh(cached)
        assert cached.status == IncidentStatus.RESOLVED
        assert cached.resolved_by_id == actor_id
