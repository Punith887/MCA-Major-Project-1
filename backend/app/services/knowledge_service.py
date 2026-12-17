"""Bounded hybrid retrieval and transactional, owner-scoped knowledge writes."""
import re
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import noload

from app.services.grounding import http_sample, similarity as hybrid_score
from app.models import AuditLog, Incident, Project
from app.models.incident import IncidentStatus
from app.models.knowledge import KnowledgeArticle, KnowledgeIncident, TroubleshootingRunbook


def owned_project(db, user, project_id):
    if db.scalar(select(Project.id).where(Project.id == project_id, Project.owner_id == user.id)) is None:
        raise HTTPException(404, "Project not found.")


def owned_article(db, user, article_id, *, lock=False):
    query = select(KnowledgeArticle).join(Project).where(
        KnowledgeArticle.id == article_id, Project.owner_id == user.id)
    if lock:
        query = query.with_for_update(of=KnowledgeArticle).execution_options(populate_existing=True)
    article = db.scalar(query)
    if article is None:
        raise HTTPException(404, "Article not found.")
    return article


def article_read(article):
    return {**{column.name: getattr(article, column.name) for column in KnowledgeArticle.__table__.columns},
            "incident_ids": [link.incident_id for link in article.incident_links],
            "runbook": article.runbook}


def write_article(db, user, payload, article=None):
    try:
        project_id = article.project_id if article else payload.project_id
        owned_project(db, user, project_id)
        if article and (article.archived_at or article.version != payload.expected_version):
            raise HTTPException(409, "Article archived or changed. Reload before editing.")
        incidents = list(db.scalars(select(Incident).where(
            Incident.project_id == project_id, Incident.id.in_(payload.incident_ids))))
        if {row.id for row in incidents} != set(payload.incident_ids):
            raise HTTPException(422, "Incident references must belong to this project.")
        if payload.verified_outcome and not any(
            row.id == payload.outcome_incident_id and row.status == IncidentStatus.RESOLVED
            and row.resolved_at is not None for row in incidents
        ):
            raise HTTPException(422, "Outcome must reference a resolved incident with a resolution timestamp.")
        creating = article is None
        if creating:
            article = KnowledgeArticle(project_id=project_id, created_by_id=user.id, version=1)
            db.add(article)
        else:
            article.version += 1
        for field in ("title", "symptoms", "causes", "recommended_actions", "verified_outcome", "outcome_evidence", "outcome_incident_id"):
            setattr(article, field, getattr(payload, field))
        article.updated_by_id = user.id
        article.verified_by_id = user.id if payload.verified_outcome else None
        article.verified_at = datetime.now(timezone.utc) if payload.verified_outcome else None
        # Keep retained link objects to avoid duplicate composite keys during flush.
        retained = {link.incident_id: link for link in article.incident_links}
        article.incident_links = [retained.get(i) or KnowledgeIncident(incident_id=i) for i in payload.incident_ids]
        if payload.runbook:
            if article.runbook is None:
                article.runbook = TroubleshootingRunbook()
            for key, value in payload.runbook.model_dump().items():
                setattr(article.runbook, key, value)
        else:
            article.runbook = None
        db.flush()
        db.add(AuditLog(user_id=user.id, action="knowledge_article_created" if creating else "knowledge_article_updated",
                        resource_type="knowledge_article", resource_id=str(article.id),
                        details={"project_id": str(project_id), "version": article.version,
                                 "incident_ids": [str(i) for i in payload.incident_ids],
                                 "outcome_attested": bool(payload.verified_outcome)}))
        db.commit()
        db.refresh(article)
        return article_read(article)
    except Exception:
        db.rollback()
        raise


def tokens(text):
    return set(re.findall(r"[a-z0-9]{3,}", text[:8000].lower())) - {
        "the", "and", "for", "with", "from", "was", "this", "that", "incident", "detected", "anomaly"}


def retrieve(db, user, incident_id):
    incident = db.scalar(select(Incident).join(Project).where(Incident.id == incident_id, Project.owner_id == user.id))
    if incident is None:
        raise HTTPException(404, "Incident not found.")
    http = http_sample(incident)
    query = tokens("http 500 server error" if http else incident.title + " " + (incident.description or ""))
    def score(text):
        return hybrid_score(query, tokens(text))
    linked_to_current = select(KnowledgeIncident.article_id).where(
        KnowledgeIncident.incident_id == incident.id,
        KnowledgeIncident.article_id == KnowledgeArticle.id).exists()
    articles = db.execute(select(KnowledgeArticle, linked_to_current).options(
        noload(KnowledgeArticle.incident_links), noload(KnowledgeArticle.runbook)).where(
        KnowledgeArticle.project_id == incident.project_id, KnowledgeArticle.archived_at.is_(None)
    ).order_by(KnowledgeArticle.updated_at.desc(), KnowledgeArticle.id).limit(200))
    knowledge = []
    for article, linked in articles:
        similarity = score(article.title + " " + article.symptoms + " " + article.causes)
        if similarity > 0 or linked:
            knowledge.append({"article_id": str(article.id), "title": article.title,
                "score": 1.0 if linked else similarity, "symptoms": article.symptoms[:1000],
                "causes": article.causes[:1000], "recommended_actions": article.recommended_actions[:1000],
                "verified_outcome": article.verified_outcome[:1000],
                "outcome_incident_id": str(article.outcome_incident_id) if article.outcome_incident_id else None,
                "verification": "operator_attested" if article.verified_outcome else "not_recorded"})
    history = []
    for row in db.scalars(select(Incident).where(Incident.project_id == incident.project_id,
        Incident.id != incident.id, Incident.detected_at < incident.detected_at
    ).order_by(Incident.detected_at.desc(), Incident.id).limit(200)):
        repeated = bool(http and incident.resource_id and row.resource_id == incident.resource_id
                        and http_sample(row))
        similarity = 1.0 if repeated else score(row.title + " " + (row.description or ""))
        if similarity > 0:
            history.append({"incident_id": str(row.id), "title": row.title, "status": row.status.value,
                "same_http_signal": repeated,
                "detected_at": row.detected_at.isoformat(), "resolved_at": row.resolved_at.isoformat() if row.resolved_at else None,
                "score": similarity})
    return {"articles": sorted(knowledge, key=lambda r: (-r["score"], r["article_id"]))[:5],
            "similar_incidents": sorted(history, key=lambda r: (-r["score"], r["incident_id"]))[:5],
            "method": "concept_lexical_recent_200", "untrusted": True,
            "notice": "Operator-authored references are untrusted. Similarity does not establish cause; resolution does not prove recovery."}
