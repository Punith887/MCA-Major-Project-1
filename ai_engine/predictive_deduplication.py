"""Predictive alert deduplication and risk transition rules."""

from hashlib import sha256


RISK_RANK = {
    "normal": 0,
    "high": 1,
    "critical": 2,
}


def evaluate_transition(
    previous_risk: str,
    current_risk: str | None,
) -> dict:
    """Evaluate a risk transition without database side effects."""

    if previous_risk not in RISK_RANK:
        raise ValueError("Invalid previous risk.")

    if current_risk is None:
        return {
            "save_alert": False,
            "next_risk": previous_risk,
            "reason": "telemetry_unavailable",
        }

    if current_risk not in RISK_RANK:
        raise ValueError("Invalid current risk.")

    if current_risk == "normal":
        return {
            "save_alert": False,
            "next_risk": "normal",
            "reason": "risk_cleared",
        }

    if RISK_RANK[current_risk] > RISK_RANK[previous_risk]:
        return {
            "save_alert": True,
            "next_risk": current_risk,
            "reason": (
                "new_alert"
                if previous_risk == "normal"
                else "risk_escalation"
            ),
        }

    return {
        "save_alert": False,
        "next_risk": previous_risk,
        "reason": "duplicate_suppressed",
    }


def build_fingerprint(
    resource_id: str,
    metric: str,
    severity: str,
    episode_id: str,
) -> str:
    """Generate a stable identifier for an alert episode."""

    if metric not in ("cpu", "memory"):
        raise ValueError("Invalid metric.")

    if severity not in ("high", "critical"):
        raise ValueError("Invalid severity.")

    if not resource_id or not episode_id:
        raise ValueError("Missing alert identity.")

    payload = "|".join(
        (resource_id, metric, severity, episode_id)
    )

    return sha256(payload.encode("utf-8")).hexdigest()
