from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.permissions import require_roles
from app.database.connection import get_db
from app.models import AuditLog
from app.models.knowledge import KnowledgeArticle
from app.models.user import User, UserRole
from app.schemas.knowledge import ArticleCreate, ArticleEdit, ArticleRead, ArchiveWrite
from app.services.knowledge_service import article_read, owned_article, owned_project, retrieve, write_article

router = APIRouter(prefix="/knowledge", tags=["knowledge"])
writer = require_roles(UserRole.ADMIN, UserRole.DEVOPS_ENGINEER)


@router.get("/articles", response_model=list[ArticleRead])
def search(project_id: UUID, q: str = Query(default="", max_length=200),
           status: Literal["active", "archived", "all"] = "active",
           has_runbook: bool | None = None, limit: int = Query(default=20, ge=1, le=100),
           offset: int = Query(default=0, ge=0, le=10000),
           user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    owned_project(db, user, project_id)
    query = select(KnowledgeArticle).where(KnowledgeArticle.project_id == project_id)
    if status != "all":
        query = query.where(KnowledgeArticle.archived_at.is_(None) if status == "active" else KnowledgeArticle.archived_at.is_not(None))
    if has_runbook is not None:
        query = query.where(KnowledgeArticle.runbook.has() if has_runbook else ~KnowledgeArticle.runbook.has())
    if q.strip():
        # Literal substring search: user %/_ characters are not SQL wildcards.
        query = query.where(or_(*(field.icontains(q.strip(), autoescape=True) for field in (
            KnowledgeArticle.title, KnowledgeArticle.symptoms, KnowledgeArticle.causes,
            KnowledgeArticle.recommended_actions, KnowledgeArticle.verified_outcome))))
    return [article_read(row) for row in db.scalars(query.order_by(
        KnowledgeArticle.updated_at.desc(), KnowledgeArticle.id).offset(offset).limit(limit))]


@router.get("/incidents/{incident_id}/related")
def related(incident_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return retrieve(db, user, incident_id)


@router.get("/articles/{article_id}", response_model=ArticleRead)
def read(article_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return article_read(owned_article(db, user, article_id))


@router.post("/articles", response_model=ArticleRead, status_code=201)
def create(payload: ArticleCreate, user: User = Depends(writer), db: Session = Depends(get_db)):
    return write_article(db, user, payload)


@router.patch("/articles/{article_id}", response_model=ArticleRead)
def edit(article_id: UUID, payload: ArticleEdit, user: User = Depends(writer), db: Session = Depends(get_db)):
    return write_article(db, user, payload, owned_article(db, user, article_id, lock=True))


@router.post("/articles/{article_id}/archive", response_model=ArticleRead)
def archive(article_id: UUID, payload: ArchiveWrite, user: User = Depends(writer), db: Session = Depends(get_db)):
    try:
        article = owned_article(db, user, article_id, lock=True)
        if article.version != payload.expected_version or article.archived_at:
            raise HTTPException(409, "Article archived or changed. Reload before archiving.")
        article.archived_at = datetime.now(timezone.utc)
        article.updated_by_id = user.id
        article.version += 1
        db.add(AuditLog(user_id=user.id, action="knowledge_article_archived", resource_type="knowledge_article",
                        resource_id=str(article.id), details={"project_id": str(article.project_id), "version": article.version}))
        db.commit()
        db.refresh(article)
        return article_read(article)
    except Exception:
        db.rollback()
        raise
