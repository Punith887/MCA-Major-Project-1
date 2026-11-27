from datetime import datetime, timezone
from unittest.mock import patch

import httpx
import pytest

from ai_engine.anomaly_detector import MetricObservation, detect_anomalies
from app.api.dependencies import get_prometheus_client
from app.main import app
from app.services.prometheus_service import PrometheusClient, PrometheusError
from test_api import register, login
from conftest import TestingSessionLocal
from app.models.user import User, UserRole
from sqlalchemy import select

IDENTITY = "a" * 64
NAME = "backend:" + IDENTITY


@pytest.mark.parametrize("mode", ["valid", "failed", "stale", "foreign", "duplicate"])
def test_history_preserves_identity_units_and_quality(mode):
    def handler(request):
        query = request.url.params["query"]
        assert 'id="' + IDENTITY + '"' in query
        value = 150 if "cpu_percent" in query else 2048
        if "timestamp" in query: value = 995 if mode != "stale" else 900
        if "success" in query: value = 0 if mode == "failed" else 1
        if "running" in query: value = 1
        row = {"metric": {"job": "docker-containers", "project": "mca-major-project-1",
                          "service": "backend", "id": IDENTITY if mode != "foreign" else "b" * 64},
               "values": [[1000, str(value)]]}
        return httpx.Response(200, json={"status": "success", "data": {
            "resultType": "matrix", "result": [row, row] if mode == "duplicate" else [row]}})
    source = PrometheusClient("http://test", transport=httpx.MockTransport(handler))
    try:
        with patch.object(source, "query_container_metrics", return_value=[{"service": "backend", "container_id": IDENTITY}]), patch("app.services.prometheus_service.time.time", return_value=1000):
            if mode == "valid":
                result = source.query_container_history(NAME)
                assert result[0].features == {"cpu_cores": 1.5, "memory_bytes": 2048}
                assert result[0].timestamp.timestamp() == 995
            else:
                with pytest.raises(PrometheusError): source.query_container_history(NAME)
    finally: source.close()


def observations():
    return [MetricObservation(datetime.fromtimestamp(1000 + index * 60, timezone.utc),
                             {"cpu_cores": 0.1 + index % 4 * 0.001 if index < 39 else 8,
                              "memory_bytes": 1000000 + index % 3 * 100 if index < 39 else 8e9})
            for index in range(40)]


def test_container_detection_registration_ownership_and_incident_dedup(client):
    class Source:
        def query_container_metrics(self):
            return [{"service": "backend", "container_id": IDENTITY}]

        def query_container_history(self, name, *, lookback_minutes):
            assert name == NAME
            return observations()

    app.dependency_overrides[get_prometheus_client] = lambda: Source()
    register(client)
    headers = {"Authorization": "Bearer " + login(client).json()["access_token"]}
    project = client.post("/api/projects", json={"name": "Container test"}, headers=headers).json()
    payload = {"project_id": project["id"], "service": "backend"}
    assert client.post("/api/monitoring/container-resources", json=payload).status_code == 401
    resource = client.post("/api/monitoring/container-resources", json=payload, headers=headers)
    assert resource.status_code == 201
    assert resource.json()["resource_name"] == NAME
    assert client.post("/api/monitoring/container-resources", json=payload, headers=headers).status_code == 409
    request = {"resource_id": resource.json()["id"]}
    first = client.post("/api/anomalies/detect", json=request, headers=headers)
    assert first.status_code == 200, first.text
    assert first.json()["incidents_created"] == 1
    assert first.json()["anomaly_count"] >= 1
    assert set(first.json()["anomalies"][0]["detected_features"]) == {"cpu_cores", "memory_bytes"}
    second = client.post("/api/anomalies/detect", json=request, headers=headers)
    assert second.json()["anomaly_count"] == 0
    assert second.json()["incidents_created"] == 0
    incident_id = first.json()["anomalies"][0]["incident_id"]
    explanation = client.get(f"/api/incidents/{incident_id}/explanation", headers=headers)
    assert explanation.status_code == 200
    assert explanation.json()["evidence"]
    simulation_path = f"/api/incidents/{incident_id}/simulation-plans"
    assert client.post(simulation_path, headers=headers).status_code == 403
    # Elevation is test fixture setup, never a public role-management endpoint.
    with TestingSessionLocal() as db:
        user = db.scalar(select(User).where(User.email == "student@example.com"))
        user.role = UserRole.ADMIN
        db.commit()
    plan = client.post(simulation_path, headers=headers).json()
    simulated = client.post(f"{simulation_path}/{plan['id']}/approve", json={"approve": True}, headers=headers)
    assert simulated.status_code == 200
    assert simulated.json()["state"] == "simulated"
    resolved = client.post(f"/api/incidents/{incident_id}/resolve", headers=headers)
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"
    register(client, email="other@example.com")
    other = {"Authorization": "Bearer " + login(client, email="other@example.com").json()["access_token"]}
    assert client.post("/api/anomalies/detect", json=request, headers=other).status_code == 404
    assert client.post("/api/monitoring/container-resources", json=payload, headers=other).status_code == 404


def test_minishop_container_resource_registration(client):
    class Source:
        def query_container_metrics(self):
            return [{"service": "minishop", "container_id": IDENTITY}]

    app.dependency_overrides[get_prometheus_client] = lambda: Source()
    register(client)
    headers = {"Authorization": "Bearer " + login(client).json()["access_token"]}
    project = client.post("/api/projects", json={"name": "MiniShop metrics"}, headers=headers).json()
    response = client.post("/api/monitoring/container-resources",
                           json={"project_id": project["id"], "service": "minishop"},
                           headers=headers)
    assert response.status_code == 201
    assert response.json()["resource_name"] == "minishop:" + IDENTITY
    assert response.json()["prometheus_job"] == "docker-containers"


def test_unavailable_minishop_registration_does_not_raise_500(client):
    class Source:
        def query_container_metrics(self):
            return [{"service": "backend", "container_id": IDENTITY}]

    app.dependency_overrides[get_prometheus_client] = lambda: Source()
    register(client)
    headers = {"Authorization": "Bearer " + login(client).json()["access_token"]}
    project = client.post("/api/projects", json={"name": "MiniShop absent"}, headers=headers).json()
    response = client.post("/api/monitoring/container-resources",
                           json={"project_id": project["id"], "service": "minishop"}, headers=headers)
    assert response.status_code == 503


def test_two_feature_detector_reuses_existing_model():
    scored = detect_anomalies(observations(), minimum_samples=30, contamination=0.05,
                              feature_names=("cpu_cores", "memory_bytes"))
    assert scored[-1].is_anomaly
    assert set(scored[-1].features) == {"cpu_cores", "memory_bytes"}


def test_replaced_runtime_is_not_queried():
    source = PrometheusClient("http://test")
    try:
        with patch.object(source, "query_container_metrics", return_value=[{"service": "backend", "container_id": "b" * 64}]):
            with pytest.raises(PrometheusError, match="replaced"):
                source.query_container_history(NAME)
    finally: source.close()


def test_minishop_history_scope_is_supported():
    def handler(request):
        query = request.url.params["query"]
        field = query.split("aiops_container_", 1)[1].split("{", 1)[0]
        values = {
            "cpu_percent": 150, "memory_working_set_bytes": 2048,
            "sample_timestamp_seconds": 1000, "collection_success": 1, "running": 1,
        }
        assert 'service="minishop"' in query and f'id="{IDENTITY}"' in query
        row = {"metric": {"job": "docker-containers", "project": "mca-major-project-1",
                           "service": "minishop", "id": IDENTITY},
               "values": [[1000, str(values[field])]]}
        return httpx.Response(200, json={"status": "success", "data": {"resultType": "matrix", "result": [row]}})

    source = PrometheusClient("http://test", transport=httpx.MockTransport(handler))
    name = "minishop:" + IDENTITY
    try:
        with patch.object(source, "query_container_metrics", return_value=[{"service": "minishop", "container_id": IDENTITY}]), patch("app.services.prometheus_service.time.time", return_value=1000):
            result = source.query_container_history(name)
        assert result[0].features == {"cpu_cores": 1.5, "memory_bytes": 2048}
    finally:
        source.close()


@pytest.mark.parametrize("unavailable,expected", [(False, 422), (True, 503)])
def test_detection_history_failure_does_not_persist_records(client, unavailable, expected):
    from app.models.anomaly import Anomaly
    from app.models.incident import Incident

    class Source:
        def query_container_metrics(self):
            return [{"service": "minishop", "container_id": IDENTITY}]

        def query_container_history(self, name, *, lookback_minutes):
            if unavailable:
                raise PrometheusError("History unavailable")
            return observations()[:5]

    app.dependency_overrides[get_prometheus_client] = lambda: Source()
    register(client)
    headers = {"Authorization": "Bearer " + login(client).json()["access_token"]}
    project = client.post("/api/projects", json={"name": "Insufficient history"}, headers=headers).json()
    resource = client.post("/api/monitoring/container-resources", headers=headers,
                           json={"project_id": project["id"], "service": "minishop"}).json()
    response = client.post("/api/anomalies/detect", headers=headers, json={"resource_id": resource["id"]})
    assert response.status_code == expected
    if not unavailable:
        assert "At least 30" in response.json()["detail"]
    with TestingSessionLocal() as db:
        assert db.query(Anomaly).count() == db.query(Incident).count() == 0
