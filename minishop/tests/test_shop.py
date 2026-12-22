import asyncio
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

import app as shop


@pytest.fixture
def demo():
    metrics = shop.Metrics()
    now = [100.0]
    secret = b"test-only-operator-secret-not-for-deployment"
    app = shop.create_demo_app(metrics, secret, clock=lambda: now[0])
    with TestClient(app, headers={"Authorization": "Bearer " + secret.decode()}) as client:
        yield client, metrics, now


def test_demo_auth_and_size_limits(demo):
    client, _, _ = demo
    for method, path in [("POST", "/demo/activate"), ("POST", "/demo/probe"),
                         ("POST", "/demo/disable"), ("GET", "/demo/status")]:
        assert client.request(method, path, headers={"Authorization": "wrong"}).status_code == 401
    assert client.post("/demo/activate", content=b"x" * 1025).status_code == 413
    assert client.get("/demo/status").json()["armed"] is False


def test_demo_one_shot_metrics_expiry_disable(demo):
    client, metrics, now = demo
    assert client.post("/demo/activate").status_code == 200
    assert client.post("/demo/activate").status_code == 409
    assert client.post("/demo/probe").status_code == 500
    assert client.post("/demo/probe").status_code == 200
    assert client.post("/demo/activate").status_code == 429
    now[0] += 60
    assert client.post("/demo/activate").status_code == 200
    now[0] += 60
    assert not client.get("/demo/status").json()["armed"]
    assert client.post("/demo/probe").status_code == 200
    assert client.post("/demo/activate").status_code == 200
    assert client.post("/demo/disable").status_code == 200
    assert client.post("/demo/probe").status_code == 200
    with TestClient(shop.create_metrics_app(metrics)) as scrape:
        body = scrape.get("/metrics").text
    assert 'route="demo_probe",method="POST",status="500"} 1' in body
    assert 'route="demo_probe",method="POST",status="200"} 3' in body
    assert 'minishop_http_request_duration_seconds_count{route="demo_probe",method="POST"} 4' in body
    assert "operator-secret" not in body


def test_demo_concurrent_probes(demo):
    client, _, _ = demo
    client.post("/demo/activate")
    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = list(pool.map(lambda _: client.post("/demo/probe").status_code, range(8)))
    assert statuses.count(500) == 1
    assert statuses.count(200) == 7


def test_demo_rate_limit(demo):
    client, _, now = demo
    for _ in range(30):
        assert client.get("/demo/status").status_code == 200
    assert client.get("/demo/status").status_code == 429
    now[0] += 60
    assert client.get("/demo/status").status_code == 200


def test_emergency_disable_bypasses_exhausted_limit_but_requires_auth(demo):
    client, _, now = demo
    assert client.post("/demo/activate").status_code == 200
    for _ in range(29):
        assert client.get("/demo/status").status_code == 200
    assert client.get("/demo/status").status_code == 429
    assert client.post("/demo/disable", headers={"Authorization": "wrong"}).status_code == 401
    assert client.post("/demo/disable").status_code == 200
    assert client.post("/demo/disable").json() == {"armed": False}
    now[0] += 60
    assert client.post("/demo/probe").status_code == 200


def test_demo_configuration_fails_closed(monkeypatch, tmp_path):
    monkeypatch.delenv("MINISHOP_DEMO_ENABLED", raising=False)
    assert shop.configured_demo_app(shop.Metrics()) is None
    monkeypatch.setenv("MINISHOP_DEMO_ENABLED", "true")
    secret_file = tmp_path / "operator-secret"
    monkeypatch.setenv("MINISHOP_DEMO_SECRET_FILE", str(secret_file))
    assert shop.configured_demo_app(shop.Metrics()) is None
    for value in (b"short", b"x" * 131, b"x" * 31 + b"\x00"):
        secret_file.write_bytes(value)
        assert shop.configured_demo_app(shop.Metrics()) is None
    secret_file.write_bytes(b"test-only-secret-" * 3)
    assert shop.configured_demo_app(shop.Metrics()) is not None


def test_demo_dispatch_isolation_and_shopping(monkeypatch, demo):
    import run
    client, metrics, _ = demo
    shopping = shop.create_app()
    monkeypatch.setattr(run, "shop_app", shopping)
    monkeypatch.setattr(run, "metrics_app", shop.create_metrics_app(metrics))
    assert run.listener_addresses(None) == [("0.0.0.0", 8010), ("0.0.0.0", 9100)]
    assert run.listener_addresses(client.app)[-1] == ("127.0.0.1", 9110)
    dispatcher = run.Dispatch(client.app)
    for port in (8010, 9100):
        with TestClient(dispatcher, base_url=f"http://localhost:{port}", headers={"X-MiniShop-Request": "1"}) as peer:
            assert peer.post("/demo/activate").status_code == 404
    client.post("/demo/activate")
    with TestClient(dispatcher, base_url="http://localhost:8010", headers={"X-MiniShop-Request": "1"}) as peer:
        assert peer.get("/health").status_code == 200
        assert add(peer).status_code == 200
        assert peer.post("/api/checkout").status_code == 200
    assert client.post("/demo/probe").status_code == 500
    with TestClient(dispatcher, base_url="http://localhost:9100") as peer:
        assert 'status="500"} 1' in peer.get("/metrics").text


@pytest.fixture
def client():
    with TestClient(shop.create_app(), headers={"X-MiniShop-Request": "1"}) as client:
        yield client


def add(client, product="headphones", quantity=1):
    return client.post("/api/cart/add", json={"product_id": product, "quantity": quantity})


def test_catalog_health_assets(client):
    assert client.get("/health").json() == {"status": "ok"}
    products = client.get("/api/products").json()["products"]
    assert [(p["name"], p["price"]) for p in products] == [
        ("Wireless Headphones", 999), ("Smart Watch", 1499), ("Bluetooth Speaker", 799)]
    for path in ["/", "/static/shop.js", "/static/styles.css", *[p["image"] for p in products]]:
        assert client.get(path).status_code == 200
    assert "frame-ancestors 'none'" in client.get("/").headers["content-security-policy"]


def test_prometheus_metrics_use_bounded_labels_and_hide_metrics_from_shop_port(client):
    add(client)
    client.post("/api/checkout", json={})
    assert client.get("/metrics").status_code == 404
    metrics_client = TestClient(shop.create_metrics_app(client.app.state.metrics))
    response = metrics_client.get("/metrics")
    assert response.status_code == 200
    body = response.text
    assert 'minishop_http_requests_total{route="cart_add",method="POST",status="200"} 1' in body
    assert 'minishop_cart_operations_total{operation="checkout",outcome="success"} 1' in body
    assert "minishop_http_request_duration_seconds_bucket" in body
    assert "minishop_up 1" in body
    assert "minishop_session" not in body and "order_id" not in body


def test_metrics_scrape_with_empty_fast_buckets():
    from starlette.requests import Request
    metrics = shop.Metrics()
    request = Request({"type": "http", "method": "POST", "path": "/api/cart/add",
                       "headers": [], "scheme": "http", "server": ("localhost", 8010)})
    metrics.observe(request, 200, 0.1)
    with TestClient(shop.create_metrics_app(metrics)) as scrape:
        response = scrape.get("/metrics")
    assert response.status_code == 200
    assert 'route="cart_add",method="POST",le="0.005"} 0' in response.text
    assert 'route="cart_add",method="POST",le="0.1"} 1' in response.text
    assert 'route="cart_add",method="POST",le="+Inf"} 1' in response.text


def test_cart_lifecycle_and_server_totals(client):
    assert add(client, quantity=2).json()["total"] == 1998
    assert add(client, "watch").json()["item_count"] == 3
    result = client.post("/api/cart/update", json={"product_id": "headphones", "quantity": 1})
    assert result.json()["total"] == 2498
    assert client.post("/api/cart/remove", json={"product_id": "watch"}).json()["total"] == 999
    order = client.post("/api/checkout", json={}).json()
    assert order["simulated"] is True and order["total"] == 999 and order["order_id"]
    assert client.get("/api/cart").json()["items"] == []
    assert client.post("/api/checkout", json={}).status_code == 409


@pytest.mark.parametrize("quantity", [0, -1, 11, 1.5, "2", True, None])
def test_invalid_quantities(client, quantity):
    assert add(client, quantity=quantity).status_code == 422


def test_invalid_product_price_and_payload(client):
    assert add(client, "missing").status_code == 404
    assert client.post("/api/cart/add", json={"product_id": "watch", "quantity": 1, "price": 1}).status_code == 422
    assert client.post("/api/cart/add", content="{invalid").status_code == 422
    assert client.post("/api/cart/add", content="x" * 1025).status_code == 413
    assert client.post("/api/cart/update", json={"product_id": "watch", "quantity": 1}).status_code == 404
    assert client.post("/api/cart/remove", json={"product_id": "watch"}).status_code == 404
    assert client.get("/api/cart/add").status_code == 405


def test_cart_limits(client):
    for product in shop.CATALOG:
        assert add(client, product, 10).status_code == 200
        assert add(client, product).status_code == 422
    cart = client.get("/api/cart").json()
    assert cart["item_count"] == 30 and cart["total"] == 32970


def test_isolation_and_cookie_security(client):
    add(client)
    with TestClient(client.app, headers={"X-MiniShop-Request": "1"}) as other:
        assert other.get("/api/cart").json()["items"] == []
        add(other, "speaker")
        assert other.get("/api/cart").json()["total"] == 799
    assert client.get("/api/cart").json()["total"] == 999
    cookie = client.get("/api/cart").headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie
    with TestClient(client.app) as no_header:
        assert no_header.post("/api/checkout", json={}).status_code == 403


def test_secure_cookie(monkeypatch):
    monkeypatch.setenv("MINISHOP_SECURE_COOKIE", "true")
    with TestClient(shop.create_app(), base_url="https://testserver") as client:
        assert "Secure" in client.get("/api/cart").headers["set-cookie"]


def test_expiry_capacity_and_unknown_cookie(client, monkeypatch):
    monkeypatch.setattr(shop, "MAX_SESSIONS", 1)
    add(client)
    with TestClient(client.app) as other:
        assert other.get("/api/cart").status_code == 503
    for session in client.app.state.sessions.values():
        session["expires"] = 0
    assert client.get("/api/cart").json()["items"] == []
    assert len(client.app.state.sessions) == 1


def test_concurrent_checkout_consumes_cart_once(client):
    add(client)
    cookie = client.cookies.get(shop.COOKIE)
    def checkout(_):
        with TestClient(client.app, headers={"X-MiniShop-Request": "1", "Cookie": f"{shop.COOKIE}={cookie}"}) as peer:
            return peer.post("/api/checkout", json={}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(checkout, range(2))) == [200, 409]


def test_streamed_body_limit():
    called = False
    sent = []
    async def downstream(scope, receive, send):
        nonlocal called
        called = True
    chunks = iter([{"type": "http.request", "body": b"a" * 600, "more_body": True},
                   {"type": "http.request", "body": b"b" * 600, "more_body": False}])
    async def receive():
        return next(chunks)
    async def send(message):
        sent.append(message)
    asyncio.run(shop.BodyLimit(downstream)({"type": "http"}, receive, send))
    assert not called and sent[0]["status"] == 413


def test_zero_http_baselines_without_demo_controls(monkeypatch):
    monkeypatch.setenv("MINISHOP_DEMO_ENABLED", "false")
    monkeypatch.setenv("MINISHOP_CHECKOUT_DEMO_ENABLED", "false")
    application = shop.create_app()
    metrics = application.state.metrics
    assert shop.configured_demo_app(metrics) is None
    before = metrics.exposition()
    for route, statuses in (("demo_probe", (200, 500)), ("checkout", (200, 500, 503, 504))):
        for status in statuses:
            assert f'minishop_http_requests_total{{route="{route}",method="POST",status="{status}"}} 0' in before
    assert 'minishop_http_request_duration_seconds_count{route="checkout",method="POST"} 0' in before
    assert metrics.exposition() == before
    assert not metrics.faults.snapshot()


def test_zero_baselines_do_not_count_requests_or_leak_between_instances():
    from types import SimpleNamespace
    first, second = shop.Metrics(), shop.Metrics()
    request = SimpleNamespace(method="POST", url=SimpleNamespace(path="/api/checkout"))
    first.observe(request, 503, 0.25)
    assert first.requests[("checkout", "POST", 503)] == 1
    assert second.requests[("checkout", "POST", 503)] == 0
    assert first.durations[("checkout", "POST")] == [1, 0.25]
    assert second.durations[("checkout", "POST")] == [0, 0.0]


def test_opt_in_unix_dispatch_preserves_public_listener_isolation(monkeypatch, demo):
    import run
    client, _, _ = demo
    monkeypatch.setenv("MINISHOP_DEMO_SOCKET_ENABLED", "true")
    dispatcher = run.Dispatch(client.app)
    # Model Uvicorn's Unix-socket scope without opening an actual socket.
    async def unix(scope, receive, send):
        await dispatcher({**scope, "server": None}, receive, send)
    with TestClient(unix) as private:
        assert private.get("/demo/status").status_code == 401
        assert private.get("/demo/status", headers=client.headers).status_code == 200
    with TestClient(dispatcher, base_url="http://localhost:8010") as public:
        assert public.post("/demo/activate", headers={**client.headers, "x-minishop-request": "1"}).status_code == 404
    assert run.listener_addresses(client.app)[-1] == ("127.0.0.1", 9110)

def test_sustained_private_expiry_stop_and_cooldown():
    now = [10.0]
    metrics = shop.Metrics(clock=lambda: now[0])
    secret = b"test-only-operator-secret-not-for-deployment"
    demo = shop.create_demo_app(metrics, secret, clock=lambda: now[0], sustained_enabled=True)

    async def socket(scope, receive, send):
        await demo({**scope, "server": None}, receive, send)

    headers = {"Authorization": "Bearer " + secret.decode()}
    with TestClient(demo, headers=headers) as tcp:
        assert tcp.post("/demo/sustain").status_code == 404
    with TestClient(socket, headers=headers) as client:
        assert client.post("/demo/sustain", headers={"Authorization": "bad"}).status_code == 401
        assert client.post("/demo/sustain").status_code == 200
        assert client.post("/demo/probe").status_code == 500
        assert client.post("/demo/disable").status_code == 200
        assert not metrics.faults.snapshot()
        assert client.post("/demo/probe").status_code == 200
        assert client.post("/demo/sustain").status_code == 429
        now[0] += 60
        assert client.post("/demo/sustain").status_code == 200
        now[0] += 119
        assert client.post("/demo/probe").status_code == 500
        now[0] += 1
        assert client.post("/demo/probe").status_code == 200
        assert not metrics.faults.snapshot()


def test_menswear_variants_and_legacy_cart(client):
    looks = client.get("/api/products?collection=menswear").json()["products"]
    assert len(looks) == len({item["image"] for item in looks}) == 10
    for product in looks:
        image = client.get(product["image"])
        assert image.status_code == 200 and image.content[8:12] == b"WEBP"
    small, large = (looks[0]["sizes"][key] for key in ("S", "L"))
    assert add(client, small).status_code == 200
    assert add(client, large).status_code == 200
    assert add(client, "watch").status_code == 200
    assert add(client, "suede-xx").status_code == 404
    assert client.post("/api/cart/update", json={"product_id": large, "quantity": 2}).is_success
    order = client.post("/api/checkout", json={}).json()
    assert order["simulated"] and order["total"] == looks[0]["price"] * 3 + 1499
    assert [row.get("size") for row in order["items"]] == ["S", "L", None]
    assert not client.get("/api/cart").json()["items"]
