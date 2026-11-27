"""Lightweight predictive infrastructure alert rules."""

from math import isfinite


def evaluate_predictive_alerts(
    forecast: dict,
    *,
    resource: str,
) -> list[dict]:
    """Generate one predictive alert per metric when risk increases."""

    alerts = []

    for metric in ("cpu", "memory"):
        result = forecast[metric]

        if result["data_quality"]["status"] != "valid":
            continue

        current = float(result["current_value"])

        if not isfinite(current) or not 0 <= current <= 100:
            continue

        if current >= 90:
            continue

        threshold = 90 if current >= 80 else 80

        candidates = sorted(
            (
                point
                for point in result["predictions"]
                if point["minutes"] in (5, 15, 30)
                and isfinite(point["predicted_value"])
                and threshold <= point["predicted_value"] <= 100
            ),
            key=lambda point: point["minutes"],
        )

        if not candidates:
            continue

        first = candidates[0]
        peak = max(
            candidates,
            key=lambda point: point["predicted_value"],
        )

        severity = (
            "critical"
            if peak["predicted_value"] >= 90
            else "high"
        )

        alerts.append({
            "alert_type": "predictive_utilization",
            "resource": resource,
            "metric": metric,
            "severity": severity,
            "current_value": current,
            "threshold": threshold,
            "predicted_value": first["predicted_value"],
            "minutes_until_threshold": first["minutes"],
            "predicted_at": first["timestamp"],
            "peak_predicted_value": peak["predicted_value"],
            "peak_horizon_minutes": peak["minutes"],
            "algorithm": result["algorithm"],
            "forecast_mae": result["validation"]["mae"],
            "forecast_warnings": list(result["warnings"]),
            "message": (
                f"{metric.upper()} utilization is predicted "
                f"to reach {first['predicted_value']:.2f}% "
                f"within {first['minutes']} minutes."
            ),
        })

    return alerts
