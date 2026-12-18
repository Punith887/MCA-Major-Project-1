"""Phase 13C. Offline summary by default. No fault, Docker or authorization API."""
import argparse
import json
import math
import time
from pathlib import Path


def record(path):
    import httpx

    with path.open("x", buffering=1) as out, httpx.Client(
        base_url="http://minishop:8010", trust_env=False, timeout=1.5,
        headers={"X-MiniShop-Request": "1"},
    ) as client:
        deadline = time.monotonic() + 480
        for cycle in range(96):
            start = time.monotonic()
            if start >= deadline or path.with_suffix(".stop").exists():
                break
            for route, body in [("cart/add", {"product_id": "watch", "quantity": 1}),
                                ("checkout", None)]:
                if time.monotonic() >= deadline or path.with_suffix(".stop").exists():
                    return
                now = time.monotonic()
                event = dict(at=time.time(), cycle=cycle, route=route, status=None, ok=False)
                try:
                    response = client.post("/api/" + route, json=body)
                    event["status"] = response.status_code
                    event["ok"] = response.status_code == 200 and (
                        route != "checkout" or response.json().get("simulated") is True)
                except (httpx.HTTPError, ValueError, AttributeError) as exc:
                    event["error"] = type(exc).__name__
                event["ms"] = round(1000 * (time.monotonic() - now), 2)
                print(json.dumps(event), file=out)
                if not event["ok"]:
                    client.cookies.clear()
                    break
            time.sleep(max(0, start + 5 - time.monotonic()))


def metrics(rows):
    checkouts = [r for r in rows if r["route"] == "checkout"]
    times = sorted(r["ms"] for r in checkouts if r["status"] is not None)
    return dict(journeys=sum(r["route"] == "cart/add" for r in rows),
                http_errors=sum((r["status"] or 0) >= 400 for r in rows),
                transport_errors=sum(r["status"] is None for r in rows),
                checkout_attempts=len(checkouts), checkout_success=sum(r["ok"] for r in checkouts),
                checkout_ms={str(p): times[math.ceil(p * len(times) / 100) - 1] if times else None
                             for p in (50, 95)})


def summary(path, timeline):
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    t = json.loads(timeline.read_text())
    keys = ["first_probe_500", "first_detection", "admitted", "new_epoch", "verified"]
    stamps = [t[k] for k in keys]
    if stamps != sorted(stamps) or not all(math.isfinite(x) for x in stamps):
        raise ValueError("Check evidence timestamps")
    a, b, c, d, e = stamps
    return dict(detection_s=b-a, admission_s=c-a, recovery_from_admission_s=e-c,
                verification_from_epoch_s=e-d, total_s=e-a,
                baseline=metrics([r for r in rows if r["at"] < a]),
                incident=metrics([r for r in rows if a <= r["at"] < e]),
                recovered=metrics([r for r in rows if r["at"] >= e]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("events", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--timeline", type=Path)
    mode.add_argument("--approved-live-traffic", action="store_true")
    args = parser.parse_args()
    if args.approved_live_traffic:
        record(args.events)
    else:
        print(json.dumps(summary(args.events, args.timeline), indent=2))
