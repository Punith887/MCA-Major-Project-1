import json
from uuid import uuid4

import pytest

from app.api.dependencies import get_current_user
from app.api.routes import management as ops
from app.main import app
from app.models import User, Project, RemediationControl
from app.models.user import UserRole
from conftest import TestingSessionLocal


@pytest.fixture
def workspace(client):
    with TestingSessionLocal() as db:
        users = [User(full_name=role.value, role=role, email=role.value+"@example.org",
                      hashed_password="unused") for role in UserRole]
        db.add_all(users)
        db.flush()
        project = Project(name="test", owner_id=users[1].id)
        db.add(project)
        db.commit()
    app.dependency_overrides[get_current_user] = lambda: users[1]
    return project, users


def test_staging(client, workspace, monkeypatch):
    project, users = workspace
    token = {"X-Release-Token": "x"*40}
    for k, v in dict(RELEASE_PROJECT=str(project.id), RELEASE_TOKEN="x"*40,
                     RELEASE_HEALTH_URL="https://example.invalid/health", RELEASE_ROLLBACK="enabled").items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(ops, "probe", lambda _: {"version": "one"})
    url = "/api/management/ci"
    def report(version):
        body = dict(id=str(uuid4()), version=version, status="deployed")
        assert client.post(url, json=body).status_code == 403
        return client.post(url, json=body, headers=token).json()
    first = report("one")
    second = report("two")
    assert first["status"] == "verified" and second["status"] == "unverified"
    path = "/api/management/releases/"+first["id"]+"/rollback?expected="+second["id"]
    with TestingSessionLocal() as db:
        db.add(RemediationControl(project_id=project.id, disabled=True))
        db.commit()
    assert client.post(path).status_code == 403
    with TestingSessionLocal() as db:
        db.get(RemediationControl, project.id).disabled = False
        db.commit()
    assert client.post(path).json()["status"] == "queued"
    assert client.post(path).status_code == 409
    job = client.post(url+"/claim", headers=token).json()
    assert job["version"] == "one" and job["status"] == "rolling_back"
    assert client.post(url+"/claim", headers=token).json() is None
    result = client.post(url, headers=token, json=dict(id=job["id"], version="one", status="deployed"))
    assert result.json()["status"] == "verified"
    assert len(client.get("/api/management/audit?action=ci_report").json()) == 3
    app.dependency_overrides[get_current_user] = lambda: users[2]
    assert client.get("/api/deployments").json() == []
    assert client.get("/api/management/audit").json() == []
    assert client.post(path).status_code == 403


def test_monitor(client, workspace, monkeypatch):
    project, users = workspace
    runtime = "a"*64
    monkeypatch.setenv("DOCKER_MONITORS", json.dumps([dict(project=str(project.id), service="docs",
                          runtime=runtime, health="http://docs:8080/health")]))
    url = f"/api/management/applications/{project.id}/docs/{runtime}"
    monkeypatch.setattr(ops, "probe", lambda _: {})
    assert client.post(url).status_code == 409
    monkeypatch.setattr(ops, "probe", lambda _: {"container_id":runtime})
    assert client.post(url).json()["status"] == "healthy"
    monkeypatch.setattr(ops, "probe", lambda _: {"container_id":"b"*64})
    assert client.post(url).json()["status"] == "critical"
    assert len(client.get("/api/management/applications").json()) == 1
    assert client.get("/api/monitoring/resources").json()[0]["resource_type"] == "docker_health"
    assert len(client.get("/api/management/audit?q=application&actor=devops").json()) == 3
    assert client.get("/api/management/evidence").json() == []
    path = "/api/management/users/"+str(users[2].id)
    payload = dict(role="devops_engineer", expected="viewer")
    assert client.put(path,json=payload).status_code == 403
    app.dependency_overrides[get_current_user] = lambda: users[0]
    assert client.put(path,json=payload).status_code == 200
    assert client.put(path,json=payload).status_code == 409
    assert client.put(path,json=dict(role="admin",expected="devops_engineer")).status_code == 403
