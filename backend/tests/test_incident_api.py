from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event
from sqlalchemy.exc import OperationalError

from app.core.security import create_access_token
from app.models.audit_log import AuditLog
from app.models.incident import Incident, IncidentSeverity, IncidentStatus
from app.models.project import Project
from app.models.user import User, UserRole
from conftest import TestingSessionLocal, test_engine


@pytest.fixture
def records(client):
    with TestingSessionLocal() as db:
        users = [User(full_name=role.value, email=f"{role.value}@example.com",
                      hashed_password="test-only", role=role) for role in UserRole]
        incidents = []
        for user in users:
            for index in range(2):
                project = Project(name=f"Project {index}", owner=user)
                incident = Incident(project=project, title="Test", severity=IncidentSeverity.HIGH)
                db.add(incident)
                incidents.append((user, incident))
        db.commit()
        return {role: [(user.id, incident.id) for user, incident in incidents if user.role == role]
                for role in UserRole}


def headers(user_id):
    return {"Authorization": "Bearer " + create_access_token(user_id)}


def utc_instant(value):
    """Normalize lifecycle timestamps written by the UTC-aware service fixture."""
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def normalize_incident_timestamps(record):
    normalized = dict(record)
    for field in ("resolved_at", "acknowledged_at", "updated_at"):
        if normalized[field] is not None:
            normalized[field] = utc_instant(normalized[field])
    return normalized


@pytest.mark.parametrize("action", ["acknowledge", "resolve"])
@pytest.mark.parametrize("token", [None, "invalid"])
def test_authentication_required(client, action, token):
    response = client.post(f"/api/incidents/{uuid4()}/{action}",
                           headers={} if token is None else {"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


@pytest.mark.parametrize("action", ["acknowledge", "resolve"])
def test_viewer_denied_without_existence_disclosure(client, records, action):
    user_id, incident_id = records[UserRole.VIEWER][0]
    for target in [incident_id, records[UserRole.ADMIN][0][1], uuid4()]:
        response = client.post(f"/api/incidents/{target}/{action}", headers=headers(user_id))
        assert response.status_code == 403
    with TestingSessionLocal() as db:
        assert db.query(AuditLog).count() == 0


@pytest.mark.parametrize("role", [UserRole.ADMIN, UserRole.DEVOPS_ENGINEER])
@pytest.mark.parametrize("action", ["acknowledge", "resolve"])
def test_other_owner_and_missing_are_identical(client, records, role, action):
    user_id, _ = records[role][0]
    responses = [client.post(f"/api/incidents/{target}/{action}", headers=headers(user_id))
                 for target in [records[UserRole.VIEWER][0][1], uuid4()]]
    assert [r.status_code for r in responses] == [404, 404]
    assert responses[0].json() == responses[1].json() == {"detail": "Incident not found."}
    with TestingSessionLocal() as db:
        assert db.query(AuditLog).count() == 0


@pytest.mark.parametrize("role", [UserRole.ADMIN, UserRole.DEVOPS_ENGINEER])
@pytest.mark.parametrize("ack_first", [False, True])
def test_success_persistence_audits_and_list_scope(client, records, role, ack_first):
    user_id, incident_id = records[role][1]  # A second owned project is also permitted.
    auth = headers(user_id)
    ack = None
    if ack_first:
        response = client.post(f"/api/incidents/{incident_id}/acknowledge", headers=auth)
        assert response.status_code == 200
        ack = response.json()
        assert ack["status"] == "acknowledged"
        assert ack["acknowledged_by_id"] == str(user_id)
        assert ack["acknowledged_at"] == ack["updated_at"]
        assert ack["resolved_at"] is None and ack["resolved_by_id"] is None
    response = client.post(f"/api/incidents/{incident_id}/resolve", headers=auth)
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "resolved" and result["resolved_by_id"] == str(user_id)
    assert result["resolved_at"] == result["updated_at"]
    assert result["resource_id"] is None
    if ack:
        assert utc_instant(result["acknowledged_at"]) == utc_instant(ack["acknowledged_at"])
    else:
        assert result["acknowledged_at"] is None
    with TestingSessionLocal() as db:
        incident = db.get(Incident, incident_id)
        assert incident.status == IncidentStatus.RESOLVED
        assert incident.resolved_by_id == user_id
        assert incident.resolved_at == datetime.fromisoformat(result["resolved_at"]).replace(tzinfo=None)
        entries = db.query(AuditLog).order_by(AuditLog.id).all()
        assert [e.action for e in entries] == (["incident_acknowledged", "incident_resolved"] if ack_first else ["incident_resolved"])
        assert all(e.user_id == user_id and e.resource_id == str(incident_id) for e in entries)
        assert entries[-1].details["previous_status"] == ("acknowledged" if ack_first else "open")
        assert entries[-1].details["new_status"] == "resolved"
    listed = client.get("/api/incidents", headers=auth)
    assert listed.status_code == 200
    assert {r["id"] for r in listed.json()} == {str(i) for _, i in records[role]}
    listed_incident = next(r for r in listed.json() if r["id"] == str(incident_id))
    assert normalize_incident_timestamps(listed_incident) == normalize_incident_timestamps(result)


@pytest.mark.parametrize("first,second", [("acknowledge", "acknowledge"), ("resolve", "resolve"), ("resolve", "acknowledge")])
def test_duplicate_or_invalid_has_no_extra_audit(client, records, first, second):
    user_id, incident_id = records[UserRole.ADMIN][0]
    auth = headers(user_id)
    initial = client.post(f"/api/incidents/{incident_id}/{first}", headers=auth)
    assert initial.status_code == 200
    response = client.post(f"/api/incidents/{incident_id}/{second}", headers=auth)
    assert response.status_code == 409
    with TestingSessionLocal() as db:
        assert db.query(AuditLog).count() == 1
        assert db.get(Incident, incident_id).status.value == initial.json()["status"]


@pytest.mark.parametrize("action", ["acknowledge", "resolve"])
@pytest.mark.parametrize("sqlstate,expected", [("55P03", 503), ("XX000", 500)])
def test_database_errors_are_safe_and_atomic(client, records, action, sqlstate, expected):
    user_id, incident_id = records[UserRole.ADMIN][0]
    class DriverError(Exception):
        pass
    driver = DriverError("sensitive internal database details")
    driver.sqlstate = sqlstate
    def fail(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("UPDATE incidents") or statement.startswith("INSERT INTO audit_logs"):
            raise OperationalError("private SQL", {"secret": "hidden"}, driver)
    event.listen(test_engine, "before_cursor_execute", fail)
    try:
        response = client.post(f"/api/incidents/{incident_id}/{action}", headers=headers(user_id))
    finally:
        event.remove(test_engine, "before_cursor_execute", fail)
    assert response.status_code == expected
    expected_detail = ("Incident is temporarily unavailable. Please try again." if expected == 503
                       else "Incident update could not be completed.")
    assert response.json() == {"detail": expected_detail}
    with TestingSessionLocal() as db:
        assert db.get(Incident, incident_id).status == IncidentStatus.OPEN
        assert db.query(AuditLog).count() == 0


@pytest.mark.parametrize("action", ["acknowledge", "resolve"])
def test_uuid_validation_and_inactive_user(client, records, action):
    user_id, incident_id = records[UserRole.ADMIN][0]
    auth = headers(user_id)
    assert client.post(f"/api/incidents/not-a-uuid/{action}", headers=auth).status_code == 422
    with TestingSessionLocal() as db:
        db.get(User, user_id).is_active = False
        db.commit()
    assert client.post(f"/api/incidents/{incident_id}/{action}", headers=auth).status_code == 401


def test_viewer_still_reads_only_owned_incidents(client, records):
    user_id, _ = records[UserRole.VIEWER][0]
    response = client.get("/api/incidents", headers=headers(user_id))
    assert response.status_code == 200
    assert {UUID(r["id"]) for r in response.json()} == {i for _, i in records[UserRole.VIEWER]}
