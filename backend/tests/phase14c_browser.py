"""Additional Phase 14C checks. Only for a fresh, isolated test container."""
import csv
import threading
import time

from core_browser import app, conftest, sync_playwright, expect, uvicorn
from app.models import Project, Incident
from app.models.incident import IncidentSeverity

with conftest.TestingSessionLocal() as db:
    project = db.query(Project).one()
    pid = str(project.id)
    db.add(Incident(project_id=project.id, title="Lifecycle test", severity=IncidentSeverity.HIGH))
    db.commit()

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
    page.set_default_timeout(12000)
    expect.set_options(timeout=12000)
    page.goto(base + "/login")
    page.locator("input[type=email]").fill("demo@example.com")
    page.locator("input[type=password]").fill("DemoOnly-Local-12345")
    page.locator("button[type=submit]").click()
    page.wait_for_url(base + "/")
    headers = {"Authorization": "Bearer " + page.evaluate("localStorage.aiops_access_token")}
    api = page.request
    page.goto(base + "/settings")
    page.get_by_label("Minimum interval", exact=False).fill("15")
    page.get_by_label("Latency warning", exact=False).fill("125")
    page.locator("input[name=local]").check()
    with page.expect_response(lambda r: "/preferences/" in r.url and r.request.method == "PUT") as saved:
        page.get_by_text("Save policies").click()
    assert saved.value.ok, saved.value.text()
    page.reload()
    expect(page.locator("input[name=local]")).to_be_checked()
    expect(page.locator("input[name=latency]")).to_have_value("125")
    print("PASS settings reload")
    page.goto(base + "/monitoring")
    page.locator("#project-name").fill("New concurrency project")
    with page.expect_response(lambda r: "/api/projects" in r.url and r.request.method == "POST") as created:
        page.get_by_role("button", name="Create project").click()
    assert created.value.ok, created.value.text()
    record = created.value.json()
    path = base + "/api/management/projects/" + record["id"]
    edit = dict(name="Renamed", description=None, expected_name=record["name"], expected_description=record["description"])
    assert api.put(path, data=edit, headers=headers).ok
    assert api.put(path, data=edit, headers=headers).status == 409
    print("PASS project creation and conflicting edit")
    page.goto(base + "/incidents")
    page.get_by_text("Lifecycle test", exact=True).first.click()
    page.once("dialog", lambda d: d.accept())
    page.get_by_role("button", name="Acknowledge", exact=True).click()
    page.get_by_text("Incident acknowledged successfully.").wait_for()
    page.once("dialog", lambda d: d.accept())
    page.get_by_role("button", name="Resolve incident").click()
    page.get_by_role("button", name="Resolve incident").wait_for(state="hidden")
    with conftest.TestingSessionLocal() as db:
        incident = db.query(Incident).one()
        assert incident.resolved_at and incident.acknowledged_at
    print("PASS incident transitions")
    for i in range(51):
        edit.update(expected_name=edit["name"], name="Review " + str(i))
        assert api.put(path, data=edit, headers=headers).ok
    page.goto(base + "/audit")
    page.get_by_label("Action", exact=True).fill("project_updated")
    page.get_by_text("Search", exact=True).click()
    page.get_by_text("Older", exact=True).click()
    expect(page.locator("article")).to_have_count(2)
    with page.expect_download() as download:
        page.get_by_text("Export all filtered events").click()
    with download.value.path().open() as stream:
        rows = list(csv.DictReader(stream))
    assert len({r["id"] for r in rows}) == len(rows) == 52
    assert all(r["project_id"] == record["id"] for r in rows)
    print("PASS 52 filtered audit events from second page")
    article = dict(title="Lifecycle notes", symptoms="Delay", causes="Queue",
                   recommended_actions="Check queue", project_id=pid, incident_ids=[str(incident.id)])
    kb = base+"/api/knowledge/articles"
    response = api.post(kb, data=article, headers=headers)
    assert response.ok, response.text()
    url = kb+"/"+response.json()["id"]
    assert api.get(url, headers=headers).json()["incident_ids"] == article["incident_ids"]
    account = dict(full_name="Other user",email="other@example.com",password="Isolated-check-123!")
    assert api.post(base+"/api/auth/register", data=account).ok
    login = api.post(base+"/api/auth/login", form=dict(username=account["email"],password=account["password"]))
    other = {"Authorization":"Bearer "+login.json()["access_token"]}
    assert api.get(url, headers=other).status == 404
    assert not api.get(base+"/api/management/audit?project="+pid, headers=other).json()
    assert api.get(base+"/api/dashboard/overview", headers=other).json()["open_incidents"] == 0
    print("PASS article incident link, registration, cross-account KB and audit denial")
    browser.close()
