from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_prometheus_client
from app.database.connection import get_db
from app.core.config import Settings, get_settings
from app.models.infrastructure_resource import InfrastructureResource
from app.models.project import Project
from app.models.user import User
from app.schemas.infrastructure import ContainerResourceCreate, ResourceCreate, ResourceRead
from app.schemas.monitoring import ContainerMetricsResponse, HostMetricsResponse, HostMetricSample
from app.services.prometheus_service import (
    PrometheusClient,
    PrometheusError,
    PrometheusMetricsMissingError,
    PrometheusTargetUnavailableError,
)

router = APIRouter(prefix="/monitoring", tags=["monitoring"])


@router.post("/resources/{resource_id}/http-detect")
def detect_minishop_http(
    resource_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    prometheus: PrometheusClient = Depends(get_prometheus_client),
):
    from sqlalchemy.exc import SQLAlchemyError
    from app.services.http_detection_service import (
        detect_http_failure, HttpResourceNotFound, HttpRuntimeMismatch,
    )
    try:
        return detect_http_failure(db, user, resource_id, prometheus)
    except HttpResourceNotFound:
        raise HTTPException(status_code=404, detail="MiniShop resource not found.") from None
    except HttpRuntimeMismatch:
        raise HTTPException(status_code=409, detail="Register the current MiniShop runtime first.") from None
    except (PrometheusError, SQLAlchemyError):
        raise HTTPException(status_code=503, detail="HTTP detection unavailable; no checkpoint advanced.") from None


@router.get("/container-metrics", response_model=ContainerMetricsResponse)
def get_container_metrics(
    _user: User = Depends(get_current_user),
    prometheus: PrometheusClient = Depends(get_prometheus_client),
) -> ContainerMetricsResponse:
    try:
        samples = prometheus.query_container_metrics()
    except PrometheusError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Fresh container metrics are unavailable.",
        ) from exc
    return ContainerMetricsResponse(queried_at=datetime.now(timezone.utc), samples=samples)


@router.get("/host-metrics", response_model=HostMetricsResponse)
def get_host_metrics(
    lookback_minutes: int = Query(default=60, ge=5, le=1440),
    step_seconds: int = Query(default=15, ge=15, le=300),
    _user: User = Depends(get_current_user),
    prometheus: PrometheusClient = Depends(get_prometheus_client),
    settings: Settings = Depends(get_settings),
) -> HostMetricsResponse:
    if lookback_minutes * 60 > step_seconds * 2999:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The requested lookback and sampling interval exceed 3000 samples.",
        )

    try:
        samples = prometheus.query_host_metrics(
            settings.host_metrics_provider,
            lookback_minutes=lookback_minutes,
            step_seconds=step_seconds,
        )
    except PrometheusTargetUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except PrometheusMetricsMissingError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except PrometheusError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Prometheus is unavailable.",
        ) from exc

    return HostMetricsResponse(
        job=settings.host_metrics_provider,
        lookback_minutes=lookback_minutes,
        step_seconds=step_seconds,
        queried_at=datetime.now(timezone.utc),
        samples=[
            HostMetricSample(
                timestamp=sample.timestamp,
                cpu_percent=sample.cpu_percent,
                memory_percent=sample.memory_percent,
            )
            for sample in samples
        ],
    )


@router.get("/resources", response_model=list[ResourceRead])
def list_resources(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[InfrastructureResource]:
    return list(
        db.scalars(
            select(InfrastructureResource)
            .join(Project, Project.id == InfrastructureResource.project_id)
            .where(Project.owner_id == user.id)
            .order_by(InfrastructureResource.created_at.desc())
        ).all()
    )


@router.post("/container-resources", response_model=ResourceRead, status_code=201)
def register_container_resource(
    payload: ContainerResourceCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    prometheus: PrometheusClient = Depends(get_prometheus_client),
) -> InfrastructureResource:
    # Lock the project to serialize concurrent registrations on PostgreSQL.
    project = db.scalar(select(Project).where(
        Project.id == payload.project_id, Project.owner_id == user.id,
    ).with_for_update())
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    try:
        samples = prometheus.query_container_metrics()
    except PrometheusError as exc:
        raise HTTPException(status_code=503, detail="Fresh container metrics are unavailable.") from exc
    sample = next((item for item in samples if item["service"] == payload.service), None)
    if sample is None:
        raise HTTPException(status_code=503, detail="Fresh metrics for this container are unavailable.")
    if payload.expected_container_id and payload.expected_container_id != sample["container_id"]:
        raise HTTPException(409, "Container changed since selection; refresh before registering.")
    name = f'{payload.service}:{sample["container_id"]}'
    existing = db.scalar(select(InfrastructureResource).where(
        InfrastructureResource.project_id == project.id,
        InfrastructureResource.resource_type == "docker_container",
        InfrastructureResource.resource_name == name,
    ))
    if existing is not None:
        raise HTTPException(status_code=409, detail="This container runtime is already registered.")
    resource = InfrastructureResource(
        project_id=project.id, resource_name=name, resource_type="docker_container",
        prometheus_job="docker-containers", environment=project.environment,
    )
    db.add(resource)
    db.commit()
    db.refresh(resource)
    return resource


@router.post(
    "/resources",
    response_model=ResourceRead,
    status_code=status.HTTP_201_CREATED,
)
def register_prometheus_resource(
    payload: ResourceCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    prometheus: PrometheusClient = Depends(get_prometheus_client),
) -> InfrastructureResource:
    project = db.scalar(
        select(Project).where(
            Project.id == payload.project_id,
            Project.owner_id == user.id,
        )
    )
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found.",
        )

    try:
        if payload.prometheus_job not in prometheus.active_jobs():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The Prometheus job has no active, healthy target.",
            )
    except PrometheusError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Prometheus is unavailable.",
        ) from exc

    existing = db.scalar(
        select(InfrastructureResource).where(
            InfrastructureResource.project_id == project.id,
            InfrastructureResource.prometheus_job == payload.prometheus_job,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This Prometheus job is already registered for the project.",
        )

    resource = InfrastructureResource(
        project_id=project.id,
        resource_name=payload.prometheus_job,
        resource_type="prometheus_job",
        prometheus_job=payload.prometheus_job,
        environment=project.environment,
    )
    db.add(resource)
    db.commit()
    db.refresh(resource)
    return resource
