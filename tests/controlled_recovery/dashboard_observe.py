"""Private probes and synthetic checkouts, only in the disposable demo."""
import json
import time
import httpx
from app.core.config import get_settings
from app.services.demonstration_fault import demo_request

s = get_settings()
assert s.environment == "test" and s.minishop_demo_secret_file == "/fixtures/demo"
# Never arms a fault, changes a mode, authorizes recovery or uses Docker.
deadline = time.monotonic() + 2100
with httpx.Client(base_url="http://minishop:8010", trust_env=False, timeout=2,
                  headers={"X-MiniShop-Request": "1"}) as client:
    catalogue = client.get("/api/products", params={"collection": "menswear"})
    catalogue.raise_for_status()
    looks = catalogue.json()["products"]
    assert len(looks) == 10 and "M" in looks[0]["sizes"], "Latest lookbook catalogue required"
    sku = looks[0]["sizes"]["M"]
    while time.monotonic() < deadline:
        begin = time.monotonic()
        report = {"at": time.time(), "armed": None, "probe": None,
                  "sku": sku, "cart": None, "checkout": None, "checkout_ok": False}
        try:
            report["armed"] = demo_request(s, "status")["armed"]
            if report["armed"]:
                report["probe"] = demo_request(s, "probe")["http_status"]
        except Exception:
            report["probe_error"] = "private_control_unavailable"
        try:
            response = client.post("/api/cart/add", json={"product_id": sku, "quantity": 1})
            report["cart"] = response.status_code
            if response.status_code == 200:
                response = client.post("/api/checkout", json={})
                report["checkout"] = response.status_code
                report["checkout_ok"] = response.status_code == 200 and response.json().get("simulated") is True
            if not report["checkout_ok"]:
                client.cookies.clear()
        except (httpx.HTTPError, ValueError, AttributeError):
            report["checkout_error"] = "transport_or_invalid_response"
            client.cookies.clear()
        print(json.dumps(report), flush=True)
        time.sleep(max(0.0, begin + 6 - time.monotonic()))

