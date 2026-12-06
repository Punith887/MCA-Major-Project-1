"""Private demo bridge regressions; synthetic credentials and mocked I/O only."""
from types import SimpleNamespace
from uuid import UUID

import httpx
import pytest
from fastapi import HTTPException

from app.api.routes import demonstration_mode as routes
from app.core.config import get_settings
from app.models.user import UserRole
from app.services.demonstration_fault import demo_request
from test_demonstration_mode import role
from test_http_detection import setup
from test_api import register, login


@pytest.fixture
def bridge(client, setup, monkeypatch):
    source, headers, resource, manual = setup
    settings = get_settings()
    monkeypatch.setattr(settings, "minishop_demo_enabled", True)
    monkeypatch.setattr(settings, "minishop_demo_resource_id", UUID(resource["id"]))
    calls = []
    def request(config, action):
        calls.append(action)
        return {"http_status": 200} if action == "probe" else {"armed": action == "activate", "expires_in_seconds": 60 if action == "activate" else 0}
    monkeypatch.setattr(routes, "demo_request", request)
    monkeypatch.setattr(routes, "health_check", lambda: True)
    return source, headers, resource, manual, calls


def test_authorization_and_disabled_default(client, bridge, monkeypatch):
    _, headers, resource, _, calls = bridge
    path = f'/api/monitoring/resources/{resource["id"]}/demonstration-fault'
    assert client.post(path, json={"action": "activate"}).status_code == 401
    assert client.post(path, headers=headers, json={"action": "activate"}).status_code == 403
    role(UserRole.ADMIN)
    monkeypatch.setattr(get_settings(), "minishop_demo_enabled", False)
    assert client.post(path, headers=headers, json={"action": "activate"}).status_code == 409
    assert calls == []
    assert client.post(path, headers=headers, json={"action": "stop"}).status_code == 200
    assert calls == ["stop"]


def test_foreign_owner_cannot_control_bound_resource(client, bridge):
    _, _, resource, _, calls = bridge
    register(client, email="foreign@example.com")
    role(UserRole.ADMIN, "foreign@example.com")
    headers = {"Authorization": "Bearer " + login(client, email="foreign@example.com").json()["access_token"]}
    path = f'/api/monitoring/resources/{resource["id"]}/demonstration-fault'
    assert client.post(path, headers=headers, json={"action": "stop"}).status_code == 404
    assert calls == []


def test_baseline_mode_runtime_and_emergency_guards(client, bridge, monkeypatch):
    source, headers, resource, manual, calls = bridge
    role(UserRole.DEVOPS_ENGINEER)
    path = f'/api/monitoring/resources/{resource["id"]}/demonstration-fault'
    monkeypatch.setattr(routes, "mode_status", lambda *args: {"configuration_conflict": False, "effective_state": "paused"})
    assert client.post(path, headers=headers, json={"action": "activate"}).status_code == 409
    assert client.post(manual, headers=headers).status_code == 200
    assert client.post(path, headers=headers, json={"action": "activate"}).status_code == 200
    monkeypatch.setattr(get_settings(), "remediation_emergency_disabled", True)
    assert client.post(path, headers=headers, json={"action": "probe"}).status_code == 409
    source.sample["container_id"] = "b" * 64
    assert client.post(path, headers=headers, json={"action": "verify"}).status_code == 409
    assert client.post(path, headers=headers, json={"action": "stop"}).status_code == 200
    assert calls == ["activate", "stop"]


def test_recovery_needs_confirmed_stop_health_and_new_scrape(client, bridge, monkeypatch):
    source, headers, resource, _, _ = bridge
    role(UserRole.ADMIN)
    path = f'/api/monitoring/resources/{resource["id"]}/demonstration-fault'
    assert not client.post(path, headers=headers, json={"action": "verify"}).json()["recovery_verified"]
    assert client.post(path, headers=headers, json={"action": "stop"}).status_code == 200
    assert not client.post(path, headers=headers, json={"action": "verify"}).json()["recovery_verified"]
    source.sample["sample_time"] = routes.time.time() + 1
    result = client.post(path, headers=headers, json={"action": "verify"}).json()
    assert result["recovery_verified"] and not result["restart_available"]
    monkeypatch.setattr(routes, "health_check", lambda: False)
    assert not client.post(path, headers=headers, json={"action": "verify"}).json()["recovery_verified"]
    monkeypatch.setattr(routes, "health_check", lambda: True)
    assert client.post(path, headers=headers, json={"action": "probe"}).status_code == 200
    assert not client.post(path, headers=headers, json={"action": "verify"}).json()["recovery_verified"]


def test_fixed_private_client_and_sanitized_failures(tmp_path):
    key = tmp_path / "demo-secret"
    key.write_bytes(b"test-only-private-secret-32-characters")
    settings = SimpleNamespace(minishop_demo_secret_file=str(key))
    def failure(request):
        assert str(request.url) == "http://minishop-demo/demo/probe"
        assert request.headers["authorization"].startswith("Bearer ")
        return httpx.Response(500, json={"simulated": True, "status": "controlled_failure"})
    assert demo_request(settings, "probe", transport=httpx.MockTransport(failure)) == {"http_status": 500}
    with pytest.raises(HTTPException) as error:
        demo_request(settings, "status", transport=httpx.MockTransport(
            lambda req: httpx.Response(401, text="private credential details")))
    assert error.value.status_code == 503
    assert "credential details" not in error.value.detail
