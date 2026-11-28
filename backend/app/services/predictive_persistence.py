"""Persist predictive alerts and risk episodes atomically."""

import re
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import select

from ai_engine.predictive_alerts import evaluate_predictive_alerts
from ai_engine.predictive_deduplication import (
    build_fingerprint,
    evaluate_transition,
)
from ai_engine.predictive_risk_classifier import classify_metric_risk

from app.models.infrastructure_resource import InfrastructureResource
from app.models.predictive_alert import PredictiveAlert
from app.models.predictive_risk_state import PredictiveRiskState
from app.models.project import Project
from app.models.user import User, UserRole


def utc_datetime(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))

    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError("Timezone-aware timestamp required.")

    return value.astimezone(timezone.utc)


def persist_predictive_alerts(db, user_id, resource_id, forecast):
    """Stage changes in the caller's database transaction."""

    statement = (
        select(InfrastructureResource)
        .join(Project)
        .join(User, Project.owner_id == User.id)
        .where(
            InfrastructureResource.id == resource_id,
            Project.owner_id == user_id,
            User.is_active.is_(True),
            User.role.in_([
                UserRole.ADMIN,
                UserRole.DEVOPS_ENGINEER,
            ]),
            InfrastructureResource.resource_type == "docker_container",
            InfrastructureResource.prometheus_job == "docker-containers",
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    resource = db.scalar(statement)

    if resource is None:
        raise PermissionError("Resource unavailable or access denied.")

    identity = forecast.get("container_id", "")

    if (
        forecast.get("source") != "minishop"
        or not isinstance(identity, str)
        or not re.fullmatch(r"[0-9a-f]{64}", identity)
        or resource.resource_name != "minishop:" + identity
    ):
        raise ValueError("Forecast resource identity mismatch.")

    evaluated_at = utc_datetime(forecast["generated_at"])
    now = datetime.now(timezone.utc)

    if not now - timedelta(minutes=2) <= evaluated_at <= now:
        raise ValueError("Forecast timestamp is stale or invalid.")

    alerts = {
        alert["metric"]: alert
        for alert in evaluate_predictive_alerts(
            forecast, resource="minishop"
        )
    }

    results = {}

    for metric in ("cpu", "memory"):
        observed = classify_metric_risk(forecast.get(metric, {}))

        if observed is None:
            results[metric] = "telemetry_unavailable"
            continue

        state = db.get(
            PredictiveRiskState,
            (resource.id, metric),
            populate_existing=True,
        )

        if state is not None:
            previous_time = state.last_evaluated_at

            # SQLite does not preserve timezone information.
            if previous_time.tzinfo is None:
                previous_time = previous_time.replace(
                    tzinfo=timezone.utc
                )

            if evaluated_at <= previous_time:
                results[metric] = "outdated_evaluation"
                continue

        try:
            observation_at = utc_datetime(
                forecast[metric]["latest_sample_at"]
            )
        except (KeyError, TypeError, ValueError, OverflowError):
            results[metric] = "invalid_observation"
            continue

        if not (
            evaluated_at - timedelta(minutes=2)
            <= observation_at <= evaluated_at
        ):
            results[metric] = "stale_observation"
            continue

        if state is not None:
            previous_observation = state.last_observation_at

            if previous_observation.tzinfo is None:
                previous_observation = previous_observation.replace(
                    tzinfo=timezone.utc
                )

            if observation_at <= previous_observation:
                results[metric] = "outdated_observation"
                continue

        alert = alerts.get(metric)

        if observed != "normal" and alert is None:
            results[metric] = "ongoing_risk_without_new_alert"

            if state is None:
                state = PredictiveRiskState(
                    resource_id=resource.id,
                    metric=metric,
                    active_risk="normal",
                    episode_id=None,
                    last_evaluated_at=evaluated_at,
                    last_observation_at=observation_at,
                )
                db.add(state)
            else:
                state.last_evaluated_at = evaluated_at
                state.last_observation_at = observation_at

            continue

        previous = state.active_risk if state else "normal"

        current = "normal" if observed == "normal" else alert["severity"]

        transition = evaluate_transition(previous, current)

        if state is None:
            state = PredictiveRiskState(
                resource_id=resource.id,
                metric=metric,
                active_risk="normal",
                episode_id=None,
                last_evaluated_at=evaluated_at,
                last_observation_at=observation_at,
            )
            db.add(state)

        if transition["save_alert"]:
            if state.episode_id is None:
                state.episode_id = uuid4()

            fingerprint = build_fingerprint(
                str(resource.id),
                metric,
                alert["severity"],
                str(state.episode_id),
            )

            db.add(PredictiveAlert(
                resource_id=resource.id,
                metric=metric,
                severity=alert["severity"],
                current_value=alert["current_value"],
                predicted_value=alert["predicted_value"],
                threshold=alert["threshold"],
                horizon_minutes=alert["minutes_until_threshold"],
                predicted_at=utc_datetime(alert["predicted_at"]),
                detected_at=evaluated_at,
                fingerprint=fingerprint,
                details={
                    "episode_id": str(state.episode_id),
                    "algorithm": alert["algorithm"],
                    "forecast_mae": alert["forecast_mae"],
                    "forecast_warnings": alert["forecast_warnings"],
                    "peak_predicted_value": alert["peak_predicted_value"],
                    "peak_horizon_minutes": alert["peak_horizon_minutes"],
                    "message": alert["message"],
                },
            ))

        state.active_risk = transition["next_risk"]
        state.last_evaluated_at = evaluated_at
        state.last_observation_at = observation_at

        if state.active_risk == "normal":
            state.episode_id = None

        results[metric] = transition["reason"]

    db.flush()
    return results

