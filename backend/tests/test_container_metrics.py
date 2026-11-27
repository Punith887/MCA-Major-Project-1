"""Synthetic Prometheus responses; no live Docker or database access."""
from copy import deepcopy
from unittest.mock import patch

import httpx
import pytest

from app.api.dependencies import get_prometheus_client
from app.main import app
from app.services.prometheus_service import PrometheusClient, PrometheusError
from test_api import register, login


SERVICES = ("backend", "frontend", "postgres", "prometheus", "grafana", "minishop")


def rows(services=SERVICES[:5]):
    result = []
    for index, service in enumerate(services):
        for field, value in {
            "cpu_percent": 150, "memory_usage_bytes": 2048,
            "memory_working_set_bytes": 1024, "memory_limit_bytes": 4096,
            "running": 1, "collection_success": 1, "sample_timestamp_seconds": 995,
        }.items():
            result.append({"metric": {
                "__name__": "aiops_container_" + field, "service": service,
                "id": str(index) * 64, "job": "docker-containers",
                "project": "mca-major-project-1",
            }, "value": [1000, str(value)]})
    return result


def prometheus(samples, health="up"):
    def handler(request):
        assert request.method == "GET"
        if request.url.path == "/api/v1/targets":
            data = {"activeTargets": [{"labels": {"job": "docker-containers"}, "health": health}]}
        else:
            assert request.url.path == "/api/v1/query"
            assert 'project="mca-major-project-1"' in request.url.params["query"]
            data = {"resultType": "vector", "result": samples}
        return httpx.Response(200, json={"status": "success", "data": data})
    return PrometheusClient("http://prometheus.test", transport=httpx.MockTransport(handler))


def test_preserves_identities_units_multicore_cpu_and_warmup():
    samples = rows()[1:]  # Backend CPU is warming up, not zero.
    source = prometheus(samples)
    try:
        with patch("app.services.prometheus_service.time.time", return_value=1000):
            result = source.query_container_metrics()
        assert len(result) == 5
        assert result[0]["cpu_percent"] is None
        assert result[1]["cpu_percent"] == 150
        assert result[0]["memory_usage_bytes"] == 2048
        assert len({row["container_id"] for row in result}) == 5
    finally:
        source.close()


@pytest.mark.parametrize("case", ["stale", "future", "failed", "stopped", "nan", "negative", "missing", "duplicate", "foreign", "replacement", "bad_shape", "old_scrape", "working_set"])
def test_rejects_unusable_snapshots(case):
    samples = rows()
    if case == "stale": samples[6]["value"][1] = "900"
    if case == "future": samples[6]["value"][1] = "1001"
    if case == "failed": samples[5]["value"][1] = "0"
    if case == "stopped": samples[4]["value"][1] = "0"
    if case == "nan": samples[0]["value"][1] = "NaN"
    if case == "negative": samples[1]["value"][1] = "-1"
    if case == "missing": samples = samples[7:]
    if case == "duplicate": samples.append(deepcopy(samples[0]))
    if case == "foreign": samples[0]["metric"]["project"] = "unrelated"
    if case == "replacement":
        extra = deepcopy(samples[:7])
        for row in extra: row["metric"]["id"] = "f" * 64
        samples.extend(extra)
    if case == "bad_shape": samples[0]["value"] = None
    if case == "old_scrape": samples[0]["value"][0] = 900
    if case == "working_set": samples[2]["value"][1] = "3000"
    source = prometheus(samples)
    try:
        with patch("app.services.prometheus_service.time.time", return_value=1000):
            with pytest.raises(PrometheusError):
                source.query_container_metrics()
    finally:
        source.close()


def test_target_down():
    source = prometheus([], health="down")
    try:
        with pytest.raises(PrometheusError): source.query_container_metrics()
    finally:
        source.close()


def test_minishop_is_optional_but_identity_and_freshness_are_validated():
    for services, expected in [(SERVICES[:5], 5), (SERVICES, 6)]:
        source = prometheus(rows(services))
        try:
            with patch("app.services.prometheus_service.time.time", return_value=1000):
                result = source.query_container_metrics()
            assert len(result) == expected
            assert {row["service"] for row in result} == set(services)
            if "minishop" in services:
                sample = next(row for row in result if row["service"] == "minishop")
                assert sample["container_id"] == "5" * 64
                assert sample["sampled_at"].timestamp() == 995
        finally:
            source.close()


def test_stopped_or_incomplete_minishop_does_not_break_core_services():
    samples = rows()
    samples = [row for row in samples if row["metric"]["service"] != "minishop"
               or row["metric"]["__name__"] in {
                   "aiops_container_running", "aiops_container_collection_success"}]
    for row in samples:
        if row["metric"]["service"] == "minishop":
            row["value"][1] = "0"
    source = prometheus(samples)
    try:
        with patch("app.services.prometheus_service.time.time", return_value=1000):
            result = source.query_container_metrics()
        assert {row["service"] for row in result} == set(SERVICES[:5])
    finally:
        source.close()


@pytest.mark.parametrize("offset, accepted", [(0.0004, True), (0.01, False)])
def test_evaluation_timestamp_rounding(offset, accepted):
    samples = rows()
    for row in samples:
        row["value"][0] = 1000 + offset
    source = prometheus(samples)
    try:
        with patch("app.services.prometheus_service.time.time", return_value=1000):
            if accepted:
                assert len(source.query_container_metrics()) == 5
            else:
                with pytest.raises(PrometheusError):
                    source.query_container_metrics()
    finally:
        source.close()


def test_authenticated_api_and_unavailable_response(client):
    source = prometheus(rows())
    app.dependency_overrides[get_prometheus_client] = lambda: source
    try:
        assert client.get("/api/monitoring/container-metrics").status_code == 401
        register(client)
        token = login(client).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        with patch("app.services.prometheus_service.time.time", return_value=1000):
            response = client.get("/api/monitoring/container-metrics", headers=headers)
        assert response.status_code == 200
        assert len(response.json()["samples"]) == 5
        assert response.json()["samples"][0]["cpu_percent"] == 150
        # Fixture source timestamps are stale relative to actual time.
        response = client.get("/api/monitoring/container-metrics", headers=headers)
        assert response.status_code == 503
        assert response.json()["detail"] == "Fresh container metrics are unavailable."
    finally:
        source.close()
