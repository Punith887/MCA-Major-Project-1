"""Local domain concepts and strict projection of MiniShop counter events."""
import json
from datetime import datetime, timezone

CONCEPTS = {
    "http_500": {"500", "5xx", "http500", "servererror"},
    "cpu": {"cpu", "processor", "cores", "compute"},
    "memory": {"memory", "ram", "heap", "rss", "oom"},
    "latency": {"slow", "latency", "timeouts", "timeout", "delay"},
    "traffic": {"requests", "traffic", "throughput", "qps"},
}


def concepts(words):
    result = {name for name, aliases in CONCEPTS.items() if words & aliases}
    if {"server", "error"} <= words:
        result.add("http_500")
    return result


def similarity(query, candidate):
    def overlap(a, b):
        return len(a & b) / max(1, len(a | b))

    lexical = overlap(query, candidate)
    semantic = overlap(concepts(query), concepts(candidate))
    return round(0.55 * lexical + 0.45 * semantic, 4)


def http_sample(incident):
    raw = getattr(incident, "description", None)
    if not isinstance(raw, str) or len(raw) > 4096:
        return None
    try:
        data = json.loads(raw)
        expected = {"detector": "HTTP counter rule (not Isolation Forest)",
                    "metric": "minishop_http_requests_total", "job": "minishop",
                    "route": "demo_probe", "method": "POST", "status": "500"}
        if not isinstance(data, dict) or not expected.items() <= data.items():
            return None
        old, new, delta = (data[k] for k in ("previous_counter", "counter", "errors_detected"))
        if not all(type(n) is int and 0 <= n < 2**53 for n in (old, new, delta)):
            return None
        start, end = data["previous_sample_time"], data["sample_time"]
        if not all(type(t) in (float, int) and 0 < t < 253402300799 for t in (start, end)):
            return None
        if not (start < end and new - old == delta > 0):
            return None
        return {"observed_at": datetime.fromtimestamp(end, timezone.utc).isoformat(),
                "metrics": {"http_500_delta": delta, "previous_counter": old,
                            "counter": new, "window_seconds": end - start}}
    except (KeyError, ValueError, TypeError, RecursionError, OverflowError, OSError):
        return None
