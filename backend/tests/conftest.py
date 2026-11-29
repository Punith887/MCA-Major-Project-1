import os

os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["SECRET_KEY"] = "test-only-secret-key-not-for-production"
os.environ["GEMINI_API_KEY"] = ""
os.environ["INSIGHT_PROVIDER"] = "deterministic"

import pytest
import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.base import Base
from app.database.connection import get_db
from app.main import app
from app.models import (
    Anomaly,
    AuditLog,
    Deployment,
    Incident,
    InfrastructureResource,
    Project,
    User,
)

test_engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(
    bind=test_engine,
    autoflush=False,
    expire_on_commit=False,
)


@pytest.fixture(autouse=True)
def block_live_gemini(monkeypatch):
    """Even tests with fake configured keys cannot contact the real Gemini API."""
    sync_request = httpx.HTTPTransport.handle_request
    async_request = httpx.AsyncHTTPTransport.handle_async_request

    def guarded_sync(self, request):
        if request.url.host == "generativelanguage.googleapis.com":
            pytest.fail("Live Gemini requests are forbidden in tests")
        return sync_request(self, request)

    async def guarded_async(self, request):
        if request.url.host == "generativelanguage.googleapis.com":
            pytest.fail("Live Gemini requests are forbidden in tests")
        return await async_request(self, request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", guarded_sync)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", guarded_async)


@pytest.fixture()
def client():
    Base.metadata.create_all(bind=test_engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=test_engine)
