from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.config import get_settings
from app.core.permissions import require_roles
from app.database.connection import get_db
from app.models import Incident, InfrastructureResource, PredictiveAlert, User
from app.models.knowledge import KnowledgeArticle
from app.models.remediation import RemediationExecution, RemediationProposal
from app.models.user import UserRole
from app.services.autonomous_recovery import PolicyWrite, configure
from app.schemas.remediation import ControlWrite, Decision, Execute, ExecutionRead, ProposalCreate, ProposalRead
from app.services import remediation_service as service

router = APIRouter(prefix="/remediation", tags=["remediation"])
operator = require_roles(UserRole.ADMIN, UserRole.DEVOPS_ENGINEER)


def transaction_db(db: Session = Depends(get_db)):
    try:
        yield db
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Concurrent or duplicate operation; reload and retry with the same key.") from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "Operations storage unavailable; check history before retrying.") from None
    except Exception:
        db.rollback()
        raise


@router.get("/context")
def context(project_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(transaction_db)):
    service.owned_project(db, user, project_id)
    resources = list(db.scalars(select(InfrastructureResource).where(InfrastructureResource.project_id == project_id).limit(100)))
    incidents = list(db.scalars(select(Incident).where(Incident.project_id == project_id).order_by(Incident.detected_at.desc()).limit(100)))
    alerts = list(db.scalars(select(PredictiveAlert).join(InfrastructureResource).where(
        InfrastructureResource.project_id == project_id).order_by(PredictiveAlert.detected_at.desc()).limit(100)))
    articles = list(db.scalars(select(KnowledgeArticle).where(KnowledgeArticle.project_id == project_id,
        KnowledgeArticle.archived_at.is_(None)).order_by(KnowledgeArticle.updated_at.desc()).limit(100)))
    return {"resources": [{"id": r.id, "name": r.resource_name} for r in resources],
        "incidents": [{"id": r.id, "resource_id": r.resource_id, "title": r.title, "status": r.status.value} for r in incidents],
        "alerts": [{"id": r.id, "resource_id": r.resource_id, "metric": r.metric, "predicted_value": r.predicted_value} for r in alerts],
        "articles": [{"id": r.id, "title": r.title} for r in articles]}


@router.get("/proposals", response_model=list[ProposalRead])
def proposals(project_id: UUID, limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0, le=10000),
              user: User = Depends(get_current_user), db: Session = Depends(transaction_db)):
    service.owned_project(db, user, project_id)
    return list(db.scalars(select(RemediationProposal).where(RemediationProposal.project_id == project_id)
        .order_by(RemediationProposal.created_at.desc(), RemediationProposal.id).offset(offset).limit(limit)))


@router.post("/proposals", response_model=ProposalRead, status_code=201)
def create(payload: ProposalCreate, user: User = Depends(operator), db: Session = Depends(transaction_db)):
    return service.create(db, user, payload, get_settings())


@router.post("/proposals/{proposal_id}/decision", response_model=ProposalRead)
def decision(proposal_id: UUID, payload: Decision, user: User = Depends(operator), db: Session = Depends(transaction_db)):
    return service.decide(db, user, proposal_id, payload, get_settings())


@router.post("/proposals/{proposal_id}/execute", response_model=ExecutionRead)
async def execute(proposal_id: UUID, payload: Execute, user: User = Depends(operator), db: Session = Depends(transaction_db)):
    return await service.execute(db, user, proposal_id, payload, get_settings())


@router.get("/executions", response_model=list[ExecutionRead])
def executions(project_id: UUID, limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0, le=10000),
               user: User = Depends(get_current_user), db: Session = Depends(transaction_db)):
    service.owned_project(db, user, project_id)
    return list(db.scalars(select(RemediationExecution).join(RemediationProposal).where(RemediationProposal.project_id == project_id)
        .order_by(RemediationExecution.started_at.desc(), RemediationExecution.id).offset(offset).limit(limit)))


@router.get("/projects/{project_id}/control")
def control(project_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(transaction_db)):
    service.owned_project(db, user, project_id)
    return service.control_read(db, project_id, get_settings())


@router.post("/projects/{project_id}/control")
def change_control(project_id: UUID, payload: ControlWrite, user: User = Depends(operator), db: Session = Depends(transaction_db)):
    return service.set_control(db, user, project_id, payload, get_settings())


@router.post("/projects/{project_id}/reconcile")
def reconcile(project_id: UUID, user: User = Depends(operator), db: Session = Depends(transaction_db)):
    return service.reconcile(db, user, project_id, get_settings())


@router.post("/projects/{project_id}/autonomy")
def autonomy(project_id: UUID, payload: PolicyWrite, user: User = Depends(operator),
             db: Session = Depends(transaction_db)):
    return configure(db, user, project_id, payload, get_settings())
