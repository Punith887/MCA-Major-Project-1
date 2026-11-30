"""On-demand infrastructure utilization forecasting."""

from datetime import datetime, timezone

from ai_engine.predictive_engine import (
    InsufficientDataError,
    forecast_metric,
)
from ai_engine.predictive_alerts import evaluate_predictive_alerts
from ai_engine.recommendation_engine import generate_recommendations
from app.services.prometheus_service import PrometheusClient


def predict_host_metrics(
    prometheus: PrometheusClient, *, provider: str = "windows-exporter",
) -> dict:
    """Generate CPU and memory forecasts from historical metrics."""

    observations = prometheus.query_host_metrics(
        provider,
        lookback_minutes=60,
        step_seconds=60,
    )

    now = datetime.now(timezone.utc)
    timestamps = [sample.timestamp for sample in observations]

    cpu = forecast_with_context("cpu",
        timestamps,
        [sample.cpu_percent for sample in observations],
        now=now,
    )

    memory = forecast_with_context("memory",
        timestamps,
        [sample.memory_percent for sample in observations],
        now=now,
    )

    alerts = evaluate_predictive_alerts(
        {"cpu": cpu, "memory": memory},
        resource="host",
    )

    return {
        "source": provider,
        "generated_at": now.isoformat(),
        "lookback_minutes": 60,
        "step_seconds": 60,
        "cpu": cpu,
        "memory": memory,
        "alerts": alerts,
        "recommendations": generate_recommendations(alerts),
        "limitations": [
            "Forecasts are estimates, not guaranteed future values.",
            "Historical validation is used for model selection.",
            "Forecast horizons have not been independently validated.",
            "Risk levels are based on configured utilization thresholds.",
            "Historical trend may differ from the selected forecast model.",
        ],
    }


def predict_minishop_metrics(prometheus: PrometheusClient) -> dict:
    """Generate on-demand MiniShop utilization forecasts."""
    import math
    from app.services.prometheus_service import PrometheusError

    cpu_capacity = 0.5
    memory_capacity = 268435456

    current = next(
        (row for row in prometheus.query_container_metrics()
         if row["service"] == "minishop"),
        None,
    )

    if current is None:
        raise PrometheusError("MiniShop metrics unavailable.")

    identity = current["container_id"]

    if current["memory_limit_bytes"] != memory_capacity:
        raise PrometheusError("Unexpected MiniShop memory limit.")

    observations = prometheus.query_container_history(
        "minishop:" + identity,
        lookback_minutes=60,
    )

    selector = (
        '{job="docker-containers",project="mca-major-project-1",'
        f'service="minishop",id="{identity}"}}'
    )

    for operation in ("min_over_time", "max_over_time"):
        payload = prometheus._get_json("/api/v1/query", {
            "query": (
                f"{operation}(aiops_container_memory_limit_bytes"
                f"{selector}[60m])"
            ),
        })

        try:
            data = payload["data"]
            if data["resultType"] != "vector":
                raise ValueError("Unexpected result type.")

            rows = data["result"]
            if not isinstance(rows, list) or len(rows) != 1:
                raise ValueError("Missing or ambiguous memory history.")

            labels = rows[0]["metric"]
            expected = {
                "job": "docker-containers",
                "project": "mca-major-project-1",
                "service": "minishop",
                "id": identity,
            }

            if any(labels.get(k) != v for k, v in expected.items()):
                raise ValueError("Container identity mismatch.")

            limit = float(rows[0]["value"][1])

            if not math.isfinite(limit) or limit != memory_capacity:
                raise ValueError("Invalid historical memory limit.")

        except (KeyError, TypeError, ValueError, IndexError, AttributeError) as exc:
            raise PrometheusError("Invalid MiniShop memory limit history.") from exc

    now = datetime.now(timezone.utc)
    timestamps = [sample.timestamp for sample in observations]

    cpu_values = [
        sample.features["cpu_cores"] / cpu_capacity * 100
        for sample in observations
    ]

    memory_values = [
        sample.features["memory_bytes"] / memory_capacity * 100
        for sample in observations
    ]

    if any(
        not math.isfinite(value) or not 0 <= value <= 100
        for value in cpu_values + memory_values
    ):
        raise PrometheusError("Container utilization outside supported range.")

    cpu = forecast_with_context("cpu",timestamps, cpu_values, now=now)
    memory = forecast_with_context("memory",timestamps, memory_values, now=now)

    latest = next(
        (row for row in prometheus.query_container_metrics()
         if row["service"] == "minishop"),
        None,
    )

    if (
        latest is None
        or latest["container_id"] != identity
        or latest["memory_limit_bytes"] != memory_capacity
    ):
        raise PrometheusError("MiniShop runtime changed during forecasting.")

    alerts = evaluate_predictive_alerts(
        {"cpu": cpu, "memory": memory},
        resource="minishop",
    )

    return {
        "source": "minishop",
        "container_id": identity,
        "generated_at": now.isoformat(),
        "lookback_minutes": 60,
        "step_seconds": 60,
        "cpu_capacity_cores": cpu_capacity,
        "memory_limit_bytes": memory_capacity,
        "cpu": cpu,
        "memory": memory,
        "alerts": alerts,
        "recommendations": generate_recommendations(alerts),
        "limitations": [
            "CPU capacity of 0.5 cores is assumed constant.",
            "Historical CPU quota telemetry is unavailable.",
            "Memory utilization uses working-set memory.",
            "Forecasts are estimates, not guaranteed future values.",
            "Forecast horizons have not been independently validated.",
            "Risk levels use configured utilization thresholds.",
        ],
    }


def forecast_with_context(metric, timestamps, values, *, now):
    """Identify the metric responsible for a forecast failure."""
    try:
        return forecast_metric(timestamps, values, now=now)
    except InsufficientDataError as exc:
        exc.metric = metric
        raise


