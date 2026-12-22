"""Ephemeral demo shop. Run exactly one worker; no real payments."""
import os
import asyncio
import secrets
import time
from collections import defaultdict
from pathlib import Path
from threading import Lock

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from faults import CheckoutFaults, FaultRequest
from structured_logging import RequestLoggingMiddleware

ROOT = Path(__file__).parent
ROUTES = {
    ("POST", "/demo/probe"): "demo_probe",
    ("GET", "/health"): "health",
    ("GET", "/api/checkout/health"): "checkout_health",
    ("GET", "/api/products"): "products",
    ("GET", "/api/cart"): "cart_read",
    ("POST", "/api/cart/add"): "cart_add",
    ("POST", "/api/cart/update"): "cart_update",
    ("POST", "/api/cart/remove"): "cart_remove",
    ("POST", "/api/checkout"): "checkout",
}
PRODUCTS = (
    {"id": "headphones", "name": "Wireless Headphones", "price": 999, "image": "/static/headphones.svg"},
    {"id": "watch", "name": "Smart Watch", "price": 1499, "image": "/static/watch.svg"},
    {"id": "speaker", "name": "Bluetooth Speaker", "price": 799, "image": "/static/speaker.svg"},
)
CATALOG = {p["id"]: p for p in PRODUCTS}
# Size-specific SKUs let the existing cart keep separate rows without changing
# its request schema or trusting prices supplied by the browser.
MENSWEAR = (
    ("suede", "Suede Blouson", 6490, "Sand", "A soft suede finish, dropped shoulders and a neat zip front. Cut to sit just above the hip."),
    ("heavy", "Heavyweight Tee", 1790, "Washed black", "A substantial cotton jersey with a wide crew neck and a boxy drape through the body."),
    ("tailored", "Double-Breasted Suit", 12990, "Charcoal", "Structured shoulders, peak lapels and a gently tapered waist, paired with straight trousers."),
    ("polo", "Open-Knit Polo", 2490, "Ivory", "An airy textured knit with a relaxed collar, ribbed hem and short sleeves."),
    ("denim", "Denim Trucker", 3990, "Deep indigo", "A cropped denim jacket with contrast stitching, twin chest pockets and a generous sleeve."),
    ("coat", "Longline Overcoat", 8990, "Espresso", "A softly tailored coat with notch lapels and room for layers. Falls below the knee."),
    ("stripe", "Striped Linen Shirt", 2690, "Sky blue", "Light linen with a fine stripe and an easy open collar. Wear loose or tucked in."),
    ("hood", "Relaxed Hoodie", 2990, "Grey marl", "Soft brushed fleece, a roomy hood and a dropped shoulder for an oversized fit."),
    ("linen", "Linen Suit", 9990, "Taupe", "A soft, unstructured blazer with matching relaxed trousers in a textured linen weave."),
    ("field", "Utility Overshirt", 3490, "Olive", "A cotton twill layer with a straight hem and workwear pockets. Designed to wear over a tee."),
)
LOOKS = [
    {"id": key, "name": name, "price": price, "colour": colour, "description": description,
     "image": f"/static/look-{index}.webp",
     "sizes": {size: f"{key}-{size.lower()}" for size in ("XS", "S", "M", "L", "XL")}}
    for index, (key, name, price, colour, description) in enumerate(MENSWEAR, 1)
]
SKUS = {
    sku: {"id": sku, "name": look["name"], "image": look["image"],
          "price": look["price"], "size": size, "colour": look["colour"]}
    for look in LOOKS for size, sku in look["sizes"].items()
}
SKUS.update(CATALOG)
COOKIE = "minishop_session"
TTL = 3600
MAX_SESSIONS = 256


class Item(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    product_id: str = Field(min_length=1, max_length=32)


class Quantity(Item):
    quantity: int = Field(ge=1, le=10)


class BodyLimit:
    """Cap actual body bytes, including chunked requests."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body.extend(message.get("body", b""))
            if len(body) > 1024:
                return await JSONResponse({"detail": "Request body too large."}, 413)(scope, receive, send)
            if not message.get("more_body", False):
                break
        delivered = False

        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, replay, send)


def create_app(*, clock=time.monotonic):
    app = FastAPI(title="MiniShop", docs_url=None, redoc_url=None)
    app.add_middleware(BodyLimit)
    sessions = {}
    lock = Lock()
    metrics = Metrics(clock=clock)
    app.state.sessions = sessions
    app.state.metrics = metrics
    secure = os.getenv("MINISHOP_SECURE_COOKIE", "false").lower() == "true"

    @app.middleware("http")
    async def security(request: Request, call_next):
        # Cross-origin browsers need a preflight for this header; CORS is not enabled.
        started = time.perf_counter()
        if request.method == "POST" and request.headers.get("x-minishop-request") != "1":
            metrics.observe(request, 403, time.perf_counter() - started)
            return JSONResponse({"detail": "Missing MiniShop request header."}, 403)
        try:
            response = await call_next(request)
        except Exception:
            metrics.observe(request, 500, time.perf_counter() - started)
            raise
        metrics.observe(request, response.status_code, time.perf_counter() - started)
        if request.url.path == "/api/checkout":
            response.headers["Server-Timing"] = f"checkout;dur={(time.perf_counter() - started) * 1000:.2f}"
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self'; style-src 'self'; script-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        return response

    def cart(request, response):
        now = time.monotonic()
        for key in list(sessions):
            if sessions[key]["expires"] <= now:
                del sessions[key]
        sid = request.cookies.get(COOKIE)
        if sid not in sessions:
            if len(sessions) >= MAX_SESSIONS:
                raise HTTPException(503, "Shop is busy. Please try again later.")
            sid = secrets.token_urlsafe(32)
            sessions[sid] = {"expires": now + TTL, "items": {}}
        sessions[sid]["expires"] = now + TTL
        response.set_cookie(COOKIE, sid, max_age=TTL, httponly=True, secure=secure, samesite="strict")
        return sessions[sid]["items"]

    def summary(items):
        rows = [{**SKUS[key], "quantity": qty, "subtotal": SKUS[key]["price"] * qty} for key, qty in items.items()]
        return {"items": rows, "item_count": sum(items.values()), "total": sum(row["subtotal"] for row in rows), "currency": "INR"}

    def validate(product_id):
        if product_id not in SKUS:
            raise HTTPException(404, "Product not found.")

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/checkout/health")
    def checkout_health():
        fault = metrics.faults.snapshot()
        unavailable = bool(fault and fault["scenario"] == "dependency_unavailable")
        return JSONResponse({"status": "unavailable" if unavailable else "ok"}, 503 if unavailable else 200)

    @app.get("/api/products")
    def products(collection: str = ""):
        return {"products": LOOKS if collection == "menswear" else PRODUCTS, "currency": "INR"}

    @app.get("/api/cart")
    def get_cart(request: Request, response: Response):
        with lock:
            return summary(cart(request, response))

    @app.post("/api/cart/add")
    def add(payload: Quantity, request: Request, response: Response):
        validate(payload.product_id)
        with lock:
            items = cart(request, response)
            quantity = items.get(payload.product_id, 0) + payload.quantity
            if quantity > 10:
                raise HTTPException(422, "Maximum 10 units per product.")
            items[payload.product_id] = quantity
            return summary(items)

    @app.post("/api/cart/update")
    def update(payload: Quantity, request: Request, response: Response):
        validate(payload.product_id)
        with lock:
            items = cart(request, response)
            if payload.product_id not in items:
                raise HTTPException(404, "Product is not in your cart.")
            items[payload.product_id] = payload.quantity
            return summary(items)

    @app.post("/api/cart/remove")
    def remove(payload: Item, request: Request, response: Response):
        validate(payload.product_id)
        with lock:
            items = cart(request, response)
            if payload.product_id not in items:
                raise HTTPException(404, "Product is not in your cart.")
            del items[payload.product_id]
            return summary(items)

    @app.post("/api/checkout")
    async def checkout(request: Request, response: Response):
        # Validate before fault handling; no cart lock is held across an await.
        with lock:
            if not cart(request, response):
                raise HTTPException(409, "Your cart is empty or has expired.")
        fault = metrics.faults.snapshot()
        if fault:
            await metrics.faults.reject_checkout(fault)
        with lock:
            items = cart(request, response)
            if not items:
                raise HTTPException(409, "Your cart is empty or has expired.")
            order = {**summary(items), "order_id": secrets.token_hex(8), "simulated": True, "message": "Demo order confirmed. No payment was taken."}
            items.clear()
            return order

    @app.get("/")
    def index():
        return FileResponse(ROOT / "static" / "index.html")

    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
    app.add_middleware(RequestLoggingMiddleware, service="minishop",
                       environment=os.getenv("ENVIRONMENT", "development"), filename=os.getenv("LOG_FILE", ""))
    return app


class Metrics:
    """Small bounded-cardinality Prometheus registry; no request/session IDs."""
    BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)

    def __init__(self, *, clock=time.monotonic):
        self.lock = Lock()
        self.requests = defaultdict(int)
        # These counters exist even when private demo controls are disabled.
        # Zero means this process observed no probes, not missing telemetry.
        for status in (200, 500):
            self.requests[("demo_probe", "POST", status)] = 0
        self.durations = defaultdict(lambda: [0, 0.0])
        self.bucket_counts = defaultdict(int)
        self.operations = defaultdict(int)
        self.started = time.time()
        self.faults = CheckoutFaults(clock)
        # Explicit zero series allow a pre-fault checkout baseline, without
        # changing the legacy demo_probe series or detector.
        for status in (200, 500, 503, 504):
            self.requests[("checkout", "POST", status)] = 0
        self.durations[("checkout", "POST")] = [0, 0.0]

    def observe(self, request, status, elapsed):
        route = ROUTES.get((request.method, request.url.path), "unmatched")
        method = request.method if request.method in {"GET", "POST", "PUT", "PATCH", "DELETE"} else "OTHER"
        key = (route, method)
        with self.lock:
            self.requests[key + (status,)] += 1
            self.durations[key][0] += 1
            self.durations[key][1] += elapsed
            for bound in self.BUCKETS:
                if elapsed <= bound:
                    self.bucket_counts[(route, method, bound)] += 1
            operation = route if route in {"cart_add", "cart_update", "cart_remove", "checkout"} else None
            if operation:
                self.operations[(operation, "success" if 200 <= status < 300 else "failure")] += 1

    @staticmethod
    def _labels(route, method, extra_name, extra_value):
        return f'route="{route}",method="{method}",{extra_name}="{extra_value}"'

    def exposition(self):
        fault = self.faults.snapshot()
        dependency_up = int(not fault or fault["scenario"] != "dependency_unavailable")
        with self.lock:
            requests = dict(self.requests)
            durations = {key: value.copy() for key, value in self.durations.items()}
            buckets = dict(self.bucket_counts)
            operations = dict(self.operations)
        lines = [
            "# HELP minishop_up Whether the MiniShop metrics endpoint is available.",
            "# TYPE minishop_up gauge",
            "minishop_up 1",
            "# HELP minishop_checkout_dependency_up Application-level demo dependency availability; not container liveness.",
            "# TYPE minishop_checkout_dependency_up gauge",
            f"minishop_checkout_dependency_up {dependency_up}",
            "# HELP minishop_http_requests_total HTTP requests by bounded route, method and status.",
            "# TYPE minishop_http_requests_total counter",
        ]
        for (route, method, status), count in sorted(requests.items()):
            lines.append(f'minishop_http_requests_total{{{self._labels(route, method, "status", status)}}} {count}')
        lines.extend([
            "# HELP minishop_http_request_duration_seconds HTTP request duration in seconds.",
            "# TYPE minishop_http_request_duration_seconds histogram",
        ])
        for (route, method), (count, total) in sorted(durations.items()):
            for bound in self.BUCKETS:
                bucket_count = buckets.get((route, method, bound), 0)
                lines.append(f'minishop_http_request_duration_seconds_bucket{{{self._labels(route, method, "le", bound)}}} {bucket_count}')
            lines.append(f'minishop_http_request_duration_seconds_bucket{{{self._labels(route, method, "le", "+Inf")}}} {count}')
            lines.append(f'minishop_http_request_duration_seconds_sum{{route="{route}",method="{method}"}} {total}')
            lines.append(f'minishop_http_request_duration_seconds_count{{route="{route}",method="{method}"}} {count}')
        lines.extend([
            "# HELP minishop_cart_operations_total Cart mutations and checkout results.",
            "# TYPE minishop_cart_operations_total counter",
        ])
        for (operation, outcome), count in sorted(operations.items()):
            lines.append(f'minishop_cart_operations_total{{operation="{operation}",outcome="{outcome}"}} {count}')
        lines.extend([
            "# HELP minishop_process_start_time_seconds Unix start time of the MiniShop process.",
            "# TYPE minishop_process_start_time_seconds gauge",
            f"minishop_process_start_time_seconds {self.started}",
            "",
        ])
        return "\n".join(lines)


def create_metrics_app(metrics):
    """Metrics-only ASGI listener; the shopping HTTP listener has no /metrics route."""
    metrics_app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @metrics_app.get("/metrics", include_in_schema=False)
    def exposition():
        from fastapi.responses import PlainTextResponse
        return PlainTextResponse(metrics.exposition(), media_type="text/plain; version=0.0.4; charset=utf-8")

    @metrics_app.middleware("http")
    async def metrics_only(request, call_next):
        if request.url.path != "/metrics":
            return JSONResponse({"detail": "Not found."}, 404)
        return await call_next(request)

    return metrics_app


def create_demo_app(metrics, secret, *, clock=time.monotonic, checkout_enabled=False, sustained_enabled=False):
    """Private operator app. Controls fault state but cannot access student carts."""
    demo = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    state_lock = Lock()
    deadline = 0.0
    next_activation = 0.0
    sustained_id = None
    window_start = clock()
    requests = 0
    # Establish zero baselines before the first controlled failure is scraped.
    with metrics.lock:
        for status in (200, 500):
            metrics.requests[("demo_probe", "POST", status)] += 0

    @demo.middleware("http")
    async def guard(request, call_next):
        nonlocal window_start, requests
        now = clock()
        supplied = request.headers.get("authorization", "")
        authorized = len(supplied) <= 256 and secrets.compare_digest(
            supplied.encode(), b"Bearer " + secret
        )
        # Emergency disarm remains authenticated and available after the shared
        # request budget is exhausted. It does not reset activation cooldown.
        emergency = request.method == "POST" and request.url.path in {"/demo/disable", "/demo/checkout/reset"}
        if emergency and not authorized:
            return JSONResponse({"detail": "Unauthorized."}, 401)
        with state_lock:
            if now - window_start >= 60:
                window_start, requests = now, 0
            if requests >= 30 and not emergency:
                return JSONResponse({"detail": "Demo rate limit."}, 429)
            if not emergency:
                requests += 1
        if not authorized:
            return JSONResponse({"detail": "Unauthorized."}, 401)
        # Bound both streamed body bytes and time; never log credentials.
        body = bytearray()
        try:
            async with asyncio.timeout(2):
                async for chunk in request.stream():
                    if len(body) + len(chunk) > 1024:
                        return JSONResponse({"detail": "Request body too large."}, 413)
                    body.extend(chunk)
        except TimeoutError:
            return JSONResponse({"detail": "Request body timeout."}, 408)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @demo.post("/demo/activate")
    def activate():
        nonlocal deadline, next_activation
        with state_lock:
            now = clock()
            if metrics.faults.status()["active"] or metrics.faults.status()["pending_slow_requests"]:
                raise HTTPException(409, "Checkout demonstration is active.")
            if now < deadline:
                raise HTTPException(409, "Demo already armed.")
            if now < next_activation:
                raise HTTPException(429, "Activation cooldown.")
            deadline = next_activation = now + 60
        return {"armed": True, "expires_in_seconds": 60}

    def sustained_remaining():
        if sustained_id is None:
            return 0
        state = metrics.faults.status()
        return state["expires_in_seconds"] if state["fault_id"] == sustained_id else 0

    if sustained_enabled:
        @demo.post("/demo/sustain")
        def sustain(request: Request):
            nonlocal next_activation, sustained_id
            if request.scope.get("server") is not None:
                raise HTTPException(404, "Private socket only.")
            with state_lock:
                now = clock()
                if now < next_activation or now < deadline:
                    raise HTTPException(429, "Activation cooldown.")
                state = metrics.faults.activate(FaultRequest(scenario="checkout_http_500", ttl_seconds=120))
                sustained_id = state["fault_id"]
                next_activation = now + 60
                return {"armed": True, "expires_in_seconds": state["expires_in_seconds"]}

    @demo.post("/demo/probe")
    def probe(request: Request):
        nonlocal deadline
        started = time.perf_counter()
        with state_lock:
            failed = clock() < deadline or sustained_remaining() > 0
            deadline = 0.0
        status = 500 if failed else 200
        metrics.observe(request, status, time.perf_counter() - started)
        return JSONResponse({"simulated": True, "status": "controlled_failure" if failed else "ok"}, status)

    @demo.post("/demo/disable")
    def disable():
        nonlocal deadline
        with state_lock:
            deadline = 0.0
            if sustained_remaining():
                metrics.faults.reset()
        return {"armed": False}

    @demo.get("/demo/status")
    def status():
        with state_lock:
            remaining = max(0.0, deadline - clock(), sustained_remaining())
        return {"armed": remaining > 0, "expires_in_seconds": remaining}

    if checkout_enabled:
        @demo.post("/demo/checkout/activate")
        def activate_checkout(payload: FaultRequest):
            with state_lock:
                if clock() < deadline:
                    raise HTTPException(409, "Probe demonstration is armed.")
                return metrics.faults.activate(payload)

        @demo.post("/demo/checkout/reset")
        def reset_checkout():
            return metrics.faults.reset()

        @demo.get("/demo/checkout/status")
        def checkout_status():
            return metrics.faults.status()

        @demo.get("/demo/checkout/events")
        def checkout_events():
            return metrics.faults.audit()

    demo.add_middleware(RequestLoggingMiddleware, service="minishop",
                        environment=os.getenv("ENVIRONMENT", "development"), filename=os.getenv("LOG_FILE", ""))
    return demo


def configured_demo_app(metrics):
    if os.getenv("MINISHOP_DEMO_ENABLED", "false").lower() != "true":
        return None
    try:
        with open(os.getenv("MINISHOP_DEMO_SECRET_FILE", "/run/secrets/minishop_demo"), "rb") as source:
            raw = source.read(131)
        if len(raw) > 130:
            raise ValueError("Oversized secret file")
        secret = raw.rstrip(b"\r\n")
        if not 32 <= len(secret) <= 128 or any(b < 33 or b > 126 for b in secret):
            raise ValueError("Invalid secret")
    except (OSError, ValueError):
        # Fail closed for the optional listener without interrupting shopping.
        return None
    return create_demo_app(metrics, secret, sustained_enabled=(
        os.getenv("MINISHOP_SUSTAINED_DEMO_ENABLED", "false").lower() == "true"
        and os.getenv("MINISHOP_DEMO_SOCKET_ENABLED", "false").lower() == "true"
    ), checkout_enabled=(
        os.getenv("MINISHOP_CHECKOUT_DEMO_ENABLED", "false").lower() == "true"))


app = create_app()
metrics_app = create_metrics_app(app.state.metrics)
