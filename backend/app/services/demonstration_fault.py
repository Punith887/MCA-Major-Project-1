"""Fixed private probe client. No shell, Docker or restart API."""
import json
import re
from time import monotonic

import httpx
from fastapi import HTTPException


def demo_request(settings, action, *, transport=None):
    routes = {"sustain": ("POST", "/demo/sustain"), "activate": ("POST", "/demo/activate"), "probe": ("POST", "/demo/probe"),
              "stop": ("POST", "/demo/disable"), "status": ("GET", "/demo/status")}
    method, path = routes[action]
    try:
        with open(settings.minishop_demo_secret_file, "rb") as source:
            raw = source.read(131)
        secret = raw.rstrip(b"\r\n")
        if len(raw) > 130 or not re.fullmatch(rb"[\x21-\x7e]{32,128}", secret):
            raise ValueError("Invalid credential")
        deadline = monotonic() + 3
        with httpx.Client(transport=transport or httpx.HTTPTransport(
                uds="/run/minishop-demo/control.sock", retries=0),
                base_url="http://minishop-demo", trust_env=False, follow_redirects=False,
                timeout=2, headers={"Authorization": "Bearer " + secret.decode("ascii"),
                                    "Accept-Encoding": "identity"}) as client:
            with client.stream(method, path) as response:
                if response.status_code in (409, 429):
                    raise HTTPException(response.status_code, "Demo busy or rate-limited. Stop remains available.")
                if response.status_code != 200 and not (action == "probe" and response.status_code == 500):
                    raise ValueError("Unexpected response")
                if response.headers.get("content-encoding", "identity") != "identity":
                    raise ValueError("Unexpected encoding")
                body = bytearray()
                for chunk in response.iter_bytes():
                    if monotonic() > deadline or len(body) + len(chunk) > 2048:
                        raise ValueError("Oversized response")
                    body.extend(chunk)
                if monotonic() > deadline:
                    raise ValueError("Response deadline exceeded")
                data = json.loads(body)
                if action == "probe":
                    if data.get("simulated") is not True or data.get("status") != (
                            "controlled_failure" if response.status_code == 500 else "ok"):
                        raise ValueError("Invalid probe response")
                    return {"http_status": response.status_code}
                if type(data.get("armed")) is not bool:
                    raise ValueError("Invalid status")
                remaining = data.get("expires_in_seconds", 0)
                if type(remaining) not in (int, float) or not 0 <= remaining <= (120 if action in ("sustain", "status") else 60):
                    raise ValueError("Invalid expiry")
                return {"armed": data["armed"], "expires_in_seconds": remaining}
    except (OSError, ValueError, TypeError, AttributeError, httpx.HTTPError):
        raise HTTPException(503, "Private demo control unavailable; outcome unconfirmed. Use Stop or await expiry.") from None


def health_check(*, transport=None):
    try:
        with httpx.Client(transport=transport, timeout=2, trust_env=False, follow_redirects=False) as client:
            with client.stream("GET", "http://minishop:8010/health") as response:
                return response.status_code == 200
    except httpx.HTTPError:
        return False
