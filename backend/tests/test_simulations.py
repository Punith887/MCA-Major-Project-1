from sqlalchemy import select

from app.models.audit_log import AuditLog
from app.models.incident import Incident, IncidentStatus
from app.models.user import UserRole
from conftest import TestingSessionLocal
from test_incident_api import records, headers


def test_approval_is_required_scoped_audited_and_not_replayable(client, records):
    owner, incident = records[UserRole.ADMIN][0]
    path = f"/api/incidents/{incident}/simulation-plans"
    assert client.post(path).status_code == 401
    other, _ = records[UserRole.DEVOPS_ENGINEER][0]
    assert client.post(path, headers=headers(other)).status_code == 404
    created = client.post(path, headers=headers(owner))
    assert created.status_code == 201
    plan = created.json()
    assert plan["state"] == "pending"
    approve = f"{path}/{plan['id']}/approve"
    assert client.post(approve, json={"approve": False}, headers=headers(owner)).status_code == 422
    result = client.post(approve, json={"approve": True}, headers=headers(owner))
    assert result.status_code == 200
    assert result.json()["simulation_only"] is True
    assert result.json()["state"] == "simulated"
    assert client.post(approve, json={"approve": True}, headers=headers(owner)).status_code == 409
    with TestingSessionLocal() as db:
        assert db.get(Incident, incident).status == IncidentStatus.OPEN
        assert len(db.scalars(select(AuditLog).where(AuditLog.action == "simulation_approved")).all()) == 1
    assert client.get(path, headers=headers(owner)).json()[0]["state"] == "simulated"


def test_viewer_cannot_propose_or_approve(client, records):
    owner, incident = records[UserRole.VIEWER][0]
    path = f"/api/incidents/{incident}/simulation-plans"
    assert client.post(path, headers=headers(owner)).status_code == 403
    assert client.post(path + "/1/approve", json={"approve": True}, headers=headers(owner)).status_code == 403


def test_changed_incident_invalidates_plan(client, records):
    owner, incident = records[UserRole.ADMIN][0]
    path = f"/api/incidents/{incident}/simulation-plans"
    plan = client.post(path, headers=headers(owner)).json()
    client.post(f"/api/incidents/{incident}/resolve", headers=headers(owner))
    assert client.post(f"{path}/{plan['id']}/approve", json={"approve": True}, headers=headers(owner)).status_code == 409
    assert client.post(path, headers=headers(owner)).status_code == 409


def test_expired_plan_rejected(client, records):
    owner, incident = records[UserRole.ADMIN][0]
    path = f"/api/incidents/{incident}/simulation-plans"
    plan = client.post(path, headers=headers(owner)).json()
    with TestingSessionLocal() as db:
        row = db.get(AuditLog, plan["id"])
        row.details = {**row.details, "expires_at": "2000-01-01T00:00:00+00:00"}
        db.commit()
    assert client.post(f"{path}/{plan['id']}/approve", json={"approve": True}, headers=headers(owner)).status_code == 409
