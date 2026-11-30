"""Provider compatibility using mocked Prometheus; no Docker or live services."""
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.api.dependencies import get_current_user, get_prometheus_client
from app.core.config import Settings, get_settings
from app.main import app
from app.services.prometheus_service import (
    HostMetricObservation, PrometheusClient, PrometheusMetricsMissingError,
    PrometheusTargetUnavailableError,
)


@pytest.mark.parametrize("health,values,error", [
    ("up", [[1000, "30"], [1060, "NaN"], [1120, "101"]], None),
    ("down", [], PrometheusTargetUnavailableError),
    ("up", [], PrometheusMetricsMissingError),
    ("up", [[1000, "NaN"], [1060, "-1"]], PrometheusMetricsMissingError),
])
def test_node_queries_and_invalid_samples(health, values, error):
    queries = []

    def handler(request):
        if request.url.path == "/api/v1/targets":
            data = {"activeTargets": [{"labels": {"job": "node-exporter"}, "health": health}]}
        else:
            queries.append(request.url.params["query"])
            data = {"result": [{"values": values}]}
        return httpx.Response(200, json={"status": "success", "data": data})

    source = PrometheusClient("http://test", transport=httpx.MockTransport(handler))
    try:
        if error:
            with pytest.raises(error, match="Linux|Node Exporter"):
                source.query_host_metrics("node-exporter")
        else:
            samples = source.query_host_metrics("node-exporter")
            assert len(samples) == 1
            assert samples[0].cpu_percent == samples[0].memory_percent == 30
            assert queries == [
                '100 * (1 - avg by (instance) (rate(node_cpu_seconds_total{job="node-exporter",mode="idle"}[5m])))',
                '100 * (1 - node_memory_MemAvailable_bytes{job="node-exporter"} / node_memory_MemTotal_bytes{job="node-exporter"})',
            ]
    finally:
        source.close()


@pytest.mark.parametrize("provider", ["windows-exporter", "node-exporter"])
def test_monitoring_and_predictions_use_configured_provider(client, provider):
    class Source:
        def query_host_metrics(self, job, *, lookback_minutes, step_seconds):
            assert job == provider
            now = datetime.now(timezone.utc)
            return [HostMetricObservation(now - timedelta(minutes=i), 25, 40)
                    for i in reversed(range(60))]

    app.dependency_overrides[get_current_user] = lambda: object()
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, environment="test", host_metrics_provider=provider,
    )
    app.dependency_overrides[get_prometheus_client] = Source
    metrics = client.get("/api/monitoring/host-metrics")
    assert metrics.status_code == 200
    assert metrics.json()["job"] == provider
    assert len(metrics.json()["samples"]) == 60
    forecast = client.get("/api/predictions/host")
    assert forecast.status_code == 200, forecast.text
    body = forecast.json()
    assert body["source"] == provider
    assert body["cpu"]["current_value"] == 25
    assert body["memory"]["current_value"] == 40
    assert [item["minutes"] for item in body["cpu"]["predictions"]] == [5, 15, 30]


def test_linux_monitoring_failure_is_503(client):
    class Source:
        def query_host_metrics(self, job, **kwargs):
            assert job == "node-exporter"
            raise PrometheusTargetUnavailableError("Node Exporter is not UP.")

    app.dependency_overrides[get_current_user] = lambda: object()
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, environment="test", host_metrics_provider="node-exporter",
    )
    app.dependency_overrides[get_prometheus_client] = Source
    response = client.get("/api/monitoring/host-metrics")
    assert response.status_code == 503
    assert "Node Exporter" in response.json()["detail"]
    assert client.get("/api/predictions/host").status_code == 503
