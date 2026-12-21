"""Owner-scoped operations. Endpoint addresses are operator configuration only."""
import hashlib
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
from app.models import Incident, AuditLog, Deployment, InfrastructureResource, Project, User
from app.models.infrastructure_resource import ResourceStatus
from app.models.remediation import RemediationControl, RemediationExecution, RemediationProposal
from app.models.user import UserRole
from app.services.project_preferences import preferences, Preferences
from app.schemas.project import ProjectCreate, ProjectRead
from app.schemas.deployment import DeploymentRead

router = APIRouter(prefix="/management", tags=["operations"])
operator = require_roles(UserRole.ADMIN, UserRole.DEVOPS_ENGINEER)


def event(db, actor, action, kind, key, **details):
    if actor:
        details["actor_name"] = actor.full_name
    db.add(AuditLog(user_id=actor.id if actor else None, action=action,
                    resource_type=kind, resource_id=str(key), details=details))


def owned(db, user, project_id):
    project = db.scalar(select(Project).where(
        Project.id == project_id, Project.owner_id == user.id).with_for_update())
    if not project:
        raise HTTPException(404, "Project not found")
    return project


class ProfileEdit(BaseModel):
    full_name: str = Field(min_length=1, max_length=120, pattern=r"\S")
    expected: str


@router.put("/profile")
def update_profile(body: ProfileEdit, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    account = db.get(User, user.id, with_for_update=True, populate_existing=True)
    if account.full_name != body.expected:
        raise HTTPException(409, "Profile changed. Reload first.")
    account.full_name = body.full_name.strip()
    event(db, account, "profile_updated", "user", account.id, outcome="saved")
    db.commit()
    return {"full_name": account.full_name}


class ProjectEdit(ProjectCreate):
    expected_name: str
    expected_description: str | None


@router.put("/projects/{pid}", response_model=ProjectRead)
def update_project(pid: UUID, body: ProjectEdit, user: User = Depends(operator), db: Session = Depends(get_db)):
    project = owned(db, user, pid)
    if (project.name, project.description) != (body.expected_name, body.expected_description):
        raise HTTPException(409, "Project changed. Refresh first.")
    project.name, project.description = body.name, body.description
    event(db, user, "project_updated", "project", pid, outcome="saved")
    db.commit()
    return project


@router.get("/preferences/{pid}")
def read_preferences(pid: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    owned(db, user, pid)
    revision, values = preferences(db, pid)
    return dict(revision=revision, values=values, provider=get_settings().insight_provider)


@router.put("/preferences/{pid}")
def write_preferences(pid: UUID, values: Preferences, expected: int = Query(ge=0),
                      user: User = Depends(operator), db: Session = Depends(get_db)):
    owned(db, user, pid)
    if preferences(db, pid)[0] != expected:
        raise HTTPException(409, "Settings changed. Refresh first.")
    control = db.get(RemediationControl, pid, with_for_update=True, populate_existing=True)
    if values.lock_stop and not (control and control.disabled):
        raise HTTPException(409, "Activate project STOP before locking it.")
    event(db, user, "project_preferences_saved", "project", pid,
          preferences=values.model_dump(), outcome="saved")
    db.commit()
    return read_preferences(pid, user, db)


@router.get("/audit")
def audit(q: str = Query("", max_length=120), action: str = "", actor: str = "",
          project: UUID | None = None, before: int | None = None, user: User = Depends(get_current_user),
          db: Session = Depends(get_db)):
    from sqlalchemy import case
    from app.models.knowledge import KnowledgeArticle

    ref = func.replace(AuditLog.resource_id, "-", "")
    def linked(model):
        return select(model.project_id).where(
            func.replace(cast(model.id, String), "-", "") == ref
        ).correlate(AuditLog).scalar_subquery()

    pid = case(
        ((AuditLog.resource_type == "project") | ((AuditLog.resource_type == "remediation") &
            AuditLog.action.in_(("remediation_control_changed", "autonomous_policy"))), select(Project.id).where(
            func.replace(cast(Project.id, String), "-", "") == ref
        ).correlate(AuditLog).scalar_subquery()),
        (AuditLog.resource_type == "remediation", linked(RemediationProposal)),
        (AuditLog.resource_type == "infrastructure_resource", linked(InfrastructureResource)),
        (AuditLog.resource_type == "deployment", linked(Deployment)),
        (AuditLog.resource_type == "knowledge_article", linked(KnowledgeArticle)),
        (AuditLog.resource_type == "incident", linked(Incident)))
    identity = func.coalesce(AuditLog.details["actor_name"].as_string(),
        case(((AuditLog.action == "application_checked") & AuditLog.user_id.is_(None), "Scheduled monitor"),
             (AuditLog.action.in_(("ci_report", "rollback_claim", "switch_authorized", "deployment_claim")), "CI")))
    stmt = select(AuditLog, identity, pid)
    if user.role != UserRole.ADMIN:
        stmt = stmt.where(or_(AuditLog.user_id == user.id,
            pid.in_(select(Project.id).where(Project.owner_id == user.id))))
    if project:
        stmt = stmt.where(pid == project)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if actor:
        stmt = stmt.where(identity.icontains(actor, autoescape=True))
    if q:
        stmt = stmt.where(or_(*(field.icontains(q, autoescape=True) for field in
                              (AuditLog.action, AuditLog.resource_type, AuditLog.resource_id,
                               identity, cast(AuditLog.id, String)))))
    if before is not None:
        stmt = stmt.where(AuditLog.id < before)
    events = []
    for row, name, project_id in db.execute(stmt.order_by(AuditLog.id.desc()).limit(50)):
        details = row.details or {}
        outcome = details.get("outcome") or details.get("state") or details.get("new_status")
        if not outcome and isinstance(details.get("enabled"), bool):
            outcome = "enabled" if details["enabled"] else "disabled"
        if row.action == "remediation_control_changed" and "disabled" in details:
            outcome = "STOP active" if details["disabled"] else "project STOP cleared"
        if not outcome and row.action.endswith(("_success", "_failure", "_failed")):
            outcome = row.action.split("_")[-1]
        source = "system" if name else "unknown"
        if details.get("actor_name"):
            source = details.get("actor_kind", "snapshot")
        events.append(dict(project_id=project_id, id=row.id, at=row.created_at,
                           actor=name, actor_id=row.user_id, actor_source=source,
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
    hostname_version: str | None = Field(default=None, pattern=r"^[a-f0-9]{40}$")

    def matches(self, body):
        if self.hostname_version is None:
            return body.get("container_id") == self.runtime
        # Explicit monitor-only Docker hostname profile. Never used for recovery.
        return (body.get("container_id") == self.runtime[:12]
                and body.get("service") == self.service
                and body.get("version") == self.hostname_version)


def targets():
    try:
        entries = TypeAdapter(list[Target]).validate_json(os.getenv("DOCKER_MONITORS", "[]"))
        for target in entries:
            if target.hostname_version and sum(t.runtime[:12] == target.runtime[:12] for t in entries) != 1:
                raise HTTPException(503, "Ambiguous Docker hostname")
        return entries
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
    healthy = matches[0].matches(probe(matches[0].health))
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


def save_sample(db, row, healthy, actor, elapsed_ms=None):
    row.status = ResourceStatus.HEALTHY if healthy else ResourceStatus.CRITICAL
    if healthy and elapsed_ms is not None and elapsed_ms >= preferences(db, row.project_id)[1].latency_ms:
        row.status = ResourceStatus.WARNING
    row.updated_at = datetime.now(timezone.utc)
    event(db, actor, "application_checked", "infrastructure_resource", row.id, outcome=row.status.value, elapsed_ms=elapsed_ms)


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
        return "unverified", "Health endpoint is not configured"
    body = probe(url)
    if not body:
        return "unverified", "Health endpoint did not return a valid healthy response"
    entry = catalog().get(row.version)
    if not entry and os.getenv("RELEASE_CATALOG"):
        return "unverified", "Release is absent from the approved catalog"
    if entry and body.get("service") != entry.service:
        return "unverified", "Health response identifies a different service"
    if body.get("version") != (entry.commit if entry else row.version):
        return "unverified", "Health response does not match the requested version"
    return "verified", None


def stopped(db, pid):
    control = db.get(RemediationControl, pid, with_for_update=True, populate_existing=True)
    return get_settings().remediation_emergency_disabled or bool(control and control.disabled)


class Candidate(BaseModel, extra="forbid"):
    service: str = Field(pattern=r"^[a-z][a-z0-9-]{0,47}$")
    name: str = Field(min_length=1, max_length=64)
    repository: str = Field(pattern=r"^https://github[.]com/[a-zA-Z0-9_-]+/[a-zA-Z0-9_-]+$")
    commit: str = Field(pattern=r"^[a-f0-9]{40}$")
    image: str = Field(pattern=r"^(ghcr[.]io|127[.]0[.]0[.]1:15012)/[a-z0-9_-]+/[a-z0-9_-]+@sha256:[a-f0-9]{64}$")
    validation: str = Field(pattern=r"^[a-f0-9]{64}$")
    profile: Literal["isolated-http-v1"]

    def key(self):
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()


def catalog():
    try:
        entries = TypeAdapter(list[Candidate]).validate_json(os.getenv("RELEASE_CATALOG", "[]"))
        if len({(e.service, e.repository, e.name) for e in entries}) > 1:
            raise ValueError()
        for e in entries:
            registry = e.image.split("/")[0]
            if registry != "ghcr.io" and os.getenv("ENVIRONMENT") != "test":
                raise ValueError()
            if e.image.split("@")[0] != e.repository.replace("https://github.com", registry).lower():
                raise ValueError()
        return {e.key(): e for e in entries}
    except ValueError:
        raise HTTPException(503, "Invalid staging catalog") from None


def registered(db, project, key):
    return db.scalar(select(AuditLog.id).where(
        AuditLog.action == "release_registered", AuditLog.user_id == project.owner_id,
        AuditLog.resource_id == str(project.id), AuditLog.details["candidate"].as_string() == key))


def deploy_enabled(db, pid):
    return (os.getenv("RELEASE_DEPLOY") == "enabled" and len(os.getenv("RELEASE_TOKEN", "")) >= 32
            and bool(os.getenv("RELEASE_HEALTH_URL")) and not stopped(db, pid))


@router.post("/catalog/{key}/{action}")
def approve(key: str, action: Literal["register", "deploy"], expected: UUID | None = None,
            user: User = Depends(operator), db: Session = Depends(get_db)):
    project = owned(db, user, ci_project())
    entry = catalog().get(key)
    if not entry:
        raise HTTPException(409, "Refresh catalog")
    if action == "register":
        if not registered(db, project, key):
            event(db, user, "release_registered", "project", project.id, candidate=key, **entry.model_dump())
        db.commit()
        return {"registered": True}
    if not registered(db, project, key) or not deploy_enabled(db, project.id):
        raise HTTPException(403, "Registration and deployment permission required")
    current = latest_release(db, project.id)
    if expected != (current.id if current else None) or (
            current and current.status in ("running", "queued", "rolling_back")):
        raise HTTPException(409, "Refresh release history")
    job = Deployment(id=uuid4(), project_id=project.id, version=key, environment="staging",
                     status="queued", created_at=datetime.now(timezone.utc))
    db.add(job)
    event(db, user, "deployment_requested", "deployment", job.id, **entry.model_dump())
    db.commit()
    return {"id": job.id, "status": job.status}


@router.get("/integration")
def integration(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project = db.get(Project, ci_project()) if ci_project() else None
    if not project or project.owner_id != user.id:
        return {"project": None, "rollback": False}
    entries = catalog()
    return {"project": project.id, "rollback": rollback_enabled(db, project.id),
            "deploy": bool(entries) and deploy_enabled(db, project.id),
            "catalog": [dict(key=k, registered=bool(registered(db, project, k)), **e.model_dump())
                        for k, e in entries.items()]}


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
        if os.getenv("RELEASE_CATALOG") or os.getenv("RELEASE_DEPLOY") == "enabled":
            raise HTTPException(403, "Claim an approved job first")
        if current and current.status in ("running", "queued", "rolling_back"):
            raise HTTPException(409, "A release is in progress")
        row = Deployment(id=body.id, project_id=project.id, environment="staging", version=body.version,
                         created_at=datetime.now(timezone.utc))
        db.add(row)
    elif (row != current or row.version != body.version or row.status not in ("running", "rolling_back")
          or body.status == "running"):
        raise HTTPException(409, "Stale or unexpected CI report")
    if body.status == "deployed" and os.getenv("RELEASE_CATALOG"):
        if not db.scalar(select(AuditLog.id).where(AuditLog.action == "switch_authorized",
                                                   AuditLog.resource_id == str(body.id))):
            raise HTTPException(403, "Switch authorization required")
    diagnostic = "CI reported a failed release" if body.status == "failed" else None
    row.status = body.status
    if body.status == "deployed":
        row.deployed_at = datetime.now(timezone.utc)
        row.status, diagnostic = check_release(row)
    event(db, None, "ci_report", "deployment", row.id, outcome=row.status, diagnostic=diagnostic)
    db.commit()
    return row


@router.post("/releases/{key}/verify", response_model=DeploymentRead)
def verify(key: UUID, user: User = Depends(operator), db: Session = Depends(get_db)):
    project = owned(db, user, ci_project())
    row = latest_release(db, project.id)
    if not row or row.id != key or row.status not in ("verified", "unverified"):
        raise HTTPException(409, "Only the latest completed release can be checked")
    row.status, diagnostic = check_release(row)
    event(db, user, "release_health", "deployment", key, outcome=row.status, diagnostic=diagnostic)
    db.commit()
    return row


@router.post("/releases/{key}/rollback", response_model=DeploymentRead)
def rollback(key: UUID, expected: UUID, user: User = Depends(operator), db: Session = Depends(get_db)):
    project = owned(db, user, ci_project())
    if os.getenv("RELEASE_CATALOG") and (not (target := db.get(Deployment, key)) or target.version not in catalog() or not registered(db, project, target.version)):
        raise HTTPException(403, "Target unavailable")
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


@router.post("/ci/claim", response_model=None)
def claim(x_release_token: str = Header(""), db: Session = Depends(get_db)):
    ci_auth(x_release_token)
    project = db.scalar(select(Project).where(Project.id == ci_project()).with_for_update())
    if not project:
        raise HTTPException(404, "No CI project")
    job = latest_release(db, project.id)
    if not job or job.status != "queued":
        return None
    request = db.scalar(select(AuditLog).where(AuditLog.action.in_(("deployment_requested", "rollback_requested")),
                        AuditLog.resource_id == str(job.id)))
    owner = db.get(User, project.owner_id)
    created = job.created_at.replace(tzinfo=timezone.utc) if not job.created_at.tzinfo else job.created_at
    forward = request and request.action == "deployment_requested"
    allowed = deploy_enabled(db, project.id) if forward else rollback_enabled(db, project.id)
    entry = catalog().get(job.version)
    if forward or os.getenv("RELEASE_CATALOG") or len(job.version) == 64:
        allowed = allowed and entry and registered(db, project, job.version)
    if (not allowed or not request or request.user_id != project.owner_id
            or not owner.is_active or owner.role not in (UserRole.ADMIN, UserRole.DEVOPS_ENGINEER)
            or not 0 <= (datetime.now(timezone.utc) - created).total_seconds() <= 300):
        job.status = "cancelled"
    else:
        job.status = "running" if forward else "rolling_back"
    event(db, None, "deployment_claim" if forward else "rollback_claim", "deployment", job.id, outcome=job.status)
    db.commit()
    if job.status == "cancelled":
        return None
    result = DeploymentRead.model_validate(job).model_dump()
    if entry:
        result["candidate"] = entry.model_dump()
    return result

@router.post("/ci/{key}/authorize")
def authorize(key: UUID, version: str, x_release_token: str = Header(""), db: Session = Depends(get_db)):
    """Recheck the specific claim immediately before an isolated staging switch."""
    ci_auth(x_release_token)
    project = db.get(Project, ci_project(), with_for_update=True)
    if not project:
        raise HTTPException(404, "No CI project")
    job = latest_release(db, project.id)
    if (not job or job.id != key or job.version != version or version not in catalog()
            or job.status not in ("running", "rolling_back")):
        raise HTTPException(409, "Stale claim")
    forward = job.status == "running"
    request = db.scalar(select(AuditLog).where(
        AuditLog.resource_id == str(key), AuditLog.user_id == project.owner_id,
        AuditLog.action == ("deployment_requested" if forward else "rollback_requested")))
    owner = db.get(User, project.owner_id)
    allowed = deploy_enabled(db, project.id) if forward else rollback_enabled(db, project.id)
    created = job.created_at.replace(tzinfo=timezone.utc) if not job.created_at.tzinfo else job.created_at
    if (not allowed or not request or not registered(db, project, version) or not owner.is_active
            or owner.role not in (UserRole.ADMIN, UserRole.DEVOPS_ENGINEER)
            or not 0 <= (datetime.now(timezone.utc) - created).total_seconds() <= 300):
        raise HTTPException(403, "Owner approval unavailable")
    if db.scalar(select(AuditLog.id).where(AuditLog.action == "switch_authorized",
                                           AuditLog.resource_id == str(key))):
        raise HTTPException(409, "Authorization already consumed")
    event(db, None, "switch_authorized", "deployment", key, outcome=job.status)
    db.commit()
    return {"authorized": True}


@router.get("/comparison/isolated")
def archived_comparison(user: User = Depends(require_roles(UserRole.ADMIN))):
    """Frozen test evidence is separate from every user's project history."""
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / "evidence" / "comparison.json"
    try:
        return json.loads(path.read_text(encoding="utf8"))
    except (OSError, ValueError):
        raise HTTPException(503, "Isolated report unavailable.") from None


@router.get("/comparison/{pid}")
def comparison(pid: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not db.scalar(select(Project.id).where(Project.id == pid, Project.owner_id == user.id)):
        raise HTTPException(404, "Project not found")
    trials = db.scalars(select(AuditLog).where(
        AuditLog.action == "comparison_trial", AuditLog.resource_type == "project",
        AuditLog.resource_id == str(pid)).order_by(AuditLog.id.desc()).limit(20))
    results = []
    for entry in trials:
        info = entry.details
        results.append(dict(id=entry.id, at=entry.created_at,
            **{k: info[k] for k in ("mode", "batch", "detection_s", "recovery_s", "downtime_s",
                "journeys", "checkout_attempts", "checkout_success", "checkout_ms", "interventions",
                "execution", "incident", "samples", "first_probe_500", "verified")}))
    events = db.execute(select(AuditLog).join(Incident,
        func.replace(cast(Incident.id, String), "-", "") == func.replace(AuditLog.resource_id, "-", "")
    ).where(Incident.project_id == pid, AuditLog.resource_type == "incident",
            AuditLog.action == "investigation_completed").order_by(AuditLog.id.desc()).limit(10))
    investigations = []
    for (row,) in events:
        item = dict(row.details)
        if user.role != UserRole.ADMIN:
            item.pop("logs", None)
        investigations.append(dict(id=row.id, incident=row.resource_id, **item))
    return {"trials":results, "investigations":investigations}
