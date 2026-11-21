"""Read-only checks, run inside collector via stdin; optional foreign container ID."""
import json
import os
import re
import sys
import time
import urllib.request

from broker import SERVICES, SOCKET
from transport import UnixConnection, request

assert not os.path.exists("/var/run/docker.sock"), "Collector must not mount Docker socket"
items = request(SOCKET, "/containers")
assert len(items) == 5 and {item["service"] for item in items} == SERVICES, items
assert all(item["project"] == "mca-major-project-1" for item in items)
foreign_id = sys.argv[1] if len(sys.argv) > 1 else "0" * 64
assert foreign_id not in {item["id"] for item in items}
for method, endpoint, expected in [
    ("POST", "/containers", 405),
    ("DELETE", "/stats/" + items[0]["id"], 405),
    ("GET", "/containers/json", 403),
    ("GET", "/stats/" + items[0]["id"] + "?stream=true", 403),
    ("GET", "/stats/" + foreign_id, 404),
    ("GET", "/containers/" + items[0]["id"] + "/json", 403),
]:
    conn = UnixConnection(SOCKET)
    conn.request(method, endpoint)
    response = conn.getresponse()
    assert response.status == expected, (method, endpoint, response.status)
    response.read()
    conn.close()

with urllib.request.urlopen("http://127.0.0.1:9108/metrics", timeout=3) as response:
    body = response.read().decode()
assert "aiops_collector_up 1\n" in body
summary = []
for item in items:
    values = {}
    for metric in ["cpu_percent", "memory_usage_bytes", "memory_working_set_bytes",
                   "memory_limit_bytes", "collection_success", "sample_timestamp_seconds"]:
        matches = re.findall(r"^aiops_container_" + metric + r"\{([^}]+)\} ([0-9.eE+-]+)$", body, re.M)
        matches = [float(value) for label, value in matches if f'id="{item["id"]}"' in label]
        assert len(matches) == 1, (item["service"], metric, matches)
        values[metric] = matches[0]
    assert values["cpu_percent"] >= 0
    assert values["memory_usage_bytes"] > 0
    assert 0 <= values["memory_working_set_bytes"] <= values["memory_usage_bytes"]
    assert values["collection_success"] == 1
    assert 0 <= time.time() - values["sample_timestamp_seconds"] < 60
    summary.append({"service": item["service"], "id": item["id"][:12],
                    "cpu_percent": round(values["cpu_percent"], 3),
                    "ram_mib": round(values["memory_usage_bytes"] / 1048576, 2),
                    "working_set_mib": round(values["memory_working_set_bytes"] / 1048576, 2)})
print(json.dumps({"security_checks": "passed", "containers": summary}, indent=2))
