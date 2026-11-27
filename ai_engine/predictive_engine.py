"""Lightweight infrastructure resource forecasting."""

from datetime import datetime, timedelta, timezone

import numpy as np
from sklearn.linear_model import LinearRegression

MIN_SAMPLES = 30
HORIZONS = (5, 15, 30)


class InsufficientDataError(ValueError):
    """Raised when reliable forecasting data is unavailable."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "insufficient_data",
        data_quality: dict | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.data_quality = data_quality


def classify_risk(value: float) -> str:
    if value >= 90:
        return "critical"
    if value >= 80:
        return "high"
    if value >= 60:
        return "moderate"
    return "normal"


def forecast_metric(
    timestamps: list[datetime],
    values: list[float],
    *,
    now: datetime | None = None,
) -> dict:
    """Forecast percentage utilization from historical observations."""

    now = now or datetime.now(timezone.utc)

    if len(timestamps) != len(values):
        raise ValueError("Timestamp and value counts differ.")

    samples = {}

    for timestamp, value in zip(timestamps, values):
        if timestamp.tzinfo is None:
            continue

        value = float(value)

        if (
            np.isfinite(value)
            and 0 <= value <= 100
            and now - timedelta(minutes=60) <= timestamp <= now
        ):
            samples[timestamp] = value

    ordered = sorted(samples.items())
    data_quality = assess_data_quality(ordered, now=now)

    if len(ordered) < MIN_SAMPLES:
        raise InsufficientDataError(
            "At least 30 valid historical samples are required.",
            code="insufficient_samples",
            data_quality={**data_quality, "status": "insufficient"},
        )

    latest = ordered[-1][0]

    if (now - latest).total_seconds() > 120:
        raise InsufficientDataError(
            "Historical data is stale.",
            code="stale_data",
            data_quality={**data_quality, "status": "insufficient"},
        )

    x = np.array([
        (timestamp - latest).total_seconds() / 60
        for timestamp, _ in ordered
    ]).reshape(-1, 1)

    y = np.array([value for _, value in ordered])

    if float(x[-1, 0] - x[0, 0]) < 29:
        raise InsufficientDataError(
            "At least 29 minutes of history are required.",
            code="insufficient_history",
            data_quality={**data_quality, "status": "insufficient"},
        )

    if np.max(np.diff(x[:, 0])) > 3:
        raise InsufficientDataError(
            "Historical data contains excessive gaps.",
            code="excessive_gaps",
            data_quality={**data_quality, "status": "insufficient"},
        )

    # Chronological holdout evaluation.
    split = int(len(y) * 0.8)

    validation_model = LinearRegression()
    validation_model.fit(x[:split], y[:split])

    estimated = np.clip(
        validation_model.predict(x[split:]), 0, 100
    )

    errors = y[split:] - estimated

    mae = float(np.mean(np.abs(errors)))
    rmse = float(np.sqrt(np.mean(errors ** 2)))

    # Compare against a persistence baseline.
    baseline_estimated = np.full(len(y) - split, y[split - 1])
    baseline_errors = y[split:] - baseline_estimated

    baseline_mae = float(np.mean(np.abs(baseline_errors)))
    baseline_rmse = float(np.sqrt(np.mean(baseline_errors ** 2)))

    use_regression = mae < baseline_mae

    selected_model = (
        "Linear Regression" if use_regression
        else "Persistence Baseline"
    )

    selected_mae = mae if use_regression else baseline_mae
    selected_rmse = rmse if use_regression else baseline_rmse

    warnings = []

    if selected_mae > 10:
        warnings.append("High historical forecast error.")
    elif selected_mae > 5:
        warnings.append("Moderate historical forecast error.")

    if not use_regression:
        warnings.append(
            "Persistence baseline selected using historical validation."
        )

    # Train final model using all valid observations.
    model = LinearRegression()
    model.fit(x, y)

    slope = float(model.coef_[0])

    if slope > 0.1:
        trend = "increasing"
    elif slope < -0.1:
        trend = "decreasing"
    else:
        trend = "stable"

    predictions = []

    for minutes in HORIZONS:
        target = now + timedelta(minutes=minutes)
        offset = (target - latest).total_seconds() / 60

        raw = float(model.predict([[offset]])[0]) if use_regression else float(y[-1])
        predicted = round(float(np.clip(raw, 0, 100)), 2)

        predictions.append({
            "minutes": minutes,
            "timestamp": target.isoformat(),
            "predicted_value": predicted,
            "risk": classify_risk(predicted),
            "clipped": raw < 0 or raw > 100,
        })

    return {
        "data_quality": {
            **data_quality,
            "status": "valid",
        },
        "algorithm": selected_model,
        "warnings": warnings + (
            ["One or more forecasts reached utilization boundaries."]
            if any(p["clipped"] for p in predictions) else []
        ),
        "model_comparison": {
            "linear_regression": {
                "mae": round(mae, 4),
                "rmse": round(rmse, 4),
            },
            "persistence_baseline": {
                "mae": round(baseline_mae, 4),
                "rmse": round(baseline_rmse, 4),
            },
        },
        "sample_count": len(ordered),
        "latest_sample_at": latest.isoformat(),
        "current_value": round(float(y[-1]), 2),
        "trend": trend,
        "slope_per_minute": round(slope, 4),
        "validation": {
            "mae": round(selected_mae, 4),
            "rmse": round(selected_rmse, 4),
            "test_samples": len(y) - split,
        },
        "predictions": predictions,
    }



def assess_data_quality(
    ordered: list[tuple[datetime, float]],
    *,
    now: datetime,
) -> dict:
    """Measure the quality of validated historical observations."""

    count = len(ordered)
    expected_samples = 60

    occupied_minutes = {
        int((now - timestamp).total_seconds() // 60)
        for timestamp, _ in ordered
        if 0 <= (now - timestamp).total_seconds() < 3600
    }

    completeness = len(occupied_minutes) / expected_samples * 100

    history_minutes = (
        (ordered[-1][0] - ordered[0][0]).total_seconds() / 60
        if count >= 2 else 0.0
    )

    latest_age = (
        (now - ordered[-1][0]).total_seconds()
        if count else None
    )

    max_gap = (
        max(
            (ordered[i][0] - ordered[i - 1][0]).total_seconds()
            for i in range(1, count)
        )
        if count >= 2 else None
    )

    return {
        "valid_samples": count,
        "expected_samples": expected_samples,
        "completeness_percent": round(completeness, 2),
        "history_minutes": round(history_minutes, 2),
        "latest_sample_age_seconds": (
            round(latest_age, 2)
            if latest_age is not None else None
        ),
        "max_gap_seconds": (
            round(max_gap, 2)
            if max_gap is not None else None
        ),
    }



