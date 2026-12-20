"""Owner-scoped operations. Endpoint addresses are operator configuration only."""
import json
import os
import secrets
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field, HttpUrl, TypeAdapter, ValidationError
from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.config import get_settings
from app.core.permissions import require_roles
from app.database.connection import get_db
from app.models import AuditLog, Deployment, InfrastructureResource, Project, User
from app.models.infrastructure_resource import ResourceStatus
from app.models.remediation import RemediationControl, RemediationExecution, RemediationProposal
from app.models.user import UserRole
from app.schemas.deployment import DeploymentRead

router = APIRouter(prefix="/management", tags=["operations"])
operator = require_roles(UserRole.ADMIN, UserRole.DEVOPS_ENGINEER)


def event(db, actor, action, kind, key, **details):
    db.add(AuditLog(user_id=actor.id if actor else None, action=action,
                    resource_type=kind, resource_id=str(key), details=details))


def owned(db, user, project_id):
    project = db.scalar(select(Project).where(
        Project.id == project_id, Project.owner_id == user.id).with_for_update())
    if not project:
        raise HTTPException(404, "Project not found")
    return project


@router.get("/audit")
def audit(q: str = Query("", max_length=120), action: str = "", actor: str = "",
          before: int | None = None, user: User = Depends(get_current_user),
          db: Session = Depends(get_db)):
    projects = select(Project.id).where(Project.owner_id == user.id)
    proposals = select(func.replace(cast(RemediationProposal.id, String), "-", "")).where(
        RemediationProposal.project_id.in_(projects))
    # SQLite stores UUIDs as hex while PostgreSQL formats them with separators.
    ref = func.replace(AuditLog.resource_id, "-", "")
    resources = select(func.replace(cast(InfrastructureResource.id, String), "-", "")).where(
        InfrastructureResource.project_id.in_(projects))
    releases = select(func.replace(cast(Deployment.id, String), "-", "")).where(Deployment.project_id.in_(projects))
    stmt = select(AuditLog, User.full_name).outerjoin(User, User.id == AuditLog.user_id)
    if user.role != UserRole.ADMIN:
        stmt = stmt.where(or_(
            AuditLog.user_id == user.id,
            (AuditLog.resource_type == "remediation") & ref.in_(proposals),
            (AuditLog.resource_type == "infrastructure_resource") & ref.in_(resources),
            (AuditLog.resource_type == "deployment") & ref.in_(releases)))
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if actor:
        stmt = stmt.where(User.full_name.icontains(actor, autoescape=True))
    if q:
        stmt = stmt.where(or_(*(field.icontains(q, autoescape=True) for field in
                              (AuditLog.action, AuditLog.resource_type, AuditLog.resource_id,
                               User.full_name, cast(AuditLog.id, String)))))
    if before is not None:
        stmt = stmt.where(AuditLog.id < before)
    events = []
    for row, name in db.execute(stmt.order_by(AuditLog.id.desc()).limit(50)):
        details = row.details or {}
        outcome = details.get("outcome") or details.get("state")
        if not outcome and isinstance(details.get("enabled"), bool):
            outcome = "enabled" if details["enabled"] else "disabled"
        if row.action == "remediation_control_changed" and "disabled" in details:
            outcome = "STOP active" if details["disabled"] else "project STOP cleared"
        if not outcome and row.action.endswith(("_success", "_failure", "_failed")):
            outcome = row.action.split("_")[-1]
        events.append(dict(id=row.id, at=row.created_at, actor=name, actor_id=row.user_id,
                           action=row.action, resource=row.resource_id, kind=row.resource_type,
                           outcome=outcome if isinstance(outcome, str) else None))
    return events


@router.get("/evidence")
def evidence(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = select(RemediationExecution, RemediationProposal).join(
        RemediationProposal, RemediationExecution.proposal_id == RemediationProposal.id
    ).join(Project, Project.id == RemediationProposal.project_id)
    if user.role != UserRole.ADMIN:
        stmt = stmt.where(Project.owner_id == user.id)
    return [dict(id=e.id, proposal=p.id, resource=p.resource_id, mode=e.mode, state=e.state,
                 actor=e.requested_by_id, start=e.started_at, finish=e.finished_at,
                 cycles=(p.policy.get("autonomous") or {}).get("cycles", []),
                 samples=len((e.health or {}).get("samples") or []))
            for e, p in db.execute(stmt.order_by(RemediationExecution.started_at.desc()).limit(50))]


class RoleChange(BaseModel):
    role: UserRole
    expected: UserRole


@router.put("/users/{uid}")
def change_role(uid: UUID, body: RoleChange, admin: User = Depends(require_roles(UserRole.ADMIN)),
                db: Session = Depends(get_db)):
    target = db.scalar(select(User).where(User.id == uid).with_for_update())
    if not target:
        raise HTTPException(404, "Unknown user")
    if uid == admin.id or target.role == UserRole.ADMIN or body.role == UserRole.ADMIN:
        raise HTTPException(403, "Administrator changes require the operator CLI")
    if target.role != body.expected:
        raise HTTPException(409, "Role changed. Refresh first.")
    target.role = body.role
    event(db, admin, "role_changed", "user", uid, previous=body.expected, outcome=body.role)
    db.commit()
    return {"role": target.role}


class Target(BaseModel):
    project: UUID
    service: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,47}$")
    health: HttpUrl
    runtime: str = Field(pattern=r"^[a-f0-9]{64}$")


def targets():
    try:
        return TypeAdapter(list[Target]).validate_json(os.getenv("DOCKER_MONITORS", "[]"))
    except ValidationError:
        raise HTTPException(503, "Invalid operator monitoring catalog") from None


def probe(url):
    try:
        with httpx.stream("GET", str(url), timeout=3, follow_redirects=False,
                          trust_env=False, headers={"Accept-Encoding": "identity"}) as response:
            if response.status_code == 200:
                data = bytearray()
                for block in response.iter_bytes():
                    data.extend(block)
                    if len(data) > 16384:
                        return {}
                body = json.loads(data)
                if isinstance(body, dict) and body.get("status") == "ok":
                    return body
    except (httpx.HTTPError, ValueError, RecursionError):
        pass
    return {}


@router.get("/applications")
def applications(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ids = set(db.scalars(select(Project.id).where(Project.owner_id == user.id)))
    rows = db.scalars(select(InfrastructureResource).where(
        InfrastructureResource.project_id.in_(ids),
        InfrastructureResource.resource_type == "docker_health"))
    registered = {(r.project_id, r.resource_name): r for r in rows}
    result = []
    for t in targets():
        if t.project in ids:
            row = registered.pop((t.project, t.service + ":" + t.runtime), None)
            result.append(dict(project=t.project, service=t.service, runtime=t.runtime,
                               path=t.health.path, id=row.id if row else None,
                               status=row.status if row else None, checked=row.updated_at if row else None))
    for row in registered.values():
        result.append(dict(project=row.project_id, service=row.resource_name.split(":")[0],
                           runtime=row.resource_name.split(":")[-1], id=row.id, status="unbound"))
    return result


@router.post("/applications/{project_id}/{service}/{runtime}")
def monitor(project_id: UUID, service: str, runtime: str, user: User = Depends(operator),
            db: Session = Depends(get_db)):
    project = owned(db, user, project_id)
    matches = [t for t in targets() if (t.project, t.service, t.runtime) == (project_id, service, runtime)]
    if len(matches) != 1:
        raise HTTPException(409, "Missing or ambiguous operator binding")
    name = service + ":" + runtime
    row = db.scalar(select(InfrastructureResource).where(
        InfrastructureResource.project_id == project_id,
        InfrastructureResource.resource_type == "docker_health",
        InfrastructureResource.resource_name == name))
    healthy = probe(matches[0].health).get("container_id") == runtime
    if not row:
        if not healthy:
            raise HTTPException(409, "Health check or runtime identity failed")
        row = InfrastructureResource(project_id=project_id, resource_name=name,
                                     resource_type="docker_health", environment=project.environment)
        db.add(row)
        db.flush()
        event(db, user, "application_bound", "infrastructure_resource", row.id, outcome="monitor-only")
    save_sample(db, row, healthy, user)
    db.commit()
    return {"id": row.id, "status": row.status}


def save_sample(db, row, healthy, actor):
    row.status = ResourceStatus.HEALTHY if healthy else ResourceStatus.CRITICAL
    row.updated_at = datetime.now(timezone.utc)
    event(db, actor, "application_checked", "infrastructure_resource", row.id, outcome=row.status.value)


# One explicit CI environment. The browser never selects a destination or sends commands.
class Release(BaseModel):
    id: UUID
    version: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")
    status: Literal["running", "failed", "deployed"]


def ci_project():
    try:
        return UUID(os.environ["RELEASE_PROJECT"])
    except (ValueError, KeyError):
        return None


def ci_auth(token):
    key = os.getenv("RELEASE_TOKEN", "")
    if not ci_project() or len(key) < 32 or not secrets.compare_digest(key.encode(), token.encode()):
        raise HTTPException(403, "CI authentication required")


def check_release(row):
    url = os.getenv("RELEASE_HEALTH_URL")
    if not url:
        return "unverified"
    body = probe(url)
    return "verified" if body.get("version") == row.version else "unverified"


def stopped(db, pid):
    control = db.get(RemediationControl, pid, with_for_update=True, populate_existing=True)
    return get_settings().remediation_emergency_disabled or bool(control and control.disabled)


@router.get("/integration")
def integration(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project = db.get(Project, ci_project()) if ci_project() else None
    if not project or project.owner_id != user.id:
        return {"project": None, "rollback": False}
    return {"project": project.id, "rollback": rollback_enabled(db, project.id)}


def rollback_enabled(db, pid):
    return (pid == ci_project() and os.getenv("RELEASE_ROLLBACK") == "enabled"
            and len(os.getenv("RELEASE_TOKEN", "")) >= 32 and bool(os.getenv("RELEASE_HEALTH_URL"))
            and not stopped(db, pid))


def latest_release(db, pid):
    return db.scalar(select(Deployment).where(Deployment.project_id == pid,
                     Deployment.environment == "staging").order_by(
                         Deployment.created_at.desc(), Deployment.id.desc()).limit(1))


@router.post("/ci", response_model=DeploymentRead)
def report(body: Release, x_release_token: str = Header(""), db: Session = Depends(get_db)):
    ci_auth(x_release_token)
    project = db.scalar(select(Project).where(Project.id == ci_project()).with_for_update())
    if not project:
        raise HTTPException(404, "No CI project")
    row = db.get(Deployment, body.id)
    current = latest_release(db, project.id)
    if not row:
        if current and current.status in ("running", "queued", "rolling_back"):
            raise HTTPException(409, "A release is in progress")
        row = Deployment(id=body.id, project_id=project.id, environment="staging", version=body.version,
                         created_at=datetime.now(timezone.utc))
        db.add(row)
    elif (row != current or row.version != body.version or row.status not in ("running", "rolling_back")
          or body.status == "running"):
        raise HTTPException(409, "Stale or unexpected CI report")
    row.status = body.status
    if body.status == "deployed":
        row.deployed_at = datetime.now(timezone.utc)
        row.status = check_release(row)
    event(db, None, "ci_report", "deployment", row.id, outcome=row.status)
    db.commit()
    return row


@router.post("/releases/{key}/verify", response_model=DeploymentRead)
def verify(key: UUID, user: User = Depends(operator), db: Session = Depends(get_db)):
    project = owned(db, user, ci_project())
    row = latest_release(db, project.id)
    if not row or row.id != key or row.status not in ("verified", "unverified"):
        raise HTTPException(409, "Only the latest completed release can be checked")
    row.status = check_release(row)
    event(db, user, "release_health", "deployment", key, outcome=row.status)
    db.commit()
    return row


@router.post("/releases/{key}/rollback", response_model=DeploymentRead)
def rollback(key: UUID, expected: UUID, user: User = Depends(operator), db: Session = Depends(get_db)):
    project = owned(db, user, ci_project())
    if not rollback_enabled(db, project.id):
        raise HTTPException(403, "Rollback disabled")
    current = latest_release(db, project.id)
    row = db.get(Deployment, key)
    if (not current or current.id != expected or current.status in ("running", "queued", "rolling_back")
            or not row or row.project_id != project.id or row.environment != "staging"
            or row.status != "verified" or row.created_at >= current.created_at):
        raise HTTPException(409, "Refresh releases and select an earlier verified target")
    job = Deployment(id=uuid4(), version=row.version, project_id=project.id, created_at=datetime.now(timezone.utc),
                     environment="staging", status="queued")
    db.add(job)
    event(db, user, "rollback_requested", "deployment", job.id, target=str(key), outcome="queued")
    db.commit()
    return job


@router.post("/ci/claim", response_model=DeploymentRead | None)
def claim(x_release_token: str = Header(""), db: Session = Depends(get_db)):
    ci_auth(x_release_token)
    project = db.scalar(select(Project).where(Project.id == ci_project()).with_for_update())
    if not project:
        raise HTTPException(404, "No CI project")
    job = latest_release(db, project.id)
    if not job or job.status != "queued":
        return None
    request = db.scalar(select(AuditLog).where(AuditLog.action == "rollback_requested",
                        AuditLog.resource_id == str(job.id)))
    owner = db.get(User, project.owner_id)
    created = job.created_at.replace(tzinfo=timezone.utc) if not job.created_at.tzinfo else job.created_at
    if (not rollback_enabled(db, project.id) or not request or request.user_id != project.owner_id
            or not owner.is_active or owner.role not in (UserRole.ADMIN, UserRole.DEVOPS_ENGINEER)
            or not 0 <= (datetime.now(timezone.utc) - created).total_seconds() <= 300):
        job.status = "cancelled"
    else:
        job.status = "rolling_back"
    event(db, None, "rollback_claim", "deployment", job.id, outcome=job.status)
    db.commit()
    return job if job.status == "rolling_back" else None
