"""Isolated checks for a disposable Loki, project policies, sampling and RBAC."""
import json
import os
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
from fastapi.testclient import TestClient
from e2e_app import app, TestingSessionLocal
from app.core.config import get_settings
from app.monitor_apps import collect

client = TestClient(app)
login = client.post("/api/auth/login", data={"username":"demo@example.com","password":"DemoOnly-Local-12345"})
client.headers["Authorization"] = "Bearer "+login.json()["access_token"]
pid = client.get("/api/projects").json()[0]["id"]
pref = "/api/management/preferences/"+pid
policy = dict(interval_seconds=15, latency_ms=50, prediction_seconds=650, local_only=True, lock_stop=True)
for key, value in (("latency_ms",49), ("interval_seconds",14), ("prediction_seconds",3601)):
    assert client.put(pref+"?expected=0", json={**policy,key:value}).status_code == 422
assert client.put(pref+"?expected=0",json=policy).status_code == 409
control = "/api/remediation/projects/"+pid+"/control"
res = client.post(control,json=dict(disabled=True,expected_version=0))
assert res.is_success, res.text
assert client.put(pref+"?expected=0",json=policy).is_success
assert client.post(control,json=dict(disabled=False,expected_version=1)).status_code == 409
assert client.get(control).json()["disabled"]
assert client.get(pref).json()["values"] == policy
assert client.get("/api/management/audit",params=dict(project=pid,action="remediation_control_changed")).json()[0]["outcome"] == "STOP active"
print("PASS policy bounds, persisted STOP lock, historical control attribution")

runtime = secrets.token_hex(32)


class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        time.sleep(.09)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(dict(container_id=runtime,status="ok")).encode())


httpd = HTTPServer(("127.0.0.1", 0), Health)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
os.environ["DOCKER_MONITORS"] = json.dumps([dict(project=pid,service="slowcheck",runtime=runtime,
    health="http://127.0.0.1:"+str(httpd.server_port)+"/")])
bound = client.post("/api/management/applications/"+pid+"/slowcheck/"+runtime)
assert bound.is_success, bound.text
rid = bound.json()["id"]
with TestingSessionLocal() as db:
    collect(db)
assert len(client.get("/api/management/audit?action=application_checked").json()) == 1
time.sleep(15.1)
with TestingSessionLocal() as db:
    collect(db)
assert client.get("/api/dashboard/overview").json()["warning_resources"] == 1
assert client.get("/api/management/applications").json()[0]["status"] == "warning"
httpd.shutdown()
print("PASS real HTTP registration, interval suppression, scheduled warning and dashboard count")

settings = get_settings()
from uuid import UUID
settings.log_source_resources = {"backend":UUID(rid)}
settings.log_search_enabled = True
now = datetime.now(timezone.utc)
event = dict(event_id=secrets.token_hex(16),service="backend",level="INFO",message="Phase14C application check completed")
push = httpx.post(settings.loki_url+"/loki/api/v1/push",json={"streams":[{"stream":{"source":"backend"},
    "values":[[str(time.time_ns()),json.dumps(event)]]}]})
assert push.status_code == 204, push.status_code
time.sleep(1)
params = dict(project_id=pid,source="backend",start=(now-timedelta(minutes=2)).isoformat(),
              end=datetime.now(timezone.utc).isoformat())
response = client.get("/api/logs", params=params)
assert response.is_success and response.json()["events"][0]["event_id"] == event["event_id"], response.text
assert client.get("/api/logs", params={**params,"search":"absent"}).json()["events"] == []
assert client.get("/api/logs", params={**params,"source":"minishop"}).status_code == 404
account = dict(full_name="Viewer",email="viewer@example.com",password="Viewer-session-123!")
client.post("/api/auth/register",json=account)
result = client.post("/api/auth/login",data=dict(username=account["email"],password=account["password"]))
client.headers["Authorization"] = "Bearer "+result.json()["access_token"]
assert client.get("/api/logs",params=params).status_code == 403
assert client.post("/api/anomalies/detect",json=dict(resource_id=rid)).status_code == 403
assert client.get("/api/dashboard/overview").json()["warning_resources"] == 0
assert client.put(pref+"?expected=0",json=policy).status_code == 403
print("PASS Loki push, retrieval, empty filter and source denial, viewer write denial, dashboard isolation")
