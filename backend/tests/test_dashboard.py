from sqlalchemy import select

from app.models import User, Project, InfrastructureResource
from app.models.infrastructure_resource import ResourceStatus
from conftest import TestingSessionLocal
from test_api import register, login


def test_dashboard_counts_real_owned_records_without_promoting_unknown(client):
    register(client)
    register(client, email="other@example.com")
    headers = {"Authorization": "Bearer " + login(client).json()["access_token"]}
    with TestingSessionLocal() as db:
        owner = db.scalar(select(User).where(User.email == "student@example.com"))
        other = db.scalar(select(User).where(User.email == "other@example.com"))
        own = Project(owner_id=owner.id, name="Owned")
        foreign = Project(owner_id=other.id, name="Foreign")
        db.add_all([own, foreign])
        db.flush()
        for project, status in [(own, ResourceStatus.UNKNOWN), (own, ResourceStatus.HEALTHY),
                                (own, ResourceStatus.WARNING), (foreign, ResourceStatus.CRITICAL)]:
            db.add(InfrastructureResource(project_id=project.id, resource_name=status.value,
                                          resource_type="docker_container", status=status))
        db.commit()
    response = client.get("/api/dashboard/overview", headers=headers)
    assert response.status_code == 200
    result = response.json()
    assert result["total_monitored_resources"] == 3
    assert result["healthy_resources"] == 1
    assert result["warning_resources"] == 1
    assert result["critical_resources"] == 0
    assert result["data_source"] == "database"
    assert result["monitoring_connected"] is False
