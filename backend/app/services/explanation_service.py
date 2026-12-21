"""Advisory generation shared by manual POST and the opt-in incident worker."""
import asyncio
import json
import math
import re
from threading import Lock
from time import monotonic

import httpx

from app.services.grounding import concepts, http_sample
from app.schemas.insight import InsightContent, InsightRead
from app.services.gemini_provider import ProviderFailure, generate_gemini

_generation_lock = Lock()
FEATURES = {"cpu_cores", "memory_bytes", "request_rate", "error_rate"}


def _local_request(evidence, model):
    return {
        "model": model, "stream": False, "keep_alive": 0,
        "options": {"temperature": 0, "num_predict": 200, "num_ctx": 2048, "num_thread": 2},
        "system": "Summarize only the supplied incident measurements. State uncertainty. Do not claim root cause, predict failure, give commands or propose automatic actions.",
        "prompt": json.dumps(evidence, allow_nan=False),
    }


def _local_summary(body):
    payload = json.loads(body)
    generated = payload.get("response")
    if payload.get("done") is not True or not isinstance(generated, str) or not 1 <= len(generated.strip()) <= 2000:
        raise ValueError("Invalid generation response")
    return generated.strip()


def incident_evidence(anomalies):
    return [{
        "anomaly_id": str(item.id), "observed_at": item.detected_at.isoformat(),
        "metrics": {key: value for key, value in (
                        item.detected_features.items() if isinstance(item.detected_features, dict) else ()
                    )
                    if key in FEATURES and isinstance(value, (int, float))
                    and not isinstance(value, bool) and -1e100 < value < 1e100
                    and math.isfinite(value)},
    } for item in anomalies[:5]]


def explain_incident(incident, anomalies, *, model="", transport=None):
    evidence = incident_evidence(anomalies)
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
            with client.stream("POST", "http://127.0.0.1:11434/api/generate", json=_local_request(evidence, model)) as response:
                response.raise_for_status()
                body = bytearray()
                for chunk in response.iter_bytes():
                    body.extend(chunk)
                    if len(body) > 16384:
                        raise ValueError("Oversized generation response")
                generated = _local_summary(body)
        result.update(mode="local_model", summary=generated, fallback_reason=None)
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        result["fallback_reason"] = "Local generation unavailable or invalid; deterministic explanation used."
    finally:
        _generation_lock.release()
    return result


async def _generate_local(evidence, settings, *, transport=None):
    """Same local protocol, with cancellable I/O for the new POST deadline."""
    if "cloud" in settings.local_explanation_model.lower():
        raise ProviderFailure("not_configured")
    if not _generation_lock.acquire(blocking=False):
        raise ProviderFailure("busy")
    try:
        async with httpx.AsyncClient(
            timeout=settings.insight_timeout_seconds, transport=transport, trust_env=False,
        ) as client:
            payload = _local_request(evidence, settings.local_explanation_model)
            payload["options"]["num_predict"] = min(200, settings.insight_max_output_tokens)
            async with client.stream("POST", "http://127.0.0.1:11434/api/generate", json=payload) as response:
                response.raise_for_status()
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > 16384:
                        raise ValueError("Oversized generation response")
                return _local_summary(body)
    finally:
        _generation_lock.release()


class InsightGate:
    """Process-local admission control: bounded concurrency, no waiting queue."""
    def __init__(self, clock=monotonic):
        self._lock = Lock()
        self._clock = clock
        self._active = 0
        self._next_request = 0.0

    def enter(self, settings):
        with self._lock:
            now = self._clock()
            if self._active >= settings.insight_max_concurrent:
                return "busy", None
            if now < self._next_request:
                return "throttled", max(1, math.ceil(self._next_request - now))
            self._active += 1
            self._next_request = now + settings.insight_min_interval_seconds
            return None, None

    def leave(self, cooldown=0):
        with self._lock:
            self._active -= 1
            self._next_request = max(self._next_request, self._clock() + cooldown)


_insight_gate = InsightGate()
_SENSITIVE_OUTPUT = re.compile(
    r"https?://|\b(?:\d{1,3}\.){3}\d{1,3}\b|\b[\w.+-]+@[\w.-]+\b|"
    r"\b(?:password|secret|token|api[_ -]?key|authorization|cookie)\s*[:=]|"
    r"\bBearer\s+\S+|\bAIza[\w-]+|-----BEGIN |\beyJ[\w-]+\.[\w-]+\."
    r"|\b(?:[a-f0-9]{0,4}:){2,}[a-f0-9:]+\b|\b[\w-]+\.(?:internal|local|corp)\b",
    re.IGNORECASE,
)


def _validate_content(raw, evidence, settings):
    if not isinstance(raw, str) or len(raw) > settings.insight_max_output_chars:
        raise ValueError("Invalid response size")
    content = InsightContent.model_validate_json(raw)
    refs = {item["reference"] for item in evidence}
    used = set(content.evidence_refs)
    for observation in content.observations:
        used.update(observation.evidence_refs)
    if not used.issubset(refs) or (refs and not content.evidence_refs):
        raise ValueError("Invalid evidence reference")
    text = content.model_dump_json()
    key = settings.gemini_api_key.get_secret_value()
    if _SENSITIVE_OUTPUT.search(text) or (key and key in text):
        raise ValueError("Unsafe response content")
    return content


async def generate_insights(incident, anomalies, settings, *, gemini=None, gate=None, knowledge=None, log_counts=None):
    """Fail closed without exposing provider exceptions."""
    base = explain_incident(incident, anomalies)
    evidence = [
        {"reference": f"E{index}", "observed_at": item["observed_at"], "metrics": item["metrics"]}
        for index, item in enumerate(base["evidence"], 1) if item["metrics"]
    ]
    http = http_sample(incident)
    observations = []
    checks = ["Review measurement freshness and workload context."]
    if http:
        evidence = [{"reference": "E1", **http}] + [
            {**item, "reference": f"E{i}"} for i, item in enumerate(evidence[:4], 2)]
        metrics = http["metrics"]
        repeats = sum(row.get("same_http_signal") is True
                      for row in (knowledge or {}).get("similar_incidents", [])[:5])
        base["summary"] = (
            f'MiniShop demo probe POST recorded {metrics["http_500_delta"]} new HTTP 500 responses '
            f'over {metrics["window_seconds"]:.2f} seconds. This counter does not establish an outage.')
        observations = [{"text": "Possible cause is a controlled probe failure. "
                         "An unexpected handler exception remains possible.",
                         "evidence_refs": ["E1"]}]
        checks = ["Compare the sample window with approved demo probe activity.",
                  "Review redacted handler errors and traces during the interval.",
                  "Compare later counter deltas and normal request health before inferring recovery."]
    elif evidence:
        for item in evidence:
            keys = item["metrics"]
            if keys.get("error_rate", 0) > 0:
                observations.append({"text": "Errors may reflect application or dependency failures.",
                                     "evidence_refs": [item["reference"]]})
                checks.append("Compare application errors with upstream failures in the same window.")
                break
            if "cpu_cores" in keys or "memory_bytes" in keys:
                observations.append({"text": "Workload variation may explain unusual resource usage. "
                                     "Saturation requires baseline and limit comparisons.",
                                     "evidence_refs": [item["reference"]]})
                checks.append("Compare CPU and working set with limits, traffic and recent baselines.")
                break
    fallback = InsightRead(
        summary=base["summary"], evidence_refs=[item["reference"] for item in evidence],
        observations=observations, uncertainties=["These observations alone do not establish root cause."],
        suggested_checks=checks,
        evidence=evidence, provider="deterministic", requested_provider=settings.insight_provider,
        model=None, fallback_reason=None, knowledge=knowledge,
    )
    if settings.insight_provider == "deterministic":
        return fallback
    if not evidence:
        return fallback.model_copy(update={"fallback_reason": "no_evidence"})
    if (settings.insight_provider == "gemini" and (
        not settings.gemini_api_key.get_secret_value().strip() or not settings.gemini_model
    )) or (settings.insight_provider == "local" and not settings.local_explanation_model):
        return fallback.model_copy(update={"fallback_reason": "not_configured"})
    admission = gate if gate is not None else _insight_gate
    reason, retry = admission.enter(settings)
    if reason:
        return fallback.model_copy(update={"fallback_reason": reason, "retry_after_seconds": retry})
    cooldown = 0
    try:
        # Covers transport, generation and response parsing. No retries extend this budget.
        async with asyncio.timeout(settings.insight_timeout_seconds):
            if settings.insight_provider == "local":
                summary = await _generate_local(evidence, settings)
                raw = InsightContent(
                    summary=summary, evidence_refs=fallback.evidence_refs,
                    observations=[], uncertainties=fallback.uncertainties,
                    suggested_checks=fallback.suggested_checks,
                ).model_dump_json()
                model = settings.local_explanation_model
            else:
                generate = gemini if gemini is not None else generate_gemini
                # Never export operator prose: pattern-based redaction cannot prove
                # that a title, symptom or cause contains no secrets or raw logs.
                # Only fixed metric topics leave the server; full references stay
                # in the owner-authorized response, not in the cloud prompt.
                context = []
                if log_counts is not None:
                    context.append({"recent_log_events": log_counts["total"],
                                    "recent_log_http_5xx": log_counts["errors"]})
                for article in (knowledge or {}).get("articles", [])[:5]:
                    words = set(re.findall(r"[a-z_]+", " ".join(
                        article[key][:400] for key in ("title", "symptoms", "causes")
                    ).lower()))
                    topics = sorted(words & {"cpu", "memory", "cpu_cores", "memory_bytes", "request_rate", "error_rate"})
                    if http:
                        topics = sorted(set(topics) | concepts(set(re.findall(
                            r"[a-z0-9]+", " ".join(article[k][:400] for k in ("title", "symptoms", "causes")).lower()))))
                    if topics:
                        context.append({"metric_topics": topics})
                if http:
                    context.append({"prior_same_resource_http_500_matches": repeats})
                raw = await generate(evidence, settings, knowledge=context) if context else await generate(evidence, settings)
                model = settings.gemini_model
            content = _validate_content(raw, evidence, settings)
            if http and "E1" not in content.evidence_refs:
                raise ValueError("Missing HTTP citation")
            if observations and settings.insight_provider == "gemini":
                content.observations = (fallback.observations + content.observations)[:5]
                content.suggested_checks = list(dict.fromkeys(checks + content.suggested_checks))[:5]
            return InsightRead(
                **content.model_dump(), evidence=evidence, provider=settings.insight_provider,
                requested_provider=settings.insight_provider, model=model, fallback_reason=None, knowledge=knowledge,
            )
    except (TimeoutError, httpx.TimeoutException):
        reason = "timeout"
    except ProviderFailure as exc:
        reason = exc.reason if exc.reason in {
            "not_configured", "busy", "rate_limited", "invalid_response", "provider_unavailable",
        } else "provider_unavailable"
        if reason == "rate_limited":
            cooldown = (max(1, min(300, exc.retry_after))
                        if type(exc.retry_after) is int else settings.insight_rate_limit_cooldown_seconds)
            retry = cooldown
    except (ValueError, TypeError):
        reason = "invalid_response"
    except Exception:
        # SDK/network/optional-dependency failures must not expose errors or evidence.
        reason = "provider_unavailable"
    finally:
        admission.leave(cooldown)
    return fallback.model_copy(update={"fallback_reason": reason, "retry_after_seconds": retry})
