"""Approval-gated simulation only. This module has no infrastructure executor."""
from datetime import datetime, timezone, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.permissions import require_roles
from app.database.connection import get_db
from app.models.audit_log import AuditLog
from app.models.incident import Incident, IncidentStatus
from app.models.project import Project
from app.models.user import User, UserRole

router = APIRouter(prefix="/incidents", tags=["simulation"])
operator = require_roles(UserRole.ADMIN, UserRole.DEVOPS_ENGINEER)


class Approval(BaseModel):
    approve: Literal[True]


def owned_incident(db, incident_id, user, *, lock=False):
    statement = select(Incident).join(Project).where(Incident.id == incident_id, Project.owner_id == user.id)
    if lock:
        statement = statement.with_for_update()
    incident = db.scalar(statement)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found.")
    return incident


def version(incident):
    stamp = incident.updated_at
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(timezone.utc).isoformat()


def response(plan):
    return {"id": plan.id, **plan.details}


@router.get("/{incident_id}/simulation-plans")
def list_plans(incident_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    owned_incident(db, incident_id, user)
    plans = db.scalars(select(AuditLog).where(
        AuditLog.action == "simulation_proposed", AuditLog.resource_id == str(incident_id),
        AuditLog.user_id == user.id,
    ).order_by(AuditLog.id.desc()).limit(20)).all()
    return [response(plan) for plan in plans]


@router.post("/{incident_id}/simulation-plans", status_code=201)
def propose(incident_id: UUID, user: User = Depends(operator), db: Session = Depends(get_db)):
    incident = owned_incident(db, incident_id, user, lock=True)
    if incident.status == IncidentStatus.RESOLVED:
        raise HTTPException(status_code=409, detail="Resolved incidents cannot receive simulation plans.")
    now = datetime.now(timezone.utc)
    plan = AuditLog(user_id=user.id, action="simulation_proposed", resource_type="incident",
                    resource_id=str(incident_id), details={
                        "state": "pending", "simulation_only": True,
                        "incident_version": version(incident), "incident_status": incident.status.value,
                        "expires_at": (now + timedelta(minutes=15)).isoformat(),
                        "steps": ["Review linked CPU/RAM evidence.",
                                  "Simulate a recovery decision without contacting infrastructure.",
                                  "Record a simulated outcome; incident state remains unchanged."],
                    })
    db.add(plan)
    db.commit()
    db.refresh(plan)
    return response(plan)


@router.post("/{incident_id}/simulation-plans/{plan_id}/approve")
def approve(incident_id: UUID, plan_id: int, payload: Approval,
            user: User = Depends(operator), db: Session = Depends(get_db)):
    incident = owned_incident(db, incident_id, user, lock=True)
    plan = db.scalar(select(AuditLog).where(
        AuditLog.id == plan_id, AuditLog.user_id == user.id,
        AuditLog.resource_id == str(incident_id), AuditLog.action == "simulation_proposed",
    ).with_for_update())
    if plan is None:
        raise HTTPException(status_code=404, detail="Simulation plan not found.")
    details = plan.details
    if (details["state"] != "pending" or incident.status == IncidentStatus.RESOLVED
            or details["incident_version"] != version(incident)
            or details["incident_status"] != incident.status.value
            or datetime.fromisoformat(details["expires_at"]) <= datetime.now(timezone.utc)):
        raise HTTPException(status_code=409, detail="Plan expired, incident changed, or plan already approved.")
    # Approval and simulation result commit together; no external action is possible.
    plan.details = {**details, "state": "simulated", "approved_by": str(user.id),
                    "approved_at": datetime.now(timezone.utc).isoformat(),
                    "outcome": "Simulation completed. No infrastructure action executed."}
    db.add(AuditLog(user_id=user.id, action="simulation_approved", resource_type="incident",
                    resource_id=str(incident_id), details={"plan_id": plan.id, "simulation_only": True}))
    db.commit()
    db.refresh(plan)
    return response(plan)
