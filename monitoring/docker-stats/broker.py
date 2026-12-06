"""Fail-closed, reduced-data broker. Never forwards caller paths or headers."""
import http.client
import http.server
import json
import math
import os
import re
import socketserver
import time
from urllib.parse import urlencode

from transport import request

SERVICES = frozenset({"backend", "frontend", "postgres", "prometheus", "grafana", "minishop"})
ID = re.compile(r"[a-f0-9]{64}\Z")
SOCKET = "/run/broker/stats.sock"


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Invalid numeric statistic")
    if not math.isfinite(value) or value < 0:
        raise ValueError("Invalid numeric statistic")
    return value


class Policy:
    def __init__(self, project, upstream=None, clock=time.monotonic):
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,99}", project):
            raise ValueError("Invalid project scope")
        self.project = project
        self.upstream = upstream or (lambda path: request("/var/run/docker.sock", path))
        self.clock = clock
        self.inventory = {}
        self.expires = 0

    def discover(self):
        if self.clock() < self.expires:
            return list(self.inventory.values())
        # Drop authorization cache before a refresh: errors must fail closed.
        self.inventory = {}
        filters = json.dumps({"label": [f"com.docker.compose.project={self.project}"]})
        records = self.upstream("/v1.47/containers/json?" + urlencode({"all": "true", "filters": filters}))
        if not isinstance(records, list) or len(records) > 100:
            raise ValueError("Invalid inventory")
        inventory = {}
        for item in records:
            labels = item.get("Labels") or {}
            service = labels.get("com.docker.compose.service")
            cid = item.get("Id", "")
            if (labels.get("com.docker.compose.project") != self.project
                    or service not in SERVICES
                    or labels.get("com.docker.compose.oneoff", "false").lower() != "false"
                    or not ID.fullmatch(cid)):
                continue
            state = item.get("State")
            if state not in {"created", "running", "paused", "restarting", "removing", "exited", "dead"}:
                state = "unknown"
            status = item.get("Status", "")
            health = ("unhealthy" if "(unhealthy)" in status else
                      "healthy" if "(healthy)" in status else
                      "starting" if "(health: starting)" in status else "none")
            inventory[cid] = {"id": cid, "project": self.project, "service": service,
                              "state": state, "health": health}
        if len(inventory) > 20:
            raise ValueError("Container scope exceeds safety bound")
        self.inventory = inventory
        self.expires = self.clock() + 5
        return list(inventory.values())

    def handle(self, method, path):
        if method != "GET":
            return 405, {"error": "method denied"}
        if path == "/health":
            self.discover()
            return 200, {"ok": True}
        if path == "/containers":
            return 200, self.discover()
        if path == "/minishop/identity":
            # Fixed reduced-data endpoint: never authorize remediation from cache.
            self.expires = 0
            matches = [row for row in self.discover() if row["service"] == "minishop"]
            if len(matches) != 1:
                return 409, {"error": "MiniShop identity unavailable"}
            return 200, matches[0]
        match = re.fullmatch(r"/stats/([a-f0-9]{64})", path)
        if not match:
            return 403, {"error": "endpoint denied"}
        self.discover()
        cid = match[1]
        if cid not in self.inventory:
            return 404, {"error": "container unavailable"}
        if self.inventory[cid]["state"] != "running":
            return 409, {"error": "container not running"}
        raw = self.upstream(f"/v1.47/containers/{cid}/stats?stream=false&one-shot=true")
        cpu = raw["cpu_stats"]
        memory = raw["memory_stats"]
        # No inspect, names, arbitrary labels, environment, mounts, logs or headers escape.
        return 200, {
            "cpu_total_ns": number(cpu["cpu_usage"]["total_usage"]),
            "system_cpu_ns": number(cpu["system_cpu_usage"]),
            "online_cpus": number(cpu["online_cpus"]),
            "memory_usage_bytes": number(memory["usage"]),
            "memory_limit_bytes": number(memory["limit"]),
            "inactive_file_bytes": number(memory.get("stats", {}).get("inactive_file",
                                         memory.get("stats", {}).get("total_inactive_file", 0))),
        }


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "StatsBroker/1"

    def setup(self):
        self.request.settimeout(2)
        super().setup()

    def log_message(self, *_args):
        pass

    def dispatch(self):
        try:
            # Reject ambiguous framing, upgrades and bodies; close after every request.
            if (self.requestline.split()[1] != self.path
                    or self.headers.get("Transfer-Encoding") is not None
                    or self.headers.get("Upgrade") is not None
                    or self.headers.get_all("Content-Length", []) not in ([], ["0"])):
                code, payload = 400, {"error": "request framing denied"}
            else:
                code, payload = self.server.policy.handle(self.command, self.path)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException):
            code, payload = 503, {"error": "statistics unavailable"}
        data = json.dumps(payload, allow_nan=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)
        self.close_connection = True

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = do_CONNECT = do_TRACE = dispatch


class Server(socketserver.UnixStreamServer):
    request_queue_size = 8

    def handle_error(self, *_args):
        pass  # Avoid logging raw requests or upstream content.


def main():
    policy = Policy(os.environ["COMPOSE_SCOPE"])
    # Only remove this service's stale socket, never an arbitrary path.
    import stat
    if os.path.lexists(SOCKET):
        if not stat.S_ISSOCK(os.lstat(SOCKET).st_mode):
            raise RuntimeError("Socket path is not a socket")
        os.unlink(SOCKET)
    os.umask(0o007)
    with Server(SOCKET, Handler) as server:
        os.chmod(SOCKET, 0o660)
        server.policy = policy
        server.serve_forever()


if __name__ == "__main__":
    main()
