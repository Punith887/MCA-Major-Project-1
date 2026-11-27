"""Explainable five-minute log findings, never failure probabilities."""
from collections import Counter
from datetime import datetime, timedelta
from statistics import median


def analyze_logs(events, start, end, *, truncated=False, invalid_entries=0):
    if truncated or invalid_entries:
        return {"status": "incomplete_data", "findings": [], "sample_count": len(events)}
    boundary = end - timedelta(minutes=5)
    current, baseline = [], []
    for item in events:
        stamp = datetime.fromisoformat(item["timestamp"])
        (current if stamp >= boundary else baseline).append(item)
    findings = []

    def add(category, count, explanation, severity="warning"):
        findings.append({"category": category, "count": count, "severity": severity,
                         "window_start": max(start, boundary).isoformat(), "window_end": end.isoformat(),
                         "explanation": explanation})

    errors = [row for row in current if row["level"] in {"ERROR", "CRITICAL"}]
    if len(errors) >= 5 and len(errors) / max(1, len(current)) >= .2:
        add("error_burst", len(errors), "At least five errors and a 20% error fraction in the latest five minutes.")
    http = [r for r in current if isinstance(r.get("status_code"), int) and 500 <= r["status_code"] <= 599]
    if len(http) >= 5:
        add("repeated_http_failure", len(http), "At least five observed HTTP 5xx responses in five minutes.")
    categories = Counter(r.get("error_category") for r in current)
    for category in ("timeout", "database_failure", "authentication_failure", "connection_failure"):
        if categories[category] >= 5:
            add(category, categories[category], "Repeated classified events; classification does not establish root cause.")
    # Require observed activity in ten distinct baseline minutes, not fabricated zeros.
    buckets = Counter(datetime.fromisoformat(r["timestamp"]).replace(second=0, microsecond=0) for r in baseline)
    ready = len(buckets) >= 10 and (end - start).total_seconds() >= 900
    if ready:
        rates = list(buckets.values())
        center = median(rates)
        mad = median(abs(value - center) for value in rates)
        if len(current) / 5 > max(center * 3, center + 6 * max(mad, 1)):
            add("volume_increase", len(current), "Observed volume exceeds the active-minute median/MAD baseline. Collection continuity is not established.", "info")
        known = {r.get("exception_type") for r in baseline}
        novel = Counter(r.get("exception_type") for r in current if r.get("exception_type") not in known)
        for name, count in sorted(novel.items(), key=lambda pair: str(pair[0])):
            if name and count >= 5:
                add("new_exception_pattern", count, f"Repeated exception class {name} was absent from the observed baseline.")
    return {"status": "ready" if ready else "collecting_baseline", "findings": findings,
            "sample_count": len(events), "baseline_active_minutes": len(buckets),
            "collection_continuity": "unverified"}
