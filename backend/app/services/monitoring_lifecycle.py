"""Runtime guards for opt-in monitoring; never needed to disable a preference."""
import re

from fastapi import HTTPException

from app.services.http_detection_service import HttpRuntimeMismatch
from app.services.prometheus_service import PrometheusError


def require_current_runtime(resource_name, source):
    if not re.fullmatch(r"minishop:[0-9a-f]{64}", resource_name):
        raise HttpRuntimeMismatch()
    samples = [row for row in source.query_container_metrics() if row["service"] == "minishop"]
    if not samples:
        raise PrometheusError("Fresh MiniShop identity unavailable.")
    if len(samples) != 1 or resource_name != "minishop:" + samples[0]["container_id"]:
        raise HttpRuntimeMismatch()


def validate_enable(resource, worker_enabled, source):
    if not worker_enabled:
        raise HTTPException(409, "Global monitoring worker is disabled. You can still disable the saved preference.")
    try:
        require_current_runtime(resource.resource_name, source)
    except HttpRuntimeMismatch:
        raise HTTPException(409, "Retired or mismatched MiniShop runtime. Select the current registered resource; the old preference can still be disabled.") from None
    except PrometheusError:
        raise HTTPException(503, "Fresh MiniShop identity could not be verified. Enabling is blocked; disabling the saved preference remains available.") from None
