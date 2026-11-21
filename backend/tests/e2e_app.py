"""Loopback-only manual/browser test fixture; never deploy this module.

Uses the existing test database (in-memory SQLite) and real local Prometheus.
No production credentials, PostgreSQL connection or migrations are used.
"""
import os

os.environ["CORS_ORIGINS"] = "http://127.0.0.1:5174"

from conftest import Base, TestingSessionLocal, app, get_db, test_engine
from app.api.dependencies import get_prometheus_client
from app.core.security import hash_password
from app.models.user import User, UserRole
from app.models.project import Project
from app.services.prometheus_service import PrometheusClient

Base.metadata.create_all(test_engine)
with TestingSessionLocal() as db:
    user = User(full_name="Isolated Demo Operator", email="demo@example.com",
                hashed_password=hash_password("DemoOnly-Local-12345"), role=UserRole.ADMIN)
    db.add(user)
    db.flush()
    db.add(Project(name="Isolated live monitoring demo", owner_id=user.id))
    db.commit()


def isolated_db():
    with TestingSessionLocal() as db:
        yield db


def live_prometheus():
    client = PrometheusClient("http://127.0.0.1:9090")
    try:
        yield client
    finally:
        client.close()


app.dependency_overrides[get_db] = isolated_db
app.dependency_overrides[get_prometheus_client] = live_prometheus
