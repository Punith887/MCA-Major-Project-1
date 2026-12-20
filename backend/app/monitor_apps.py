"""One scheduled read-only HTTP probe per registered binding. No Docker access."""
from sqlalchemy import select

from app.api.routes.management import probe, save_sample, targets
from app.database.connection import SessionLocal
from app.models import InfrastructureResource


def collect(db):
    catalog = targets()
    rows = db.scalars(select(InfrastructureResource).where(
        InfrastructureResource.resource_type == "docker_health")).all()
    for row in rows:
        matches = [t for t in catalog if t.project == row.project_id
                   and row.resource_name == t.service + ":" + t.runtime]
        healthy = len(matches) == 1 and probe(matches[0].health).get("container_id") == matches[0].runtime
        save_sample(db, row, healthy, None)
        db.commit()


if __name__ == "__main__":
    with SessionLocal() as session:
        collect(session)
