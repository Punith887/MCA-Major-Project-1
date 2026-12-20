"""Disposable PostgreSQL and loopback HTTP only. Run after migrating phase14_validation."""
import json
import os
import runpy
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from secrets import token_hex

from fastapi.testclient import TestClient

from app.api.dependencies import get_current_user
from app.database.connection import SessionLocal, engine
from app.main import app
from app.models import Project, User
from app.models.user import UserRole
from app.monitor_apps import collect


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(dict(status="ok", version=version.read_text(),
                                         container_id="a"*64)).encode())


assert engine.url.database == "phase14_validation" and engine.url.host == "127.0.0.1"
with SessionLocal() as db:
    user = User(full_name="Fixture", email="fixture@example.invalid",
                hashed_password="unused", role=UserRole.DEVOPS_ENGINEER)
    db.add(user)
    db.flush()
    project = Project(name="Isolated", owner_id=user.id)
    db.add(project)
    db.commit()

app.dependency_overrides[get_current_user] = lambda: user
ci = runpy.run_path("/src/deployment/gcp/release-ci.py")["run"]
with tempfile.TemporaryDirectory() as work, HTTPServer(("127.0.0.1", 0), Handler) as server:
    version = Path(work)/"version"
    adapter = Path(work)/"staging"
    adapter.write_text(f'#!/bin/sh\nprintf %s "$1" > {version}\n')
    adapter.chmod(0o700)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/health"
    os.environ.update(RELEASE_PROJECT=str(project.id), RELEASE_TOKEN=token_hex(32),
                      RELEASE_ROLLBACK="enabled", RELEASE_HEALTH_URL=url,
                      DOCKER_MONITORS=json.dumps([dict(service="docs", runtime="a"*64,
                                                     project=str(project.id), health=url)]))
    with TestClient(app, base_url="http://testserver/api/management/",
                    headers={"X-Release-Token":os.environ["RELEASE_TOKEN"]}) as api:
        ci(api, str(adapter), "v1")
        ci(api, str(adapter), "v2")
        releases = api.get("audit?action=ci_report").raise_for_status().json()
        head, prior = [r["resource"] for r in releases if r["outcome"] == "verified"]
        api.post(f"releases/{prior}/rollback?expected={head}").raise_for_status()
        ci(api, str(adapter))
        assert version.read_text() == "v1"
        api.post(f"applications/{project.id}/docs/"+"a"*64).raise_for_status()
        with SessionLocal() as db:
            collect(db)
        assert len(api.get("audit?action=application_checked").json()) == 2
        print("PASS PostgreSQL CI, rollback, health, scheduled monitoring and audit")
    server.shutdown()
