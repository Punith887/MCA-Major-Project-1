import io
import json
import logging

from fastapi.testclient import TestClient
import app as shop
from structured_logging import JsonFormatter


def test_shop_and_private_control_log_rejections_without_secrets():
    logger = logging.getLogger("aiops.events.minishop")
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter("minishop", "test"))
    original, level = logger.handlers[:], logger.level
    logger.handlers = [handler]
    logger.setLevel(logging.INFO)
    try:
        with TestClient(shop.create_app()) as client:
            response = client.post("/api/checkout?token=secret", headers={"Authorization": "Bearer private"})
            assert response.status_code == 403 and "x-request-id" in response.headers
        with TestClient(shop.create_demo_app(shop.Metrics(), b"test-only-secret")) as client:
            assert client.post("/demo/activate").status_code == 401
        records = [json.loads(line) for line in stream.getvalue().splitlines()]
        assert [r["status_code"] for r in records] == [403, 401]
        assert all(r["service"] == "minishop" for r in records)
        assert "private" not in stream.getvalue() and "secret" not in stream.getvalue()
    finally:
        logger.handlers, logger.level = original, level
