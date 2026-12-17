"""Authenticated read-only MiniShop snapshots via the reduced stats Unix socket."""
import hmac
import http.client
import http.server
import json
import re
import socket
import threading
import time
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

from transport import UnixConnection

STATS_SOCKET = "/run/stats/stats.sock"
TOKEN_FILE = "/run/secrets/remediation_broker_token"
BINDING_FILE = "/run/secrets/remediation_binding"
MAX_BODY = 8192
MAX_UPSTREAM = 16384
REQUEST_SECONDS = 4
UPSTREAM_SECONDS = 3


def read_token(path=TOKEN_FILE):
    with open(path, "rb") as source:
        raw = source.read(131)
    value = raw.rstrip(b"\r\n")
    if len(raw) > 130 or not re.fullmatch(rb"[A-Za-z0-9_-]{43,128}", value):
        raise ValueError("Invalid broker credential file")
    return value.decode("ascii")


def read_binding(path=BINDING_FILE):
    with open(path, "rb") as source:
        raw = source.read(4097)
    if len(raw) > 4096:
        raise ValueError("Invalid binding file")
    return validate_binding(json.loads(raw))


def validate_binding(binding):
    fields = {"resource_id", "project_id", "runtime_id", "compose_project", "service"}
    if not isinstance(binding, dict) or set(binding) != fields:
        raise ValueError("Invalid binding")
    for field in ("resource_id", "project_id"):
        if not isinstance(binding[field], str) or str(UUID(binding[field])) != binding[field]:
            raise ValueError("Invalid binding UUID")
    if (binding["compose_project"] != "mca-major-project-1" or binding["service"] != "minishop"
            or not isinstance(binding["runtime_id"], str)
            or not re.fullmatch(r"[a-f0-9]{64}", binding["runtime_id"])):
        raise ValueError("Invalid runtime binding")
    return dict(binding)


def shutdown(sock):
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def stats_request(endpoint, deadline):
    # This module never opens the Docker socket or accepts an upstream address.
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError()
    connection = UnixConnection(STATS_SOCKET, timeout=min(1, remaining))
    timer = None
    try:
        connection.connect()
        timer = threading.Timer(remaining, shutdown, args=(connection.sock,))
        timer.daemon = True
        timer.start()
        connection.request("GET", endpoint, headers={"Connection": "close", "Accept-Encoding": "identity"})
        response = connection.getresponse()
        if response.status != 200 or response.getheader("Content-Encoding", "identity") != "identity":
            raise ValueError("Stats unavailable")
        body = response.read(MAX_UPSTREAM + 1)
        if len(body) > MAX_UPSTREAM or time.monotonic() > deadline:
            raise ValueError("Stats response rejected")
        return json.loads(body)
    finally:
        if timer:
            timer.cancel()
        connection.close()


class Policy:
    def __init__(self, token, binding, upstream=stats_request, clock=time.monotonic):
        if not re.fullmatch(r"[A-Za-z0-9_-]{43,128}", token):
            raise ValueError("Invalid broker credential")
        self.token = token
        self.binding = validate_binding(binding)
        self.upstream = upstream
        self.clock = clock

    def identity(self, deadline):
        row = self.upstream("/minishop/identity", deadline)
        if (not isinstance(row, dict) or row.get("id") != self.binding["runtime_id"]
                or row.get("project") != self.binding["compose_project"]
                or row.get("service") != "minishop"
                or row.get("state") not in {"created", "running", "paused", "restarting", "removing", "exited", "dead", "unknown"}
                or row.get("health") not in {"healthy", "unhealthy", "starting", "none"}):
            raise ValueError("Runtime identity mismatch")
        return row

    def handle(self, method, path, authorization, *, deadline=None):
        # Authenticate before parsing identifiers or contacting the stats broker.
        if not isinstance(authorization, str) or not hmac.compare_digest(
                authorization.encode("utf-8"), ("Bearer " + self.token).encode("ascii")):
            return 401, {"error": "unauthorized"}
        if method != "GET":
            return 405, {"error": "read_only"}
        if len(path) > 512:
            return 400, {"error": "invalid_request"}
        parsed = urlsplit(path)
        if (parsed.scheme or parsed.netloc or parsed.fragment
                or parsed.path not in {"/v1/minishop/health", "/v1/minishop/diagnostics"}):
            return 404, {"error": "endpoint_unavailable"}
        try:
            query = parse_qs(parsed.query, strict_parsing=True, max_num_fields=2)
        except ValueError:
            return 400, {"error": "invalid_request"}
        if set(query) != {"resource_id", "runtime_id"} or any(len(v) != 1 for v in query.values()):
            return 400, {"error": "invalid_request"}
        if (query["resource_id"][0] != self.binding["resource_id"]
                or query["runtime_id"][0] != self.binding["runtime_id"]):
            return 409, {"error": "binding_mismatch"}
        deadline = min(self.clock() + UPSTREAM_SECONDS, deadline) if deadline is not None else self.clock() + UPSTREAM_SECONDS
        try:
            before = self.identity(deadline)
            memory = None
            if parsed.path.endswith("/diagnostics") and before["state"] == "running":
                stats = self.upstream("/stats/" + self.binding["runtime_id"], deadline)
                memory = stats["memory_usage_bytes"]
                if isinstance(memory, bool) or not isinstance(memory, int) or not 0 <= memory <= 2**63 - 1:
                    raise ValueError("Invalid memory statistic")
            # Re-read fresh inventory after diagnostics; do not certify a replaced
            # container, a state change, or a cached previous runtime.
            after = self.identity(deadline)
            if before != after or self.clock() > deadline:
                raise ValueError("Runtime changed during snapshot")
            running = after["state"] == "running"
            return 200, {
                "resource_id": self.binding["resource_id"],
                "runtime_id": self.binding["runtime_id"], "service": "minishop",
                "observed_at": datetime.now(timezone.utc).isoformat(),
                "healthy": running and after["health"] == "healthy", "running": running,
                # One-shot counters cannot establish CPU utilization.
                "cpu_percent": None, "memory_bytes": memory,
            }
        except (OSError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException):
            return 503, {"error": "snapshot_unavailable"}


class BoundedReader:
    def __init__(self, stream):
        self.stream, self.remaining = stream, MAX_BODY

    def readline(self, size=-1):
        if self.remaining <= 0:
            raise ValueError("Request headers too large")
        line = self.stream.readline(min(self.remaining + 1, size if size >= 0 else self.remaining + 1))
        self.remaining -= len(line)
        if self.remaining < 0:
            raise ValueError("Request headers too large")
        return line

    def close(self):
        self.stream.close()


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "ReadOnlyBroker/1"
    sys_version = ""

    def setup(self):
        self.request.settimeout(1)
        super().setup()
        self.rfile = BoundedReader(self.rfile)
        seconds = getattr(self.server.policy, "request_seconds", REQUEST_SECONDS)
        self.deadline = time.monotonic() + seconds
        self.deadline_timer = threading.Timer(seconds, shutdown, args=(self.request,))
        self.deadline_timer.daemon = True
        self.deadline_timer.start()

    def finish(self):
        self.deadline_timer.cancel()
        super().finish()

    def log_message(self, *_args):
        pass

    def send_json(self, code, payload):
        data = json.dumps(payload, allow_nan=False, separators=(",", ":")).encode()
        if len(data) > MAX_BODY:
            code, data = 503, b'{"error":"snapshot_unavailable"}'
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)
        self.close_connection = True

    def send_error(self, code, message=None, explain=None):
        self.send_json(code, {"error": "request_denied"})

    def dispatch(self):
        if (self.requestline.split()[1] != self.path
                or self.headers.get("Transfer-Encoding") is not None
                or self.headers.get("Upgrade") is not None
                or self.headers.get_all("Content-Length", []) not in ([], ["0"])
                or len(self.headers.get_all("Authorization", [])) > 1
                or len(self.headers.get_all("Host", [])) != 1):
            self.send_json(400, {"error": "request_denied"})
            return
        code, payload = self.server.policy.handle(self.command, self.path, self.headers.get("Authorization"),
                                                  deadline=self.deadline)
        self.send_json(code, payload)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = do_CONNECT = do_TRACE = dispatch


class Server(http.server.HTTPServer):
    # Sequential handling bounds active upstream requests and memory. No unbounded
    # ThreadingHTTPServer or per-client workers; queued requests are finite.
    request_queue_size = 4
    allow_reuse_address = True

    def handle_error(self, *_args):
        pass


def main():
    policy = Policy(read_token(), read_binding())
    with Server(("0.0.0.0", 8099), Handler) as server:
        server.policy = policy
        server.serve_forever()


if __name__ == "__main__":
    main()
