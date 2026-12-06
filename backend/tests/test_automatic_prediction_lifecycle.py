"""Isolated preference and worker lifecycle regressions; no real telemetry."""
from contextlib import contextmanager
from unittest.mock import patch
from uuid import UUID

import pytest
from sqlalchemy import select, func

from app.core.config import get_settings
from app.models import AuditLog, InfrastructureResource, User
from app.models.user import UserRole
from app.services.automatic_prediction import AutomaticPredictor, CONFIG, FAILURE, preferences
from conftest import TestingSessionLocal, test_engine
from test_http_detection import setup as http_setup
from test_api import register, login


@pytest.fixture
def setup(http_setup, monkeypatch):
    source, headers, resource, _ = http_setup
    with TestingSessionLocal() as db:
        db.scalar(select(User)).role = UserRole.DEVOPS_ENGINEER
        db.commit()
    settings = get_settings()
    monkeypatch.setattr(settings, "predictive_monitor_enabled", True)
    monkeypatch.setattr(settings, "predictive_monitor_resource_id", UUID(resource["id"]))
    source.close = lambda: None
    return source, headers, resource, settings


def audit_count():
    with TestingSessionLocal() as db:
        return db.scalar(select(func.count()).select_from(AuditLog))


def test_predictive_disable_does_not_require_worker_or_telemetry(client, setup, monkeypatch):
    source, headers, resource, settings = setup
    path = "/api/predictions/automatic/config"
    assert client.post(path, headers=headers, json={"enabled": True}).status_code == 200
    monkeypatch.setattr(settings, "predictive_monitor_enabled", False)
    with patch.object(source, "query_container_metrics", side_effect=AssertionError("No telemetry on disable")):
        result = client.post(path, headers=headers, json={"enabled": False, "resource_id": resource["id"]})
    assert result.status_code == 200
    assert result.json()["enabled"] is False
    assert result.json()["status"] == "pause_unverified"


def test_predictive_resource_switch_retains_history_and_allows_explicit_cleanup(client, setup, monkeypatch):
    source, headers, old, settings = setup
    path = "/api/predictions/automatic/config"
    client.post(path, headers=headers, json={"enabled": True, "resource_id": old["id"]})
    with TestingSessionLocal() as db:
        new = InfrastructureResource(project_id=UUID(old["project_id"]), resource_name="minishop:" + "b" * 64,
                                     resource_type="docker_container", prometheus_job="docker-containers")
        db.add(new)
        db.commit()
        new_id = new.id
    monkeypatch.setattr(settings, "predictive_monitor_resource_id", new_id)
    status = client.get("/api/predictions/automatic/status", headers=headers).json()
    assert status["enabled"] is False
    assert status["retired_preferences"] == [{"resource_id": old["id"], "resource_name": old["resource_name"]}]
    before = audit_count()
    assert client.post(path, headers=headers, json={"enabled": True, "resource_id": old["id"]}).status_code == 409
    assert audit_count() == before
    with patch.object(source, "query_container_metrics", side_effect=AssertionError("No telemetry on cleanup")):
        assert client.post(path, headers=headers, json={"enabled": False, "resource_id": old["id"]}).status_code == 200
    assert audit_count() == before + 1
    assert client.get("/api/predictions/automatic/status", headers=headers).json()["retired_preferences"] == []
    with TestingSessionLocal() as db:
        owner = db.scalar(select(User))
        assert preferences(db, new_id, owner.id)["enabled"] is False
        assert db.get(InfrastructureResource, UUID(old["id"])).resource_name == old["resource_name"]


def test_predictive_enable_stale_runtime_rejected_without_writes(client, setup):
    source, headers, resource, _ = setup
    before = audit_count()
    with patch.object(source, "query_container_metrics", return_value=[{"service": "minishop", "container_id": "b" * 64}]):
        result = client.post("/api/predictions/automatic/config", headers=headers,
                             json={"enabled": True, "resource_id": resource["id"]})
    assert result.status_code == 409
    assert audit_count() == before


def test_retired_cleanup_preserves_roles_and_ownership(client, setup):
    _, _, resource, _ = setup
    register(client, email="other@example.com")
    headers = {"Authorization": "Bearer " + login(client, email="other@example.com").json()["access_token"]}
    payload = {"enabled": False, "resource_id": resource["id"]}
    path = "/api/predictions/automatic/config"
    assert client.post(path, headers=headers, json=payload).status_code == 403
    with TestingSessionLocal() as db:
        db.scalar(select(User).where(User.email == "other@example.com")).role = UserRole.ADMIN
        db.commit()
    before = audit_count()
    assert client.post(path, headers=headers, json=payload).status_code == 404
    assert audit_count() == before


@contextmanager
def granted():
    yield True


def test_predictive_worker_skips_retired_runtime_without_repeated_failures(client, setup):
    source, headers, resource, settings = setup
    client.post("/api/predictions/automatic/config", headers=headers, json={"enabled": True})
    now = [1000.]
    def worker():
        return AutomaticPredictor(test_engine, TestingSessionLocal, lambda: source, settings,
                                  lease=granted, clock=lambda: now[0])
    detector = worker()
    with patch.object(source, "query_container_metrics", return_value=[{"service": "minishop", "container_id": "b" * 64}]), \
         patch("app.services.automatic_prediction.predict_minishop_metrics", side_effect=AssertionError("Retired resource forecast")):
        detector.tick()
        now[0] += settings.predictive_monitor_interval_seconds
        detector.tick()
        worker().tick()
    with TestingSessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == FAILURE)) == 1


def test_predictive_switch_during_forecast_discards_result(client, setup, monkeypatch):
    source, headers, resource, settings = setup
    client.post("/api/predictions/automatic/config", headers=headers, json={"enabled": True})
    before = audit_count()
    def changed(_):
        monkeypatch.setattr(settings, "predictive_monitor_resource_id", None)
        return {"container_id": "a" * 64}
    worker = AutomaticPredictor(test_engine, TestingSessionLocal, lambda: source, settings,
                                lease=granted, clock=lambda: 1000.)
    with patch("app.services.automatic_prediction.predict_minishop_metrics", side_effect=changed), \
         patch("app.services.automatic_prediction.persist_predictive_alerts", side_effect=AssertionError("Stale forecast persisted")):
        worker.tick()
    assert audit_count() == before


def test_predictive_enable_unavailable_telemetry_fails_closed(client, setup):
    source, headers, resource, _ = setup
    before = audit_count()
    with patch.object(source, "query_container_metrics", return_value=[]):
        result = client.post("/api/predictions/automatic/config", headers=headers,
                             json={"enabled": True, "resource_id": resource["id"]})
    assert result.status_code == 503
    assert audit_count() == before


def test_predictive_disable_during_forecast_discards_result(client, setup):
    source, headers, resource, settings = setup
    path = "/api/predictions/automatic/config"
    client.post(path, headers=headers, json={"enabled": True})
    before = audit_count()
    def disabled(_):
        response = client.post(path, headers=headers, json={"enabled": False, "resource_id": resource["id"]})
        assert response.status_code == 200
        return {"container_id": "a" * 64}
    worker = AutomaticPredictor(test_engine, TestingSessionLocal, lambda: source, settings,
                                lease=granted, clock=lambda: 1000.)
    with patch("app.services.automatic_prediction.predict_minishop_metrics", side_effect=disabled), \
         patch("app.services.automatic_prediction.persist_predictive_alerts", side_effect=AssertionError("Disabled forecast persisted")):
        worker.tick()
    assert audit_count() == before + 1  # Only the explicit disable configuration.
