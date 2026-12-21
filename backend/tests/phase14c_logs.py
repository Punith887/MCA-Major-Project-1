"""Check the empty and unbound source states with an isolated blank Loki."""
import threading
import time
from core_browser import conftest, app, uvicorn, sync_playwright
from app.models import Project, InfrastructureResource
from app.core.config import get_settings

with conftest.TestingSessionLocal() as db:
    r = InfrastructureResource(project_id=db.query(Project).one().id,
                               resource_name="isolated-logs", resource_type="docker_health")
    db.add(r)
    db.commit()
    get_settings().log_source_resources = {"backend":r.id}
    get_settings().log_search_enabled = True

server = uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=8000,access_log=False))
threading.Thread(target=server.run,daemon=True).start()
time.sleep(2)
base = "http://127.0.0.1:8000"
with sync_playwright() as pw:
    browser = pw.chromium.launch(args=["--disable-dev-shm-usage"])
    page = browser.new_page()
    page.set_default_timeout(12000)
    page.goto(base+"/login")
    page.locator("input[type=email]").fill("demo@example.com")
    page.locator("input[type=password]").fill("DemoOnly-Local-12345")
    page.locator("button[type=submit]").click()
    page.wait_for_url(base+"/")
    with page.expect_response(lambda r: "/api/logs?" in r.url) as found:
        page.goto(base+"/logs")
    assert found.value.ok, found.value.status
    page.get_by_text("No logs match the selected filters.").wait_for()
    page.locator("label").filter(has_text="Service").locator("select").select_option("minishop")
    page.locator("button.md\\:col-start-5").click()
    page.get_by_text("Log source unavailable").wait_for()
    print("PASS blank Loki and unbound source UI")
    browser.close()
