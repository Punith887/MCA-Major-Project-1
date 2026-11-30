from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class HostMetricSample(BaseModel):
    timestamp: datetime
    cpu_percent: float = Field(ge=0, le=100)
    memory_percent: float = Field(ge=0, le=100)


class HostMetricsResponse(BaseModel):
    job: Literal["windows-exporter", "node-exporter"]
    lookback_minutes: int
    step_seconds: int
    queried_at: datetime
    samples: list[HostMetricSample]


class ContainerMetricSample(BaseModel):
    service: str
    container_id: str
    sampled_at: datetime
    cpu_percent: float | None = Field(default=None, ge=0)
    memory_usage_bytes: float = Field(ge=0)
    memory_working_set_bytes: float = Field(ge=0)
    memory_limit_bytes: float = Field(ge=0)


class ContainerMetricsResponse(BaseModel):
    project: str = "mca-major-project-1"
    job: str = "docker-containers"
    queried_at: datetime
    samples: list[ContainerMetricSample]
