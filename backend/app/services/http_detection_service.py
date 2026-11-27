"""Rule-based HTTP detection. Checkpoint and incident commit atomically; no executor."""
from datetime import datetime, timezone
import json

from sqlalchemy import select, text

from app.models.audit_log import AuditLog
from app.models.incident import Incident, IncidentSeverity, IncidentStatus
from app.models.infrastructure_resource import InfrastructureResource
from app.models.project import Project

CHECKPOINT = "minishop_http_checkpoint"


class HttpResourceNotFound(ValueError):
    pass


class HttpRuntimeMismatch(ValueError):
    pass


def detect_http_failure(db, user, resource_id, prometheus):
    """Serialize polling per resource, including initialization, on PostgreSQL.

    First observation and new process/counter epoch establish a baseline. Errors
    before that baseline are deliberately not backfilled. One incident represents
    the positive delta observed in a poll (possibly multiple errors).
    """
    try:
        if db.get_bind().dialect.name == "postgresql":
            db.execute(text("SET LOCAL lock_timeout = '5s'"))
        resource = db.scalar(select(InfrastructureResource).join(Project).where(
            InfrastructureResource.id == resource_id, Project.owner_id == user.id,
            InfrastructureResource.resource_type == "docker_container",
        ).with_for_update(of=InfrastructureResource))
        if resource is None or not resource.resource_name.startswith("minishop:"):
            raise HttpResourceNotFound()
        sample = prometheus.query_minishop_http()
        if resource.resource_name != "minishop:" + sample["container_id"]:
            raise HttpRuntimeMismatch()
        previous = db.scalar(select(AuditLog).where(
            AuditLog.action == CHECKPOINT, AuditLog.resource_id == str(resource.id),
        ).order_by(AuditLog.id.desc()).limit(1))
        old = previous.details if previous else None
        result = {"resource_id": str(resource.id), **sample, "incident_id": None, "errors_detected": 0}
        if old and sample["sample_time"] <= old["sample_time"]:
            db.rollback()
            return {**result, "state": "unchanged"}
        state = "baseline" if old is None else "unchanged"
        if old and (sample["process_start"] != old["process_start"] or sample["counter"] < old["counter"]):
            state = "reset_baseline"
        elif old and sample["counter"] > old["counter"]:
            state = "detected"
            delta = sample["counter"] - old["counter"]
            evidence = {"detector": "HTTP counter rule (not Isolation Forest)",
                        "metric": "minishop_http_requests_total", "job": "minishop",
                        "route": "demo_probe", "method": "POST", "status": "500",
                        "previous_counter": old["counter"], "errors_detected": delta,
                        "previous_sample_time": old["sample_time"], **sample}
            incident = Incident(project_id=resource.project_id, resource_id=resource.id,
                title="MiniShop controlled HTTP 500 detected", description=json.dumps(evidence, sort_keys=True),
                severity=IncidentSeverity.LOW, status=IncidentStatus.OPEN,
                detected_at=datetime.now(timezone.utc))
            db.add(incident)
            db.flush()
            result.update(incident_id=str(incident.id), errors_detected=delta)
        if state != "unchanged":
            db.add(AuditLog(user_id=user.id, action=CHECKPOINT, resource_type="infrastructure_resource",
                            resource_id=str(resource.id), details={**sample, "state": state,
                            "incident_id": result["incident_id"]}))
            db.commit()
        else:
            db.rollback()
        return {**result, "state": state}
    except Exception:
        db.rollback()
        raise
