"""Authenticated automatic predictive monitoring controls."""

import time
from uuid import UUID
from math import isfinite

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_prometheus_client
from app.core.config import get_settings
from app.models.infrastructure_resource import InfrastructureResource
from app.models.project import Project
from app.services.monitoring_lifecycle import validate_enable
from app.core.permissions import require_roles
from app.database.connection import get_db
from app.models.audit_log import AuditLog
from app.models.predictive_alert import PredictiveAlert
from app.models.user import User, UserRole
from app.services.automatic_prediction import (
    CONFIG,
    SUCCESS,
    FAILURE,
    authorized_resource,
    latest,
    preferences,
)

router = APIRouter(
    prefix="/predictions/automatic",
    tags=["automatic prediction"],
)

allowed_user = require_roles(
    UserRole.ADMIN,
    UserRole.DEVOPS_ENGINEER,
)


class MonitorConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = Field(strict=True)
    resource_id: UUID | None = None


def resolve_resource(db, user, settings, *, lock=False, resource_id=None, allow_retired=False):
    resource_id = resource_id or settings.predictive_monitor_resource_id

    if resource_id is None:
        raise HTTPException(
            404, "Predictive monitoring resource unavailable."
        )

    authorized = authorized_resource(
        db,
        settings,
        resource_id,
        user_id=user.id,
        lock=lock,
        require_configured=not allow_retired,
    )

    if authorized is None:
        raise HTTPException(
            404, "Predictive monitoring resource unavailable."
        )

    return authorized[0]


def build_status(db, resource, user, settings):
    enabled = preferences(
        db, resource.id, user.id
    )["enabled"]

    available = (settings.predictive_monitor_enabled
                 and resource.id == settings.predictive_monitor_resource_id)
    from app.services.project_preferences import preferences as project_preferences
    interval = max(settings.predictive_monitor_interval_seconds,
                   project_preferences(db, resource.project_id)[1].prediction_seconds)

    last = latest(
        db, resource.id, [SUCCESS, FAILURE]
    )

    last_run = None

    if (
        last is not None
        and last.user_id == user.id
        and isinstance(last.details, dict)
    ):
        finished = last.details.get("finished_at")

        if (
            isinstance(finished, (int, float))
            and not isinstance(finished, bool)
            and isfinite(finished)
            and 0 <= finished <= time.time()
        ):
            last_run = {
                "finished_at": finished,
                "successful": last.action == SUCCESS,
            }

    config = latest(db, resource.id, [CONFIG])
    if not enabled:
        state = "pause_unverified"
    elif not available:
        state = "unavailable"
    elif last_run and last.details.get("error") == "runtime_mismatch":
        state = "runtime_mismatch"
    elif last_run and config and last.details.get("config_revision") != config.id:
        state = "waiting"
    elif last_run is None:
        state = "waiting"
    elif time.time() - last_run["finished_at"] > interval + 60:
        state = "delayed"
    elif not last_run["successful"]:
        state = "degraded"
    else:
        state = "active"

    return {
        "resource_id": str(resource.id),
        "enabled": enabled,
        "scheduler_available": available,
        "interval_seconds": interval,
        "status": state,
        "last_run": last_run,
        "pause_note": "Preference only. An in-flight cycle may finish; execution pause is not verified.",
    }


@router.get("/status")
def read_status(
    user: User = Depends(allowed_user),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    resource = resolve_resource(db, user, settings)

    result = build_status(db, resource, user, settings)
    # Retained preferences are not transferred to a newly configured resource.
    # Expose only this authorized owner's old preferences for explicit cleanup.
    candidates = db.scalars(select(InfrastructureResource).join(Project).where(
        Project.owner_id == user.id,
        InfrastructureResource.resource_type == "docker_container",
        InfrastructureResource.prometheus_job == "docker-containers",
        InfrastructureResource.id != resource.id,
        InfrastructureResource.resource_name.like("minishop:%"),
    )).all()
    result["retired_preferences"] = [
        {"resource_id": str(row.id), "resource_name": row.resource_name}
        for row in candidates if preferences(db, row.id, user.id)["enabled"]
    ]
    return result


@router.post("/config")
def configure(
    payload: MonitorConfig,
    user: User = Depends(allowed_user),
    db: Session = Depends(get_db),
    source=Depends(get_prometheus_client),
):
    settings = get_settings()

    resource = resolve_resource(
        db, user, settings, lock=True, resource_id=payload.resource_id, allow_retired=True
    )

    if payload.enabled:
        if resource.id != settings.predictive_monitor_resource_id:
            raise HTTPException(409, "Predictive resource changed. Refresh before enabling; the old preference can still be disabled.")
        validate_enable(resource, settings.predictive_monitor_enabled, source)

    current = preferences(db, resource.id, user.id)

    if current["enabled"] != payload.enabled:
        db.add(AuditLog(
            user_id=user.id,
            action=CONFIG,
            resource_type="infrastructure_resource",
            resource_id=str(resource.id),
            details={"enabled": payload.enabled},
        ))

        db.commit()

    return build_status(db, resource, user, settings)


@router.get("/alerts")
def read_alerts(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10000),
    user: User = Depends(allowed_user),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    resource = resolve_resource(db, user, settings)

    rows = db.scalars(
        select(PredictiveAlert)
        .where(PredictiveAlert.resource_id == resource.id)
        .order_by(
            PredictiveAlert.detected_at.desc(),
            PredictiveAlert.id.desc(),
        )
        .offset(offset)
        .limit(limit + 1)
    ).all()

    return {
        "resource_id": str(resource.id),
        "limit": limit,
        "offset": offset,
        "has_more": len(rows) > limit,
        "items": [
            {
                "id": str(row.id),
                "metric": row.metric,
                "severity": row.severity,
                "current_value": row.current_value,
                "predicted_value": row.predicted_value,
                "threshold": row.threshold,
                "horizon_minutes": row.horizon_minutes,
                "predicted_at": row.predicted_at,
                "detected_at": row.detected_at,
            }
            for row in rows[:limit]
        ],
    }
