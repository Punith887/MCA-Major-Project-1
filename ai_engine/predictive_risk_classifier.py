"""Classify current and forecast utilization for risk tracking."""

from math import isfinite


def classify_metric_risk(result: dict) -> str | None:
    """Return normal, high, critical, or unavailable (None)."""

    try:
        if result["data_quality"]["status"] != "valid":
            return None

        current = float(result["current_value"])
        predictions = result["predictions"]

        if len(predictions) != 3:
            return None

        if {point["minutes"] for point in predictions} != {5, 15, 30}:
            return None

        values = [current] + [
            float(point["predicted_value"])
            for point in predictions
        ]

        if any(
            not isfinite(value) or not 0 <= value <= 100
            for value in values
        ):
            return None

        peak = max(values)

        if peak >= 90:
            return "critical"

        if peak >= 80:
            return "high"

        return "normal"

    except (KeyError, TypeError, ValueError, OverflowError):
        return None
