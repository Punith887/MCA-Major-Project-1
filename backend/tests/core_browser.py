"""Run with the disposable e2e_app fixture and a Vite build using /api."""
import csv
import threading
import time
from pathlib import Path

import uvicorn
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import sync_playwright, expect

from sqlalchemy import create_engine
import conftest

# Concurrent browser requests need independent SQLite connections.
conftest.test_engine = create_engine("sqlite:////tmp/core-browser.db")
conftest.TestingSessionLocal.configure(bind=conftest.test_engine)
from e2e_app import app

dist = Path("/web/dist")
app.mount("/assets", StaticFiles(directory=dist / "assets"))


@app.get("/{path:path}")
def index(path: str):
    return FileResponse(dist / "index.html")


if __name__ == "__main__":
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8000, access_log=False))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(.1)
    assert server.started
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--disable-dev-shm-usage"])
        expect.set_options(timeout=20000)
        page = browser.new_page()
        failures = []
        page.on("response", lambda r: failures.append((r.status, r.url)) if r.status >= 500 else None)
        base = "http://127.0.0.1:8000"
        page.goto(base + "/login")
        page.locator("input[type=email]").fill("demo@example.com")
        page.locator("input[type=password]").fill("DemoOnly-Local-12345")
        page.locator("button[type=submit]").click()
        page.wait_for_url(base + "/")
        page.goto(base + "/settings")
        page.get_by_label("Display name").fill("Core Operator")
        with page.expect_navigation():
            page.get_by_text("Save profile").click()
        expect(page.get_by_label("Display name")).to_have_value("Core Operator")
        page.get_by_label("Project name").fill("Core Project")
        page.get_by_text("Save project").click()
        expect(page.locator("option", has_text="Core Project").first).to_be_attached()
        page.reload()
        expect(page.get_by_label("Project name")).to_have_value("Core Project")
        page.goto(base + "/audit")
        page.get_by_label("Action", exact=True).fill("project_updated")
        page.get_by_text("Search", exact=True).click()
        expect(page.locator("article")).to_have_count(1)
        with page.expect_download() as download:
            page.get_by_text("Export page as CSV").click()
        with download.value.path().open() as stream:
            row, = csv.DictReader(stream)
            assert row["project_id"] and row["actor"] == "Core Operator"
            assert row["action"] == "project_updated" and row["outcome"] == "saved"
        page.goto(base + "/knowledge")
        page.get_by_text("New article").click()
        for i, value in enumerate(["Core review", "Slow response", "Queue delay", "Review metrics"]):
            page.locator("textarea[required]").nth(i).fill(value)
        page.get_by_text("Save article").click()
        page.get_by_text("Edit article").click()
        page.locator("textarea[required]").first.fill("Updated core review")
        page.get_by_text("Save article").click()
        page.get_by_text("Article saved.").wait_for()
        page.reload()
        page.get_by_text("Updated core review", exact=True).first.click()
        page.once("dialog", lambda dialog: dialog.accept())
        page.get_by_text("Archive article").click()
        page.get_by_text("Article archived.").wait_for()
        print("PASS knowledge create, edit, reload and archive")
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        for route in ("", "monitoring", "logs", "anomalies", "predictions", "incidents",
                      "ai-insights", "knowledge", "operations", "deployments", "audit", "settings"):
            page.goto(base + "/" + route)
            page.wait_for_load_state("networkidle")
            assert page.url == base + "/" + route and page.locator("main").inner_text().strip(), route
        assert not errors, errors
        # Prometheus is intentionally unreachable in the network-free fixture.
        offline = {base + "/api/" + path for path in (
            "monitoring/host-metrics", "monitoring/container-metrics", "predictions/host")}
        unexpected = [(code, url) for code, url in failures
                      if code != 503 or url.split("?")[0] not in offline]
        assert not unexpected, unexpected
        print("PASS protected route rendering")
        browser.close()
        print("PASS login, profile, project, reload, audit filter and CSV")
