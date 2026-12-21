"""Run once with a contemporaneous metrics_read.py capture on stdin."""
import json
import sys
import threading
import time
from contextlib import nullcontext
from datetime import datetime
from core_browser import conftest, app, uvicorn, sync_playwright
from app.api.dependencies import get_prometheus_client
from app.core.config import get_settings
from app.models import Project, InfrastructureResource
from app.services.automatic_prediction import AutomaticPredictor, latest, SUCCESS, FAILURE
from ai_engine.anomaly_detector import MetricObservation

capture = json.load(sys.stdin)
name = "minishop:"+capture["current"]["container_id"]
samples = [MetricObservation(timestamp=datetime.fromisoformat(t),features=f) for t,f in capture["history"]]


class Replay:
    def query_container_metrics(self):
        return [capture["current"]]

    def query_container_history(self, resource, **kwargs):
        assert resource == name
        return samples

    def _get_json(self, path, params):
        assert path == "/api/v1/query"
        return capture["limits"][params["query"]]

    def close(self):
        pass


with conftest.TestingSessionLocal() as db:
    project = db.query(Project).one()
    row = InfrastructureResource(project_id=project.id, resource_type="docker_container",
                                 resource_name=name, prometheus_job="docker-containers")
    db.add(row)
    db.commit()
    rid = row.id
    pid = str(project.id)

app.dependency_overrides[get_prometheus_client] = Replay
server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8000, access_log=False))
threading.Thread(target=server.run,daemon=True).start()
for _ in range(100):
    if server.started:
        break
    time.sleep(.1)
base = "http://127.0.0.1:8000"
with sync_playwright() as pw:
    browser = pw.chromium.launch(args=["--disable-dev-shm-usage"])
    page = browser.new_page()
    page.goto(base+"/login")
    page.locator("input[type=email]").fill("demo@example.com")
    page.locator("input[type=password]").fill("DemoOnly-Local-12345")
    page.locator("button[type=submit]").click()
    page.wait_for_url(base+"/")
    headers = {"Authorization":"Bearer "+page.evaluate("localStorage.aiops_access_token")}
    api = page.request
    page.goto(base+"/anomalies")
    with page.expect_response(lambda r: "/anomalies/detect" in r.url) as res:
        page.locator("main button").filter(has_text="Detect").first.click()
    assert res.value.ok, res.value.text()
    page.reload()
    persisted = api.get(base+"/api/anomalies",headers=headers).json()
    assert persisted and all(x["resource_id"] == str(rid) for x in persisted)
    print("PASS browser detection persisted",len(persisted),"from",len(samples),"samples")
    settings = get_settings()
    settings.predictive_monitor_resource_id = rid
    settings.predictive_monitor_enabled = True
    config = base+"/api/management/preferences/"+pid+"?expected=0"
    assert api.put(config, data=dict(prediction_seconds=625),headers=headers).ok
    url = base+"/api/predictions/automatic/"
    result = api.post(url+"config",data=dict(enabled=True,resource_id=str(rid)),headers=headers)
    assert result.ok, result.text()
    assert api.get(url+"status",headers=headers).json()["interval_seconds"] == 625
    worker = AutomaticPredictor(conftest.test_engine,conftest.TestingSessionLocal,Replay,settings,
                                lease=lambda:nullcontext(True))
    worker.tick()
    with conftest.TestingSessionLocal() as db:
        event = latest(db,rid,[SUCCESS,FAILURE])
        assert event.action == SUCCESS, event.details["error"]
        key = event.id
    worker.tick()
    with conftest.TestingSessionLocal() as db:
        assert latest(db,rid,[SUCCESS,FAILURE]).id == key
    print("PASS automatic forecast persistence and early tick suppression")
    browser.close()
