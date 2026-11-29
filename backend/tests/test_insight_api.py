"""Full-app route regressions; use the lightweight insights suite on small hosts."""
import json
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from app.api.routes import incidents as routes
from app.core.config import Settings
from app.models.anomaly import Anomaly
from app.models.audit_log import AuditLog
from app.models.incident import Incident
from app.models.infrastructure_resource import InfrastructureResource
from app.models.user import User, UserRole
from app.services import explanation_service as service
from conftest import TestingSessionLocal
from test_incident_api import records, headers


@pytest.fixture
def configured(monkeypatch):
    config = Settings(_env_file=None, environment="test", insight_provider="gemini",
                      gemini_api_key="fake-test-key", gemini_model="test-model",
                      local_explanation_model="")
    monkeypatch.setattr(routes, "get_settings", lambda: config)
    monkeypatch.setattr(service, "_insight_gate", service.InsightGate())
    return config


def add_evidence(incident_id):
    with TestingSessionLocal() as db:
        incident = db.get(Incident, incident_id)
        resource = InfrastructureResource(project_id=incident.project_id,
                                          resource_name="private.internal", resource_type="host")
        db.add(resource)
        db.flush()
        db.add(Anomaly(resource_id=resource.id, incident_id=incident_id,
                       detected_at=datetime.now(timezone.utc), anomaly_score=0.2,
                       detected_features={"cpu_cores": 2, "secret": "never-send"}))
        db.commit()


def test_auth_ownership_uuid_and_inactive_user(client, records, configured, monkeypatch):
    async def forbidden(*args):
        pytest.fail("Unauthorized requests must not reach Gemini")
    monkeypatch.setattr(service, "generate_gemini", forbidden)
    user, incident = records[UserRole.VIEWER][0]
    other, _ = records[UserRole.ADMIN][0]
    path = f"/api/incidents/{incident}/insights"
    assert client.post(path).status_code == 401
    assert client.post(path, headers={"Authorization": "Bearer invalid"}).status_code == 401
    assert client.post(path, headers=headers(other)).status_code == 404
    assert client.post(f"/api/incidents/{uuid4()}/insights", headers=headers(user)).status_code == 404
    assert client.post("/api/incidents/invalid/insights", headers=headers(user)).status_code == 422
    with TestingSessionLocal() as db:
        db.get(User, user).is_active = False
        db.commit()
    assert client.post(path, headers=headers(user)).status_code == 401


@pytest.mark.parametrize("role", list(UserRole))
def test_post_is_manual_read_only_and_get_never_calls_gemini(client, records, configured, monkeypatch, role):
    user, incident = records[role][0]
    add_evidence(incident)
    calls = []
    async def fake(evidence, config):
        calls.append(evidence)
        assert "never-send" not in json.dumps(evidence)
        assert "private.internal" not in json.dumps(evidence)
        return json.dumps({"summary": "Review CPU measurements.", "evidence_refs": ["E1"],
                           "observations": [{"text": "CPU is 2 cores.", "evidence_refs": ["E1"]}],
                           "uncertainties": ["Root cause is unknown."],
                           "suggested_checks": ["Review workload context."]})
    monkeypatch.setattr(service, "generate_gemini", fake)
    auth = headers(user)
    before = client.get("/api/incidents", headers=auth).json()
    legacy = client.get(f"/api/incidents/{incident}/explanation", headers=auth)
    assert legacy.status_code == 200
    assert legacy.json()["mode"] == "deterministic"
    assert calls == []
    assert client.get(f"/api/incidents/{incident}/insights", headers=auth).status_code == 405
    response = client.post(f"/api/incidents/{incident}/insights", headers=auth)
    assert response.status_code == 200
    assert response.json()["provider"] == "gemini"
    assert response.json()["advisory_only"] is True
    assert len(calls) == 1
    assert client.get("/api/incidents", headers=auth).json() == before
    with TestingSessionLocal() as db:
        assert db.query(AuditLog).count() == 0


def test_default_post_has_compatible_deterministic_summary(client, records, monkeypatch):
    monkeypatch.setattr(routes, "get_settings", lambda: Settings(_env_file=None, environment="test"))
    user, incident = records[UserRole.VIEWER][0]
    auth = headers(user)
    legacy = client.get(f"/api/incidents/{incident}/explanation", headers=auth).json()
    response = client.post(f"/api/incidents/{incident}/insights", headers=auth)
    assert response.status_code == 200
    result = response.json()
    assert result["provider"] == "deterministic"
    assert result["summary"] == legacy["summary"]
    assert result["evidence"] == []


def test_invalid_provider_output_returns_safe_200_fallback(client, records, configured, monkeypatch):
    user, incident = records[UserRole.VIEWER][0]
    add_evidence(incident)
    async def fake(*args):
        return '{"summary": "password=private"}'
    monkeypatch.setattr(service, "generate_gemini", fake)
    response = client.post(f"/api/incidents/{incident}/insights", headers=headers(user))
    assert response.status_code == 200
    assert response.json()["provider"] == "deterministic"
    assert response.json()["fallback_reason"] == "invalid_response"
    assert "private" not in response.text
