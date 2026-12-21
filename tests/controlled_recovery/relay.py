"""Test-only second boundary. Pass just two exact requests for the new disposable ID."""
import http.server
import json
import os
import re
import socketserver
import sys
from transport import UnixConnection

runtime, project = sys.argv[1:]
assert re.fullmatch("[a-f0-9]{64}", runtime) and re.fullmatch("phase12-[a-f0-9]{12}", project)
prefix = "/containers/" + runtime
used = False


def forward(method, path):
    c = UnixConnection("/var/run/docker.sock", timeout=10)
    try:
        c.request(method, path)
        response = c.getresponse()
        return response.status, response.read(262144)
    finally:
        c.close()


class Guard(http.server.BaseHTTPRequestHandler):
    def dispatch(self):
        global used
        code, data = forward("GET", prefix + "/json")
        row = json.loads(data)
        assert row["Id"] == runtime and row["Config"]["Labels"]["com.docker.compose.project"] == project
        assert row["Config"]["Labels"]["com.docker.compose.service"] == "minishop"
        if self.command == "POST" and self.path == prefix + "/restart?t=5" and not used:
            used = True
            code, data = forward("POST", self.path)
            print("isolated restart status", code, flush=True)
        elif self.command != "GET" or self.path != prefix + "/json":
            code, data = 403, b""
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if data and code != 204:
            self.wfile.write(data)

    do_GET = do_POST = dispatch

    def log_message(self, *args):
        pass


with socketserver.UnixStreamServer("socket/docker.sock", Guard) as server:
    os.chown("socket/docker.sock", 10001, 10001)
    os.chmod("socket/docker.sock", 0o600)
    server.timeout = 1
    while os.path.exists("active"):
        server.handle_request()
