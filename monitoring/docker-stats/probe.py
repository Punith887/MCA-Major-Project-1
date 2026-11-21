import sys
import urllib.request
from transport import request

if sys.argv[1] == "broker":
    assert request("/run/broker/stats.sock", "/health")["ok"]
else:
    with urllib.request.urlopen("http://127.0.0.1:9108/health", timeout=3) as response:
        assert response.status == 200
