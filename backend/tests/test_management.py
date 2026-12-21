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
    assert client.get("/api/deployments").json()[0]["diagnostic"] == "Health response does not match the requested version"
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


def test_salon_approval(client, workspace, monkeypatch):
    project, users = workspace
    entry = dict(name="Aapka Salon", service="salon", repository="https://github.com/example/aapkasaloon",
                 commit="a"*40, image="ghcr.io/example/aapkasaloon@sha256:"+"b"*64,
                 validation="c"*64, profile="isolated-http-v1")
    token = {"X-Release-Token": "x"*40}
    for k, v in dict(RELEASE_PROJECT=str(project.id), RELEASE_TOKEN="x"*40,
                     RELEASE_HEALTH_URL="https://example.invalid/health", RELEASE_DEPLOY="enabled",
                     RELEASE_CATALOG=json.dumps([entry])).items():
        monkeypatch.setenv(k, v)
    base = "/api/management/"
    key = client.get(base+"integration").json()["catalog"][0]["key"]
    path = base+"catalog/"+key
    assert client.post(path+"/deploy").status_code == 403
    assert client.post(path+"/register").json()["registered"]
    assert client.get("/api/deployments").json() == []
    monkeypatch.setattr(ops, "stopped", lambda *_: True)
    assert client.post(path+"/deploy").status_code == 403
    monkeypatch.setattr(ops, "stopped", lambda *_: False)
    assert client.post(path+"/deploy").json()["status"] == "queued"
    assert client.post(path+"/deploy").status_code == 409
    job = client.post(base+"ci/claim", headers=token).json()
    assert job["candidate"] == entry and job["status"] == "running"
    body = dict(id=str(uuid4()), version=key, status="deployed")
    assert client.post(base+"ci", headers=token, json=body).status_code == 403
    body["id"] = job["id"]
    auth = base+"ci/"+job["id"]+"/authorize?version="+key
    assert client.post(base+"ci", headers=token, json=body).status_code == 403
    monkeypatch.setattr(ops, "stopped", lambda *_: True)
    assert client.post(auth, headers=token).status_code == 403
    monkeypatch.setattr(ops, "stopped", lambda *_: False)
    assert client.post(auth, headers=token).status_code == 200
    assert client.post(auth, headers=token).status_code == 409
    monkeypatch.setattr(ops, "probe", lambda _: {"version": entry["commit"], "service": entry["service"]})
    assert client.post(base+"ci", headers=token, json=body).json()["status"] == "verified"
    assert client.get("/api/deployments").json()[0]["version"] == key
    monkeypatch.setenv("RELEASE_CATALOG", json.dumps([dict(entry, command="bad")]))
    assert client.get(base+"integration").status_code == 503
    app.dependency_overrides[get_current_user] = lambda: users[0]
    assert client.get("/api/deployments").json() == []
    assert client.get(base+"integration").json()["project"] is None
    assert client.post(path+"/register").status_code in (403, 404)


@pytest.mark.skipif(not __import__("os").getenv("SALON_TEST_RUNTIME"), reason="isolated GCP only")
def test_isolated_salon(client, workspace, monkeypatch):
    import os
    from app.monitor_apps import collect
    project, users = workspace
    runtime = os.environ["SALON_TEST_RUNTIME"]
    binding = dict(project=str(project.id), service="aapka-salon-api", runtime=runtime,
                   health="http://salon:8012/api/health", hostname_version=os.environ["SALON_TEST_VERSION"])
    monkeypatch.setenv("DOCKER_MONITORS", json.dumps([binding]))
    path = "/api/management/applications"
    assert client.post(f"{path}/{project.id}/aapka-salon-api/{runtime}").json()["status"] == "healthy"
    with TestingSessionLocal() as db:
        collect(db)
    assert client.get(path).json()[0]["status"] == "healthy"
    # Record the real isolated container as a legacy staging CI report in the test database only.
    monkeypatch.setenv("RELEASE_PROJECT", str(project.id))
    monkeypatch.setenv("RELEASE_TOKEN", "x"*40)
    monkeypatch.setenv("RELEASE_HEALTH_URL", binding["health"])
    release = dict(id=str(uuid4()), version=binding["hostname_version"], status="deployed")
    response = client.post("/api/management/ci", json=release, headers={"X-Release-Token":"x"*40})
    assert response.json()["status"] == "verified"
    assert client.get("/api/deployments").json()[0]["version"] == binding["hostname_version"]
    assert client.get("/api/monitoring/resources").json()[0]["resource_type"] == "docker_health"
    app.dependency_overrides[get_current_user] = lambda: users[0]
    assert client.get(path).json() == []
    assert client.get("/api/deployments").json() == []
    assert client.get("/api/monitoring/resources").json() == []


def test_settings_persistence_and_scope(client, workspace):
    project, users = workspace
    url = "/api/management/projects/" + str(project.id)
    body = dict(name="new", description="saved", expected_name="test", expected_description=None)
    assert client.put(url, json={**body, "name": " "}).status_code == 422
    assert client.put(url, json=body).status_code == 200
    assert client.put(url, json=body).status_code == 409
    audit = "/api/management/audit?project=" + str(project.id)
    assert client.get(audit).json()[0]["project_id"] == str(project.id)
    profile = dict(full_name=" New Name ", expected=users[1].full_name)
    assert client.put("/api/management/profile", json=profile).status_code == 200
    with TestingSessionLocal() as db:
        assert db.get(Project, project.id).description == "saved"
        assert db.get(User, users[1].id).full_name == "New Name"
    app.dependency_overrides[get_current_user] = lambda: users[2]
    assert client.put(url, json=body).status_code == 403
    assert client.get(audit).json() == []
    app.dependency_overrides[get_current_user] = lambda: users[0]
    assert client.put(url, json=body).status_code == 404
