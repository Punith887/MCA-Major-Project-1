"""Response schemas for infrastructure forecasts."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ModelErrors(BaseModel):
    mae: float = Field(ge=0)
    rmse: float = Field(ge=0)


class ForecastValidation(ModelErrors):
    test_samples: int = Field(gt=0)


class ModelComparison(BaseModel):
    linear_regression: ModelErrors
    persistence_baseline: ModelErrors


class ForecastPoint(BaseModel):
    minutes: Literal[5, 15, 30]
    timestamp: datetime
    predicted_value: float = Field(ge=0, le=100)
    risk: Literal["normal", "moderate", "high", "critical"]
    clipped: bool


class DataQuality(BaseModel):
    valid_samples: int = Field(ge=0)
    expected_samples: Literal[60]
    completeness_percent: float = Field(ge=0, le=100)
    history_minutes: float = Field(ge=0)
    latest_sample_age_seconds: float | None = Field(ge=0)
    max_gap_seconds: float | None = Field(ge=0)
    status: Literal["valid", "insufficient"]


class MetricForecast(BaseModel):
    data_quality: DataQuality
    algorithm: Literal[
        "Linear Regression",
        "Persistence Baseline",
    ]
    warnings: list[str]
    model_comparison: ModelComparison
    sample_count: int = Field(ge=30)
    latest_sample_at: datetime
    current_value: float = Field(ge=0, le=100)
    trend: Literal["increasing", "decreasing", "stable"]
    slope_per_minute: float
    validation: ForecastValidation
    predictions: list[ForecastPoint] = Field(
        min_length=3,
        max_length=3,
    )


class PredictiveAlert(BaseModel):
    alert_type: Literal["predictive_utilization"]
    resource: Literal["host", "minishop"]
    metric: Literal["cpu", "memory"]
    severity: Literal["high", "critical"]
    current_value: float = Field(ge=0, le=100)
    threshold: Literal[80, 90]
    predicted_value: float = Field(ge=80, le=100)
    minutes_until_threshold: Literal[5, 15, 30]
    predicted_at: datetime
    peak_predicted_value: float = Field(ge=80, le=100)
    peak_horizon_minutes: Literal[5, 15, 30]
    algorithm: Literal[
        "Linear Regression",
        "Persistence Baseline",
    ]
    forecast_mae: float = Field(ge=0)
    forecast_warnings: list[str]
    message: str


class IntelligentRecommendation(BaseModel):
    resource: Literal["host", "minishop"]
    metric: Literal["cpu", "memory"]
    priority: Literal["high", "urgent"]
    title: str
    reason: str
    actions: list[str] = Field(min_length=1, max_length=5)
    requires_approval: Literal[True]
    execution_mode: Literal["advisory"]


class HostPredictionResponse(BaseModel):
    source: Literal["windows-exporter", "node-exporter"]
    generated_at: datetime
    lookback_minutes: Literal[60]
    step_seconds: Literal[60]
    cpu: MetricForecast
    memory: MetricForecast
    alerts: list[PredictiveAlert] = Field(max_length=2)
    recommendations: list[IntelligentRecommendation] = Field(max_length=2)
    limitations: list[str]


class MiniShopPredictionResponse(BaseModel):
    source: Literal["minishop"]
    container_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    generated_at: datetime
    lookback_minutes: Literal[60]
    step_seconds: Literal[60]
    cpu_capacity_cores: Literal[0.5]
    memory_limit_bytes: Literal[268435456]
    cpu: MetricForecast
    memory: MetricForecast
    alerts: list[PredictiveAlert] = Field(max_length=2)
    recommendations: list[IntelligentRecommendation] = Field(max_length=2)
    limitations: list[str]



