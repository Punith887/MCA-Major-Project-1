from fastapi import APIRouter, FastAPI
from contextlib import asynccontextmanager
import asyncio
from fastapi.middleware.cors import CORSMiddleware
from prometheus_fastapi_instrumentator import Instrumentator

from app.api.routes import (
    admin,
    anomalies,
    auth,
    dashboard,
    deployments,
    management,
    health,
    incidents,
    monitoring,
    predictions,
    projects,
    simulations,
)
from app.core.config import get_settings
from minishop.structured_logging import RequestLoggingMiddleware, configure_server_logging

settings = get_settings()


@asynccontextmanager
async def lifespan(app):
    configure_server_logging("backend", settings.environment, settings.log_file)
    worker = None
    predictive_worker = None
    ml_worker = None

    try:
        if settings.auto_detector_enabled:
            from app.database.connection import engine, SessionLocal
            from app.services.automatic_detection import AutomaticDetector
            from app.services.prometheus_service import PrometheusClient

            worker = AutomaticDetector(
                engine, SessionLocal,
                lambda: PrometheusClient(
                    settings.prometheus_url, timeout_seconds=2
                ),
            )
            worker.start()
            # Legacy Gemini deployments can mount a pre-Phase-10 Settings class.
            if getattr(settings, "ml_monitor_enabled", False) and settings.ml_monitor_resource_id:
                from app.services.automatic_ml import AutomaticML

                ml_worker = AutomaticML(
                    SessionLocal, lambda: PrometheusClient(settings.prometheus_url, timeout_seconds=2),
                    settings,
                )
                ml_worker.start()

        if (
            settings.predictive_monitor_enabled
            and settings.predictive_monitor_resource_id is not None
        ):
            from app.database.connection import engine, SessionLocal
            from app.services.automatic_prediction import AutomaticPredictor
            from app.services.prometheus_service import PrometheusClient

            predictive_worker = AutomaticPredictor(
                engine,
                SessionLocal,
                lambda: PrometheusClient(
                    settings.prometheus_url, timeout_seconds=2
                ),
                settings,
            )
            predictive_worker.start()

        yield

    finally:
        if ml_worker is not None:
            await asyncio.to_thread(ml_worker.stop)
        try:
            if predictive_worker is not None:
                await asyncio.to_thread(predictive_worker.stop)
        finally:
            if worker is not None:
                await asyncio.to_thread(worker.stop)


app = FastAPI(
    lifespan=lifespan,
    title=settings.app_name,
    description=(
        "Local AIOps platform. Prometheus application metrics can be analyzed with "
        "Isolation Forest to persist anomalies and linked incidents. "
        "Predictive analytics provides CPU and memory forecasts. RAG, GenAI, and recovery operations are not yet connected."
    ),
    version="0.3.0",
)

app.add_middleware(
    RequestLoggingMiddleware, service="backend", environment=settings.environment,
    filename=settings.log_file,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["X-Request-ID"],
)

api_router = APIRouter(prefix="/api")
from app.api.routes.knowledge import router as knowledge_router
api_router.include_router(knowledge_router)
from app.api.routes.remediation import router as remediation_router
api_router.include_router(remediation_router)
api_router.include_router(health.router)
from app.api.routes.logs import router as logs_router
api_router.include_router(logs_router)
api_router.include_router(auth.router)
api_router.include_router(dashboard.router)
api_router.include_router(monitoring.router)
from app.api.routes import automatic_prediction

api_router.include_router(predictions.router)
api_router.include_router(automatic_prediction.router)
from app.api.routes.automatic_detection import router as automatic_detection_router
api_router.include_router(automatic_detection_router)
from app.api.routes.demonstration_mode import router as demonstration_mode_router
api_router.include_router(demonstration_mode_router)
api_router.include_router(projects.router)
api_router.include_router(anomalies.router)
api_router.include_router(incidents.router)
api_router.include_router(simulations.router)
api_router.include_router(deployments.router)
api_router.include_router(management.router)
api_router.include_router(admin.router)
app.include_router(api_router)

Instrumentator(
    excluded_handlers=["/metrics"],
    should_group_status_codes=False,
).instrument(app).expose(app, endpoint="/metrics", include_in_schema=False)



