"""Mobile integration checks in the network-isolated test fixture."""
import threading
import time
from core_browser import app, uvicorn, sync_playwright

server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8000, access_log=False))
threading.Thread(target=server.run, daemon=True).start()
time.sleep(2)
base = "http://127.0.0.1:8000"
with sync_playwright() as pw:
    browser = pw.chromium.launch(args=["--disable-dev-shm-usage"])
    page = browser.new_page(viewport={"width":360,"height":800})
    page.goto(base+"/login")
    page.locator("input[type=email]").fill("demo@example.com")
    page.locator("input[type=password]").fill("DemoOnly-Local-12345")
    page.locator("button[type=submit]").click()
    page.wait_for_url(base+"/")
    page.get_by_label("Open navigation").click()
    page.get_by_label("Close navigation").click()
    overflow = []
    for route in ("", "monitoring", "logs", "anomalies", "predictions", "incidents",
                  "ai-insights", "knowledge", "operations", "deployments", "audit", "settings"):
        page.goto(base+"/"+route)
        page.wait_for_load_state("networkidle")
        assert page.url == base+"/"+route
        for width in (360,768):
            page.set_viewport_size({"width":width,"height":800})
            page.wait_for_timeout(150)
            delta = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
            if delta:
                overflow.append((route,width,delta))
    assert not overflow, overflow
    print("PASS navigation and 24 responsive route widths")
    browser.close()
