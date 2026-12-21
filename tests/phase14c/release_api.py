"""Private stdin bridge for the disposable isolated API. No published ports."""
import json
import os
import secrets
import sys

from fastapi.testclient import TestClient
from e2e_app import app
from conftest import TestingSessionLocal
from app.models import Project

with TestingSessionLocal() as db:
    pid = str(db.query(Project).one().id)
secret = secrets.token_hex(32)
os.environ.update(RELEASE_PROJECT=pid, RELEASE_DEPLOY="enabled", RELEASE_ROLLBACK="enabled",
                  RELEASE_HEALTH_URL="http://staging-core-docs:8012/api/health", RELEASE_TOKEN=secret,
                  RELEASE_CATALOG=json.dumps(json.loads(input())))
client = TestClient(app)
token = client.post("/api/auth/login", data={"username":"demo@example.com",
                    "password":"DemoOnly-Local-12345"}).json()["access_token"]
print("RESULT " + json.dumps(pid), flush=True)
for line in sys.stdin:
    path, params, body = json.loads(line)
    headers = {"X-Release-Token": secret} if path.startswith("ci") else {"Authorization":"Bearer "+token}
    res = client.post("/api/management/"+path, params=params, json=body, headers=headers)
    print("RESULT " + json.dumps([res.status_code, res.json()]), flush=True)
