"""Browser acceptance with the archived measurements and isolated test DB."""
import threading
import time
from core_browser import app, uvicorn, sync_playwright, expect, conftest
from app.models import AuditLog, User

with conftest.TestingSessionLocal() as db:
    db.add(AuditLog(user_id=db.query(User).one().id, action="historical", resource_type="user"))
    db.commit()
server = uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=8000,access_log=False))
threading.Thread(target=server.run,daemon=True).start()
time.sleep(2)
base = "http://127.0.0.1:8000"
with sync_playwright() as pw:
    browser = pw.chromium.launch(args=["--disable-dev-shm-usage"])
    page = browser.new_page()
    page.set_default_timeout(15000)
    page.goto(base+"/login")
    page.locator("input[type=email]").fill("demo@example.com")
    page.locator("input[type=password]").fill("DemoOnly-Local-12345")
    page.locator("button[type=submit]").click()
    page.wait_for_url(base+"/")
    page.goto(base+"/operations")
    page.get_by_text("View isolated GCP comparison").click()
    page.get_by_text("19/23 journeys").wait_for()
    page.get_by_text("11/23 journeys").wait_for()
    page.get_by_text("Archived investigation",exact=False).click()
    page.get_by_text("3 HTTP errors in 6 log events").wait_for()
    page.set_viewport_size({"width":390,"height":844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    headers = {"Authorization":"Bearer "+page.evaluate("localStorage.aiops_access_token")}
    api = page.request
    audit = base+"/api/management/audit?action="
    assert api.get(audit+"historical",headers=headers).json()[0]["actor_source"] == "unknown"
    res = api.post(base+"/api/projects",headers=headers,data={"name":"Evidence"})
    assert res.ok
    pid = res.json()["id"]
    assert api.get(audit+"project_created",headers=headers).json()[0]["actor_source"] == "account"
    assert api.get(base+"/api/management/comparison/"+pid,headers=headers).json()["trials"] == []
    api.post(base+"/api/auth/register",data=dict(email="other@example.com",password="Isolation-only-123",full_name="Second user"))
    result = api.post(base+"/api/auth/login",form=dict(username="other@example.com",password="Isolation-only-123"))
    other = {"Authorization":"Bearer "+result.json()["access_token"]}
    assert api.get(base+"/api/management/comparison/isolated",headers=other).status == 403
    assert api.get(base+"/api/management/comparison/"+pid,headers=other).status == 404
    print("PASS archived comparison, mobile width, investigation evidence, attribution, tenant isolation")
    browser.close()
