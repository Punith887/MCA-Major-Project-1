"""On-demand local advisory generation; no tools, actions, downloads or cloud URL."""
import json
import math
from threading import Lock

import httpx

_generation_lock = Lock()
FEATURES = {"cpu_cores", "memory_bytes", "request_rate", "error_rate"}


def explain_incident(incident, anomalies, *, model="", transport=None):
    evidence = [{
        "anomaly_id": str(item.id), "observed_at": item.detected_at.isoformat(),
        "metrics": {key: value for key, value in item.detected_features.items()
                    if key in FEATURES and isinstance(value, (int, float))
                    and not isinstance(value, bool) and math.isfinite(value)},
    } for item in anomalies[:5]]
    summary = (
        f"Incident is {incident.status.value}, with {incident.severity.value} severity. "
        f"{len(evidence)} recent linked anomaly samples are available. "
        "Isolation Forest flags unusual observations; its score is not a failure probability. "
        "These observations alone do not establish root cause. Review the measurements, "
        "collection freshness and workload context before deciding on action."
    )
    result = {"mode": "deterministic", "summary": summary, "evidence": evidence,
              "advisory_only": True, "fallback_reason": "Local generation disabled or no evidence."}
    if not model or not evidence or "cloud" in model.lower():
        return result
    if not _generation_lock.acquire(blocking=False):
        result["fallback_reason"] = "Local generator busy."
        return result
    try:
        # Only numeric allowlisted evidence is sent; titles, logs and descriptions
        # are untrusted and deliberately excluded. No model output controls actions.
        with httpx.Client(timeout=10, transport=transport, trust_env=False) as client:
            with client.stream("POST", "http://127.0.0.1:11434/api/generate", json={
                "model": model, "stream": False, "keep_alive": 0,
                "options": {"temperature": 0, "num_predict": 200, "num_ctx": 2048, "num_thread": 2},
                "system": "Summarize only the supplied incident measurements. State uncertainty. Do not claim root cause, predict failure, give commands or propose automatic actions.",
                "prompt": json.dumps(evidence, allow_nan=False),
            }) as response:
                response.raise_for_status()
                body = bytearray()
                for chunk in response.iter_bytes():
                    body.extend(chunk)
                    if len(body) > 16384:
                        raise ValueError("Oversized generation response")
                payload = json.loads(body)
                generated = payload.get("response")
                if payload.get("done") is not True or not isinstance(generated, str) or not 1 <= len(generated.strip()) <= 2000:
                    raise ValueError("Invalid generation response")
        result.update(mode="local_model", summary=generated.strip(), fallback_reason=None)
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        result["fallback_reason"] = "Local generation unavailable or invalid; deterministic explanation used."
    finally:
        _generation_lock.release()
    return result
