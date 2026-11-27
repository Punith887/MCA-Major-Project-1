"""Serve shopping and metrics ASGI apps on separate container-only ports."""
import socket
import os
from structured_logging import configure_server_logging

import uvicorn

from app import app as shop_app, metrics_app, configured_demo_app
from fastapi.responses import JSONResponse


class Dispatch:
    def __init__(self, demo_app=None):
        self.demo_app = demo_app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            await shop_app(scope, receive, send)
            return
        port = (scope.get("server") or (None, None))[1]
        target = {8010: shop_app, 9100: metrics_app, 9110: self.demo_app}.get(port)
        if target is None:
            await JSONResponse({"detail": "Not found."}, 404)(scope, receive, send)
            return
        await target(scope, receive, send)


def listener_addresses(demo_app):
    return [("0.0.0.0", 8010), ("0.0.0.0", 9100)] + (
        [("127.0.0.1", 9110)] if demo_app is not None else []
    )


def main():
    demo_app = configured_demo_app(shop_app.state.metrics)
    sockets = []
    for host, port in listener_addresses(demo_app):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((host, port))
        sock.listen(2048)
        sock.setblocking(False)
        sockets.append(sock)
    try:
        config = uvicorn.Config(Dispatch(demo_app), host="0.0.0.0", workers=1, access_log=False)
        configure_server_logging("minishop", os.getenv("ENVIRONMENT", "development"), os.getenv("LOG_FILE", ""))
        uvicorn.Server(config).run(sockets=sockets)
    finally:
        for sock in sockets:
            sock.close()


if __name__ == "__main__":
    main()
