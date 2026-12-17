from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
import math
import re
import time

import httpx

from ai_engine.anomaly_detector import MetricObservation


class PrometheusError(RuntimeError):
    """Raised when Prometheus cannot supply the requested data."""


class PrometheusTargetUnavailableError(PrometheusError):
    """Raised when a requested Prometheus target is not healthy."""


class PrometheusMetricsMissingError(PrometheusError):
    """Raised when Prometheus has no usable samples for requested metrics."""


@dataclass(frozen=True)
class HostMetricObservation:
    timestamp: datetime
    cpu_percent: float
    memory_percent: float


class PrometheusClient:
    def __init__(
        self,
        base_url: str,
        *,
        timeout_seconds: float = 10.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._client = httpx.Client(
            base_url=self._base_url,
            timeout=timeout_seconds,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def query_minishop_http(self) -> dict[str, object]:
        sample = self.query_minishop_scrape()
        try:
            shop = next(item for item in self.query_container_metrics() if item["service"] == "minishop")
            return {**sample, "container_id": shop["container_id"]}
        except (KeyError, StopIteration) as exc:
            raise PrometheusError("MiniShop identity unavailable.") from exc

    def query_minishop_scrape(self) -> dict[str, object]:
        """One scrape's counter and process identity; never turn missing data into zero."""
        now = time.time()
        selectors = {
            "counter": 'minishop_http_requests_total{job="minishop",instance="minishop:9100",route="demo_probe",method="POST",status="500"}',
            "process_start": 'minishop_process_start_time_seconds{job="minishop",instance="minishop:9100"}',
            "up": 'up{job="minishop",instance="minishop:9100"}',
        }
        values, stamps = {}, []
        try:
            for key, selector in selectors.items():
                data = self._get_json("/api/v1/query", {"query": selector + "[60s]", "time": now})["data"]
                rows = data["result"]
                if data["resultType"] != "matrix" or len(rows) != 1:
                    raise ValueError("Missing or ambiguous HTTP telemetry")
                stamp, raw = rows[0]["values"][-1]
                stamp, value = float(stamp), float(raw)
                if not math.isfinite(value) or value < 0 or not math.isfinite(stamp) or not 0 <= now - stamp <= 45:
                    raise ValueError("Invalid or stale HTTP telemetry")
                values[key] = value
                stamps.append(stamp)
            if len(set(stamps)) != 1 or values["up"] != 1 or not values["counter"].is_integer() or not 0 < values["process_start"] <= stamps[0]:
                raise ValueError("Inconsistent HTTP scrape")
            return {"counter": int(values["counter"]), "process_start": values["process_start"],
                    "sample_time": stamps[0]}
        except (KeyError, IndexError, TypeError, ValueError, StopIteration) as exc:
            raise PrometheusError("Fresh coherent MiniShop HTTP telemetry unavailable.") from exc

    def query_container_metrics(self) -> list[dict[str, object]]:
        """Read a complete, fresh snapshot of the fixed local Compose scope.

        Preserve runtime IDs; never average unrelated containers or fabricate
        zero usage when collection fails. CPU can be absent during warm-up.
        """
        self.require_active_job("docker-containers")
        now = time.time()
        fields = {
            "cpu_percent", "memory_usage_bytes", "memory_working_set_bytes",
            "memory_limit_bytes", "running", "collection_success",
            "sample_timestamp_seconds",
        }
        names = "|".join("aiops_container_" + field for field in sorted(fields))
        payload = self._get_json("/api/v1/query", {
            "query": '{__name__=~"' + names + '",job="docker-containers",'
                     'project="mca-major-project-1"}',
            "time": now,
        })
        data = payload.get("data")
        if not isinstance(data, dict) or data.get("resultType") != "vector":
            raise PrometheusError("Invalid container metrics response.")
        rows = data.get("result")
        if not isinstance(rows, list):
            raise PrometheusError("Invalid container metrics response.")
        required = {"backend", "frontend", "postgres", "prometheus"}
        optional = {"grafana", "minishop"}
        allowed = required | optional
        grouped: dict[tuple[str, str], dict[str, float]] = {}
        for row in rows:
            try:
                labels = row["metric"]
                service, identity = labels["service"], labels["id"]
                field = labels["__name__"].removeprefix("aiops_container_")
                if (labels["job"] != "docker-containers"
                        or labels["project"] != "mca-major-project-1"
                        or service not in allowed
                        or not re.fullmatch(r"[0-9a-f]{64}", identity)
                        or field not in fields):
                    raise ValueError("Unexpected metric identity")
                timestamp, raw_value = row["value"]
                value, timestamp = float(raw_value), float(timestamp)
                if (not math.isfinite(value) or value < 0
                        # Prometheus rounds evaluation timestamps to milliseconds.
                        or not math.isfinite(timestamp) or not -0.001 <= now - timestamp <= 60):
                    raise ValueError("Invalid or stale sample")
                values = grouped.setdefault((service, identity), {})
                if field in values:
                    raise ValueError("Duplicate series")
                values[field] = value
            except (KeyError, TypeError, ValueError, AttributeError) as exc:
                raise PrometheusMetricsMissingError("Invalid container metric sample.") from exc
        result = []
        seen = set()
        for (service, identity), values in sorted(grouped.items()):
            if service in optional and (
                not (fields - {"cpu_percent"}) <= values.keys()
                or values.get("running") != 1
                or values.get("collection_success") != 1
                or not 0 <= now - values.get("sample_timestamp_seconds", 0) <= 60
                or values.get("memory_working_set_bytes", math.inf)
                > values.get("memory_usage_bytes", -1)
            ):
                # Optional services may have stopped or missing collector samples.
                # This must not make the four core services unavailable.
                continue
            if (service in seen or not (fields - {"cpu_percent"}) <= values.keys()
                    or values["running"] != 1 or values["collection_success"] != 1
                    or not 0 <= now - values["sample_timestamp_seconds"] <= 60
                    or values["memory_working_set_bytes"] > values["memory_usage_bytes"]):
                raise PrometheusMetricsMissingError("Container metrics are incomplete or stale.")
            seen.add(service)
            result.append({
                "service": service, "container_id": identity,
                "sampled_at": datetime.fromtimestamp(values["sample_timestamp_seconds"], timezone.utc),
                "cpu_percent": values.get("cpu_percent"),
                "memory_usage_bytes": values["memory_usage_bytes"],
                "memory_working_set_bytes": values["memory_working_set_bytes"],
                "memory_limit_bytes": values["memory_limit_bytes"],
            })
        if not required.issubset(seen):
            raise PrometheusMetricsMissingError("Expected fresh metrics for all four core local services.")
        return result

    def active_jobs(self) -> set[str]:
        payload = self._get_json("/api/v1/targets", {"state": "active"})
        targets = payload.get("data", {}).get("activeTargets", [])
        return {
            target.get("labels", {}).get("job", "")
            for target in targets
            if target.get("health") == "up"
            and target.get("labels", {}).get("job")
        }

    def query_container_history(
        self, resource_name: str, *, lookback_minutes: int = 60,
    ) -> list[MetricObservation]:
        """Bounded history for one runtime; source time is the deduplication key."""
        service, separator, identity = resource_name.partition(":")
        if (not separator or service not in {"backend", "frontend", "postgres", "prometheus", "grafana", "minishop"}
                or not re.fullmatch(r"[0-9a-f]{64}", identity)
                or not 1 <= lookback_minutes <= 1440):
            raise PrometheusError("Invalid container history scope.")
        current = self.query_container_metrics()
        if not any(row["service"] == service and row["container_id"] == identity for row in current):
            raise PrometheusMetricsMissingError("Container was replaced; register the current runtime.")
        now = time.time()
        selector = ('{job="docker-containers",project="mca-major-project-1",'
                    f'service="{service}",id="{identity}"}}')
        fields = ("cpu_percent", "memory_working_set_bytes", "sample_timestamp_seconds",
                  "collection_success", "running")
        values: dict[str, dict[float, float]] = {}
        for field in fields:
            payload = self._get_json("/api/v1/query_range", {
                "query": "aiops_container_" + field + selector,
                "start": now - lookback_minutes * 60, "end": now, "step": "60s",
            })
            data = payload.get("data", {})
            if not isinstance(data, dict) or data.get("resultType") != "matrix":
                raise PrometheusError("Invalid container history response.")
            series = data.get("result")
            if not isinstance(series, list) or len(series) != 1:
                raise PrometheusMetricsMissingError("Missing or ambiguous container history.")
            try:
                labels = series[0]["metric"]
                if any(labels.get(key) != value for key, value in {
                    "job": "docker-containers", "project": "mca-major-project-1",
                    "service": service, "id": identity,
                }.items()):
                    raise ValueError("Identity mismatch")
                samples = series[0]["values"]
                if not isinstance(samples, list) or len(samples) > 1441:
                    raise ValueError("History exceeds bound")
                values[field] = {}
                for stamp, raw in samples:
                    stamp, value = float(stamp), float(raw)
                    if stamp in values[field]:
                        raise ValueError("Duplicate sample")
                    if (math.isfinite(stamp) and math.isfinite(value) and value >= 0
                            and now - lookback_minutes * 60 - 0.001 <= stamp <= now + 0.001):
                        values[field][stamp] = value
            except (TypeError, KeyError, ValueError, AttributeError) as exc:
                raise PrometheusMetricsMissingError("Invalid container history sample.") from exc
        complete = set.intersection(*(set(value) for value in values.values()))
        observations = {}
        for stamp in sorted(complete):
            source_time = values["sample_timestamp_seconds"][stamp]
            if (values["collection_success"][stamp] != 1 or values["running"][stamp] != 1
                    or not 0 <= stamp - source_time <= 60):
                continue
            observations[source_time] = MetricObservation(
                timestamp=datetime.fromtimestamp(source_time, timezone.utc),
                features={"cpu_cores": values["cpu_percent"][stamp] / 100,
                          "memory_bytes": values["memory_working_set_bytes"][stamp]},
            )
        if not observations:
            raise PrometheusMetricsMissingError("No complete successful container history.")
        return [observations[key] for key in sorted(observations)]

    def require_active_job(self, job: str) -> None:
        if job not in self.active_jobs():
            raise PrometheusError(f"Prometheus job '{job}' has no active, healthy target.")

    def query_host_metrics(
        self,
        job: str = "windows-exporter",
        *,
        lookback_minutes: int = 60,
        step_seconds: int = 15,
    ) -> list[HostMetricObservation]:
        if job not in {"windows-exporter", "node-exporter"}:
            raise ValueError("Unsupported host metrics provider")
        platform = "Windows" if job == "windows-exporter" else "Linux"
        exporter = "Windows Exporter" if job == "windows-exporter" else "Node Exporter"
        targets = self._get_json("/api/v1/targets", {"state": "active"})
        active_targets = targets.get("data", {}).get("activeTargets", [])
        job_targets = [
            target
            for target in active_targets
            if target.get("labels", {}).get("job") == job
        ]
        if not job_targets or not any(
            target.get("health") == "up" for target in job_targets
        ):
            raise PrometheusTargetUnavailableError(
                f"{exporter} Prometheus job '{job}' is not UP."
            )

        now = time.time()
        start = now - lookback_minutes * 60
        job_matcher = self._quote_label_value(job)
        expressions = {
            "cpu_percent": (
                "100 * (1 - avg by (instance) "
                "(rate(windows_cpu_time_seconds_total"
                f'{{job="{job_matcher}",mode="idle"}}[5m])))'
            ),
            "memory_percent": (
                "100 * (1 - windows_memory_physical_free_bytes"
                f'{{job="{job_matcher}"}} / windows_memory_physical_total_bytes'
                f'{{job="{job_matcher}"}})'
            ),
        }
        if job == "node-exporter":
            expressions = {
                "cpu_percent": (
                    "100 * (1 - avg by (instance) "
                    "(rate(node_cpu_seconds_total"
                    f'{{job="{job_matcher}",mode="idle"}}[5m])))'
                ),
                "memory_percent": (
                    "100 * (1 - node_memory_MemAvailable_bytes"
                    f'{{job="{job_matcher}"}} / node_memory_MemTotal_bytes'
                    f'{{job="{job_matcher}"}})'
                ),
            }
        metric_values = {
            metric: self._range_query(
                expression,
                start=start,
                end=now,
                step_seconds=step_seconds,
            )
            for metric, expression in expressions.items()
        }
        valid_values = {
            metric: {
                timestamp: value
                for timestamp, value in values.items()
                if 0 <= value <= 100
            }
            for metric, values in metric_values.items()
        }
        timestamps = set.intersection(
            *(set(values) for values in valid_values.values())
        )
        if not timestamps:
            missing = [
                metric
                for metric, values in valid_values.items()
                if not values
            ]
            if missing:
                raise PrometheusMetricsMissingError(
                    f"Prometheus returned no usable {platform} "
                    f"{' and '.join(missing)} samples for job '{job}'."
                )
            raise PrometheusMetricsMissingError(
                f"Prometheus returned no timestamp with complete {platform} CPU and "
                f"memory samples for job '{job}'."
            )

        return [
            HostMetricObservation(
                timestamp=datetime.fromtimestamp(timestamp, timezone.utc),
                cpu_percent=valid_values["cpu_percent"][timestamp],
                memory_percent=valid_values["memory_percent"][timestamp],
            )
            for timestamp in sorted(timestamps)
        ]

    def query_range(
        self,
        job: str,
        *,
        lookback_minutes: int,
        step_seconds: int = 60,
    ) -> list[MetricObservation]:
        self.require_active_job(job)
        now = time.time()
        start = now - lookback_minutes * 60
        job_matcher = self._quote_label_value(job)
        expressions = {
            "cpu_cores": (
                "sum(rate(process_cpu_seconds_total"
                f'{{job="{job_matcher}"}}[5m]))'
            ),
            "memory_bytes": (
                "sum(process_resident_memory_bytes"
                f'{{job="{job_matcher}"}})'
            ),
            "request_rate": (
                "sum(rate(http_requests_total"
                f'{{job="{job_matcher}"}}[5m]))'
            ),
            "error_rate": (
                "sum(rate(http_requests_total"
                f'{{job="{job_matcher}",status=~"5.."}}[5m]))'
            ),
        }
        feature_values: dict[str, dict[float, float]] = {}
        for feature, expression in expressions.items():
            feature_values[feature] = self._range_query(
                expression,
                start=start,
                end=now,
                step_seconds=step_seconds,
            )

        base_features = ("cpu_cores", "memory_bytes", "request_rate")
        timestamps = set.intersection(
            *(set(feature_values[name]) for name in base_features)
        )
        if not timestamps:
            raise PrometheusError(
                f"Prometheus returned no complete CPU, memory, and request samples "
                f"for job '{job}'."
            )

        return [
            MetricObservation(
                timestamp=datetime.fromtimestamp(timestamp, timezone.utc),
                features={
                    name: (
                        feature_values[name].get(timestamp, 0.0)
                        if name == "error_rate"
                        else feature_values[name][timestamp]
                    )
                    for name in expressions
                },
            )
            for timestamp in sorted(timestamps)
        ]

    def _range_query(
        self,
        expression: str,
        *,
        start: float,
        end: float,
        step_seconds: int,
    ) -> dict[float, float]:
        payload = self._get_json(
            "/api/v1/query_range",
            {
                "query": expression,
                "start": start,
                "end": end,
                "step": f"{step_seconds}s",
            },
        )
        result = payload.get("data", {}).get("result", [])
        values_by_timestamp: dict[float, list[float]] = defaultdict(list)
        for series in result:
            for raw_timestamp, raw_value in series.get("values", []):
                try:
                    timestamp = float(raw_timestamp)
                    value = float(raw_value)
                except (TypeError, ValueError):
                    continue
                if math.isfinite(timestamp) and math.isfinite(value):
                    values_by_timestamp[timestamp].append(value)

        return {
            timestamp: sum(values) / len(values)
            for timestamp, values in values_by_timestamp.items()
        }

    def _get_json(self, path: str, params: dict[str, object]) -> dict[str, object]:
        try:
            response = self._client.get(path, params=params)
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise PrometheusError(
                f"Unable to retrieve Prometheus data from {self._base_url}."
            ) from exc

        if not isinstance(payload, dict) or payload.get("status") != "success":
            message = payload.get("error", "unexpected Prometheus response") if isinstance(payload, dict) else "invalid JSON response"
            raise PrometheusError(f"Prometheus query failed: {message}")
        return payload

    @staticmethod
    def _quote_label_value(value: str) -> str:
        return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")

