"""Separate, opt-in MiniShop restart authority. No caller-selected Docker targets."""
import hmac
import json
import os
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from uuid import UUID

from broker import Handler, Server, read_token, validate_binding
from transport import UnixConnection

STATE = "/var/lib/restart/claims.sqlite"
STOP = Path("/run/restart-control/STOP")


def binding():
    obj = json.loads(Path("/run/secrets/remediation_binding").read_bytes())
    # Validation uses a distinct Compose namespace that cannot match production.
    project = obj["compose_project"]
    if re.fullmatch(r"phase12-[a-f0-9]{12}", project):
        validate_binding(dict(obj, compose_project="mca-major-project-1"))
        return obj
    return validate_binding(obj)


class RestartPolicy:
    request_seconds = 18

    def __init__(self):
        self.target = binding()
        self.token = read_token("/run/secrets/restart_token")
        self.cooldown = max(30, int(os.environ.get("RESTART_COOLDOWN_SECONDS", "300")))
        self.enabled = os.environ.get("ALLOW_MINISHOP_RESTART") == "true"
        with sqlite3.connect(STATE) as db:
            db.execute("CREATE TABLE IF NOT EXISTS claims (execution TEXT PRIMARY KEY, at INTEGER NOT NULL)")

    def permitted(self):
        return (self.enabled and STOP.parent.is_dir() and not STOP.exists()
                and binding() == self.target and read_token("/run/secrets/restart_token") == self.token)

    def docker(self, restart=False):
        # Only these two Docker operations exist. ID comes exclusively from the operator file.
        runtime = self.target["runtime_id"]
        conn = UnixConnection("/run/restart/docker.sock", timeout=10 if restart else 2)
        try:
            path = "/containers/" + runtime
            if restart:
                conn.request("POST", path + "/restart?t=5", body=b"")
                if conn.getresponse().status != 204:
                    raise ValueError()
                return
            conn.request("GET", path + "/json")
            res = conn.getresponse()
            if res.status != 200:
                raise ValueError()
            row = json.loads(res.read(262144))
            labels = row["Config"]["Labels"]
            if (row["Id"] != runtime or labels.get("com.docker.compose.service") != "minishop"
                    or labels.get("com.docker.compose.project") != self.target["compose_project"]
                    or row["State"]["Status"] != "running"):
                raise ValueError()
            return datetime.fromisoformat(row["State"]["StartedAt"].replace("Z", "+00:00")).timestamp()
        finally:
            conn.close()

    def handle(self, method, path, authorization, *, deadline):
        if not authorization or not hmac.compare_digest(authorization.encode(), ("Bearer " + self.token).encode()):
            return 401, {"error": "unauthorized"}
        if method == "GET" and path == "/v1/minishop/identity":
            try:
                if self.permitted():
                    return 200, {"runtime_id": self.target["runtime_id"], "started_at": self.docker()}
            except Exception:
                pass
            return 409, {"error": "interlocked"}
        if method != "POST" or not path.startswith("/v1/minishop/restart/") or len(path) > 320:
            return 405, {"error": "denied"}
        try:
            project, resource, runtime, execution, expiry = path.split("/")[4:]
            expiry = int(expiry)
            if ([project, resource, runtime] != [self.target[k] for k in ("project_id", "resource_id", "runtime_id")]
                    or str(UUID(execution)) != execution or not 0 < expiry - time.time() <= 20
                    or not self.permitted()):
                return 409, {"error": "interlocked"}
            before = self.docker()
            with sqlite3.connect(STATE, timeout=1) as db:
                db.execute("BEGIN IMMEDIATE")
                last = db.execute("SELECT max(at) FROM claims").fetchone()[0]
                if last and time.time() - last < self.cooldown:
                    return 409, {"error": "cooldown"}
                db.execute("INSERT INTO claims VALUES (?,?)", (execution, int(time.time())))
            if not self.permitted() or time.time() >= expiry or time.monotonic() + 12 >= deadline:
                return 409, {"error": "interlocked"}
            self.docker(restart=True)
            after = self.docker()
            if after <= before:
                raise ValueError()
            return 200, {"execution_id": execution, "runtime_id": runtime, "started_at": after}
        except Exception:
            return 503, {"error": "restart_unconfirmed"}


if __name__ == "__main__":
    with Server(("0.0.0.0", 8100), Handler) as server:
        server.policy = RestartPolicy()
        server.serve_forever()
