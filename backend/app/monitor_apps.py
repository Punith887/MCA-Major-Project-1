"""One scheduled read-only HTTP probe per registered binding. No Docker access."""
from datetime import datetime, timezone
from time import monotonic
from app.services.project_preferences import preferences
from sqlalchemy import select

from app.api.routes.management import probe, save_sample, targets
from app.database.connection import SessionLocal
from app.models import InfrastructureResource


def collect(db):
    catalog = targets()
    rows = db.scalars(select(InfrastructureResource).where(
        InfrastructureResource.resource_type == "docker_health")).all()
    for row in rows:
        revision, policy = preferences(db, row.project_id)
        if revision and row.updated_at and (datetime.now(timezone.utc) -
                row.updated_at.replace(tzinfo=timezone.utc)).total_seconds() < policy.interval_seconds:
            continue
        start = monotonic()
        matches = [t for t in catalog if t.project == row.project_id
                   and row.resource_name == t.service + ":" + t.runtime]
        healthy = len(matches) == 1 and matches[0].matches(probe(matches[0].health))
        save_sample(db, row, healthy, None, round((monotonic() - start) * 1000))
        db.commit()


if __name__ == "__main__":
    with SessionLocal() as session:
        collect(session)
