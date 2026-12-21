"""Disposable browser registration, revocation, expiration and telemetry checks."""
import json
import sys
import time
import threading
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import UUID
from core_browser import app, uvicorn, sync_playwright
from app.core.security import create_access_token
from fastapi.testclient import TestClient

sample = json.load(sys.stdin)
assert sample["samples"]
assert time.time() - datetime.fromisoformat(sample["samples"][-1]["timestamp"]).timestamp() < 60
server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8000, access_log=False))
threading.Thread(target=server.run, daemon=True).start()
for _ in range(100):
    if server.started:
        break
    time.sleep(.1)
base = "http://127.0.0.1:8000"
with sync_playwright() as pw:
    browser = pw.chromium.launch(args=["--disable-dev-shm-usage"])
    page = browser.new_page()
    page.set_default_timeout(15000)
    page.route("**/api/monitoring/host-metrics**", lambda r:r.fulfill(json=sample))
    page.goto(base+"/register")
    page.locator("input[autocomplete=name]").fill("Session Review")
    page.locator("input[type=email]").fill("review@example.org")
    for field in page.locator("input[type=password]").all():
        field.fill("Review-only-12345!")
    page.locator("button[type=submit]").click()
    page.wait_for_url(base+"/login")
    page.locator("input[type=email]").fill("review@example.org")
    page.locator("input[type=password]").fill("Review-only-12345!")
    page.locator("button[type=submit]").click()
    page.wait_for_url(base+"/")
    page.get_by_text("Live Node Exporter telemetry").first.wait_for()
    # Preserve real sample timestamps but withhold the most recent three minutes.
    sample["samples"] = sample["samples"][:-12]
    assert sample["samples"]
    page.reload()
    page.get_by_text("Host telemetry is stale",exact=False).first.wait_for()
    print("PASS live host capture and stale sample rejection")
    headers = {"Authorization":"Bearer "+page.evaluate("localStorage.aiops_access_token")}
    api = page.request
    uid = api.get(base+"/api/auth/me",headers=headers).json()["id"]
    client = TestClient(app)
    token = client.post("/api/auth/login",data=dict(username="demo@example.com",password="DemoOnly-Local-12345")).json()["access_token"]
    for expected, role in (("viewer","devops_engineer"),("devops_engineer","viewer")):
        res = client.put("/api/management/users/"+uid,json=dict(role=role,expected=expected),
                         headers={"Authorization":"Bearer "+token})
        assert res.is_success, res.text
        assert api.get(base+"/api/auth/me",headers=headers).json()["role"] == role
    page.get_by_label("Sign out").first.click()
    page.wait_for_url(base+"/login")
    assert not page.evaluate("localStorage.aiops_access_token")
    with patch("app.core.security.datetime") as clock:
        clock.now.return_value = datetime.now(timezone.utc)-timedelta(days=30)
        expired = create_access_token(UUID(uid))
    page.evaluate("v => localStorage.setItem('aiops_access_token',v)",expired)
    page.goto(base+"/settings")
    page.wait_for_url(base+"/login")
    assert not page.evaluate("localStorage.aiops_access_token")
    print("PASS registration, role revocation, signout and expired session")
    browser.close()
