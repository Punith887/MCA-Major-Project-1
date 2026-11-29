"""Lightweight suite, runnable without importing monitoring or the ML stack."""
import os

import httpx
import pytest

os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["SECRET_KEY"] = "test-only-secret-key-not-for-production"
os.environ["GEMINI_API_KEY"] = ""
os.environ["INSIGHT_PROVIDER"] = "deterministic"
os.environ["LOCAL_EXPLANATION_MODEL"] = ""


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("Real HTTP transport is forbidden in insight tests")

    async def async_blocked(*args, **kwargs):
        blocked()

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", blocked)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", async_blocked)
