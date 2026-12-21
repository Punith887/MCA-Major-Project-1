from typing import Literal
import time
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_prometheus_client
from app.core.config import get_settings
from app.core.permissions import require_roles
from app.database.connection import get_db
from app.models.user import User, UserRole
from app.services.automatic_detection import owned_resource
from app.services.demonstration_mode import change_mode, mode_status

from app.services.monitoring_lifecycle import validate_enable
from app.services.monitoring_lifecycle import require_current_runtime
from app.services.http_detection_service import CHECKPOINT, HttpRuntimeMismatch
from app.services.prometheus_service import PrometheusError
from app.services.automatic_detection import latest
from app.services.demonstration_fault import demo_request, health_check
from app.models.audit_log import AuditLog
from app.services.remediation_service import control_read

router = APIRouter(prefix="/monitoring/resources", tags=["demonstration mode"])
operator = require_roles(UserRole.ADMIN, UserRole.DEVOPS_ENGINEER)


class ModeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["manual", "aiops", "restore"]
    expected_revision: int = Field(ge=0, strict=True)


class FaultAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["sustain", "activate", "probe", "stop", "status", "verify"]


@router.post("/{resource_id}/demonstration-fault")
def fault_control(resource_id: UUID, payload: FaultAction, user: User = Depends(operator),
                  db: Session = Depends(get_db), source=Depends(get_prometheus_client)):
    try:
        return dispatch_fault(resource_id, payload, user, db, source)
    except HTTPException as error:
        db.rollback()
        if payload.action == "sustain" and owned_resource(db, user, resource_id):
            db.add(AuditLog(user_id=user.id, action="demo_sustain_unconfirmed",
                resource_type="infrastructure_resource", resource_id=str(resource_id),
                details={"actor_name": user.full_name, "outcome": "unconfirmed",
                         "status": error.status_code}))
            db.commit()
        raise


def dispatch_fault(resource_id, payload, user, db, source):
    settings = get_settings()
    resource = owned_resource(db, user, resource_id)
    if resource is None or resource.id != settings.minishop_demo_resource_id:
        raise HTTPException(404, "Demonstration resource not found.")
    if payload.action == "sustain" and (
            not settings.minishop_sustained_demo_enabled or not user.is_active
            or resource.id != settings.remediation_resource_id
            or resource.resource_name != "minishop:" + settings.remediation_runtime_id):
        raise HTTPException(409, "Sustained demo unavailable for this runtime.")
    # Authenticated stop is allowed even when disarmed globally or telemetry is down.
    if payload.action != "stop" and (not settings.minishop_demo_enabled or settings.minishop_demo_emergency_disabled):
        raise HTTPException(409, "Demonstration is disabled. Stop remains available.")
    try:
        if payload.action in ("sustain", "activate", "probe") and control_read(db, resource.project_id, settings)["effective_disabled"]:
            raise HTTPException(409, "Project emergency safeguard is active. Stop remains available.")
        sample = None
        if payload.action != "stop":
            require_current_runtime(resource.resource_name, source)
            sample = source.query_minishop_http()
            if resource.resource_name != "minishop:" + sample["container_id"]:
                raise HttpRuntimeMismatch()
        checkpoint = latest(db, resource.id, [CHECKPOINT])
        if payload.action in ("activate", "sustain"):
            state = mode_status(db, resource, settings.auto_detector_enabled)
            if payload.action == "sustain" and state["requested_mode"] not in ("manual", "aiops"):
                raise HTTPException(409, "Explicit demonstration mode required.")
            if state["configuration_conflict"] or state["effective_state"] not in ("paused", "active"):
                raise HTTPException(409, "Select and verify Manual or AIOps mode before arming.")
            if not checkpoint or checkpoint.details["process_start"] != sample["process_start"]:
                raise HTTPException(409, "Establish the HTTP detector baseline before arming.")
        if payload.action in ("sustain", "activate", "probe", "stop"):
            # Persist intent before external I/O. A failed reply is never a success audit.
            db.add(AuditLog(user_id=user.id, action="demo_fault_requested", resource_type="infrastructure_resource",
                            resource_id=str(resource.id), details={"action": payload.action, "actor_name": user.full_name, "outcome": "requested"}))
            db.commit()
        if payload.action == "verify":
            status = demo_request(settings, "status")
            stopped = latest(db, resource.id, ["demo_fault_stopped"])
            requested = latest(db, resource.id, ["demo_fault_requested"])
            probe = demo_request(settings, "probe") if not status["armed"] else {"http_status": None}
            healthy = health_check()
            fresh_after_stop = bool(stopped and requested and requested.details["action"] == "stop"
                                    and stopped.id > requested.id
                                    and sample["sample_time"] >= stopped.details["confirmed_at"])
            result = {**status, **probe, "health_ok": healthy, "telemetry_after_stop": fresh_after_stop,
                      "recovery_verified": bool(not status["armed"] and probe["http_status"] == 200 and healthy and fresh_after_stop),
                      "sample_time": sample["sample_time"], "error_counter": sample["counter"],
                      "notice": "Probe recovery only; no incident resolution, checkout verification or restart is implied."}
        else:
            result = demo_request(settings, payload.action)
            if payload.action == "sustain":
                if not result.get("armed") or not demo_request(settings, "status").get("armed"):
                    raise HTTPException(503, "Sustained activation unconfirmed. Check status or stop.")
        if payload.action == "stop":
            if result["armed"]:
                raise HTTPException(503, "Stop was not confirmed.")
            db.add(AuditLog(user_id=user.id, action="demo_fault_stopped", resource_type="infrastructure_resource",
                            resource_id=str(resource.id), details={"confirmed_at": time.time()}))
            db.commit()
        elif payload.action != "status":
            db.add(AuditLog(user_id=user.id, action="demo_fault_observed", resource_type="infrastructure_resource",
                            resource_id=str(resource.id), details={"action": payload.action, "actor_name": user.full_name, "outcome": "confirmed", **result}))
            db.commit()
        return {**result, "resource_id": str(resource.id), "action": payload.action,
                "restart_available": False,
                "detector_checkpoint": checkpoint.details if checkpoint else None}
    except HttpRuntimeMismatch:
        raise HTTPException(409, "MiniShop runtime changed. Rebind explicitly; Stop remains available.") from None
    except PrometheusError:
        raise HTTPException(503, "Fresh telemetry unavailable. Stop remains available.") from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "Demo audit or confirmation unavailable. Stop or await expiry; do not assume success.") from None


@router.get("/{resource_id}/demonstration-mode")
def read_mode(resource_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        if db.get_bind().dialect.name == "postgresql":
            db.execute(text("SET LOCAL lock_timeout = '2s'"))
        # Serialize the config and mode reads with either configuration writer.
        resource = owned_resource(db, user, resource_id, lock=True)
        if resource is None:
            raise HTTPException(404, "MiniShop resource not found.")
        return mode_status(db, resource, get_settings().auto_detector_enabled)
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "Mode status unavailable.") from None


@router.post("/{resource_id}/demonstration-mode")
def write_mode(resource_id: UUID, payload: ModeRequest, user: User = Depends(operator),
               db: Session = Depends(get_db), source=Depends(get_prometheus_client)):
    try:
        if db.get_bind().dialect.name == "postgresql":
            db.execute(text("SET LOCAL lock_timeout = '2s'"))
        resource = owned_resource(db, user, resource_id, lock=True)
        if resource is None:
            raise HTTPException(404, "MiniShop resource not found.")
        change_mode(db, resource, user, payload.mode, payload.expected_revision,
                    validate_enable=lambda target: validate_enable(
                        target, get_settings().auto_detector_enabled, source))
        # change_mode may have committed: reacquire for a coherent status read.
        if db.get_bind().dialect.name == "postgresql":
            db.execute(text("SET LOCAL lock_timeout = '2s'"))
        resource = owned_resource(db, user, resource_id, lock=True)
        if resource is None:
            raise HTTPException(404, "MiniShop resource not found.")
        return mode_status(db, resource, get_settings().auto_detector_enabled)
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "Mode update or confirmation unavailable. Refresh status before retrying.") from None
