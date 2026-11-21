"""Sequential bounded collection; metric scrapes never call Docker."""
import http.client
import http.server
import json
import math
import os
import threading
import time

from broker import SOCKET
from transport import request

INTERVAL = 15

METRICS = {
    "aiops_container_cpu_usage_seconds_total": ("counter", "Cumulative container CPU time in seconds."),
    "aiops_container_cpu_percent": ("gauge", "CPU percent; one busy core is 100 percent, multiple cores may exceed 100."),
    "aiops_container_memory_usage_bytes": ("gauge", "Raw container memory usage in bytes including cache."),
    "aiops_container_memory_working_set_bytes": ("gauge", "Memory usage minus inactive file cache in bytes, clamped to zero."),
    "aiops_container_memory_limit_bytes": ("gauge", "Effective Engine memory limit in bytes; may be VM capacity."),
    "aiops_container_sample_timestamp_seconds": ("gauge", "Unix timestamp in seconds of the last successful statistics collection."),
    "aiops_container_running": ("gauge", "Whether the container is running (1 or 0)."),
    "aiops_container_info": ("gauge", "Container identity, state and health; value is 1."),
    "aiops_container_collection_success": ("gauge", "Whether this cycle collected container statistics (1 or 0)."),
    "aiops_collector_up": ("gauge", "Whether inventory and attempted statistics collection succeeded (1 or 0)."),
    "aiops_collector_cycle_timestamp_seconds": ("gauge", "Unix timestamp in seconds when the latest collection cycle started."),
}


def exposition(lines):
    """Declare units/types without emitting absent measurements."""
    names = sorted({line.split("{", 1)[0].split(" ", 1)[0] for line in lines})
    headers = []
    for name in names:
        kind, help_text = METRICS[name]
        headers.extend([f"# HELP {name} {help_text}", f"# TYPE {name} {kind}"])
    return ("\n".join(headers + lines) + "\n").encode()


def listen_address():
    address = os.environ.get("METRICS_LISTEN_ADDRESS", "127.0.0.1")
    if address not in {"127.0.0.1", "0.0.0.0"}:
        raise ValueError("Unsupported metrics listen address")
    return address


def cpu_percent(previous, current):
    if previous is None:
        return None
    total = current["cpu_total_ns"] - previous["cpu_total_ns"]
    system = current["system_cpu_ns"] - previous["system_cpu_ns"]
    if total < 0 or system <= 0 or current["online_cpus"] <= 0:
        return None
    return total / system * current["online_cpus"] * 100


def labels(item):
    # JSON quoting is compatible with these controlled ASCII Prometheus labels.
    return ",".join(f"{key}={json.dumps(item[key])}" for key in ("project", "service", "id"))


class Collector:
    def __init__(self, fetch=None):
        self.fetch = fetch or (lambda path: request(SOCKET, path))
        self.previous = {}
        self.body = b"aiops_collector_up 0\n"
        self.last_cycle = 0.0
        self.lock = threading.Lock()

    def collect(self):
        lines = []
        previous = {}
        successful = True
        now = time.time()
        try:
            items = self.fetch("/containers")
            if len(items) > 20:
                raise ValueError("Too many containers")
            for item in items:
                label = labels(item)
                lines.append(f'aiops_container_running{{{label}}} {int(item["state"] == "running")}')
                lines.append(f'aiops_container_info{{{label},state="{item["state"]}",health="{item["health"]}"}} 1')
                ok = False
                if item["state"] == "running":
                    try:
                        stats = self.fetch("/stats/" + item["id"])
                        usage = stats["memory_usage_bytes"]
                        values = {
                            "cpu_usage_seconds_total": stats["cpu_total_ns"] / 1e9,
                            "memory_usage_bytes": usage,
                            "memory_working_set_bytes": max(0, usage - stats["inactive_file_bytes"]),
                            "memory_limit_bytes": stats["memory_limit_bytes"],
                            "sample_timestamp_seconds": time.time(),
                        }
                        percent = cpu_percent(self.previous.get(item["id"]), stats)
                        if percent is not None:
                            values["cpu_percent"] = percent
                        for name, value in values.items():
                            if not math.isfinite(value):
                                raise ValueError("Non-finite statistic")
                            lines.append(f"aiops_container_{name}{{{label}}} {value}")
                        previous[item["id"]] = stats
                        ok = True
                    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
                        successful = False
                lines.append(f"aiops_container_collection_success{{{label}}} {int(ok)}")
        except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
            lines = []
            successful = False
        self.previous = previous  # Removed/restarted containers lose their CPU baseline.
        lines.extend([f"aiops_collector_up {int(successful)}",
                      f"aiops_collector_cycle_timestamp_seconds {now}"])
        with self.lock:
            self.body = exposition(lines)
            self.last_cycle = time.monotonic()

    def loop(self):
        while True:
            self.collect()
            time.sleep(INTERVAL)  # No overlapping cycles or rapid retry loops.


class Handler(http.server.BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(2)
        super().setup()

    def log_message(self, *_args):
        pass

    def do_GET(self):
        collector = self.server.collector
        with collector.lock:
            fresh = time.monotonic() - collector.last_cycle < 75
            if self.path == "/metrics":
                code, body = (200, collector.body) if fresh else (503, b"collector stalled\n")
            elif self.path == "/health":
                code, body = (200, b"ok\n") if fresh else (503, b"collector stalled\n")
            else:
                code, body = 404, b"not found\n"
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    collector = Collector()
    threading.Thread(target=collector.loop, daemon=True).start()
    # Stage 1 defaults to loopback; Stage 2 opts into the Docker monitoring network.
    with http.server.HTTPServer((listen_address(), 9108), Handler) as server:
        server.collector = collector
        server.serve_forever()


if __name__ == "__main__":
    main()
