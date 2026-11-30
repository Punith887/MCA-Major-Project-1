"""Authenticated infrastructure forecasting endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import JSONResponse

from ai_engine.predictive_engine import InsufficientDataError
from app.api.dependencies import (
    get_current_user,
    get_prometheus_client,
)
from app.models.user import User
from app.core.config import Settings, get_settings
from app.schemas.predictions import HostPredictionResponse
from app.services.prediction_service import predict_host_metrics
from app.services.prometheus_service import (
    PrometheusClient,
    PrometheusError,
)

router = APIRouter(
    prefix="/predictions",
    tags=["predictions"],
)


@router.get("/host", response_model=HostPredictionResponse)
def get_host_predictions(
    _user: User = Depends(get_current_user),
    prometheus: PrometheusClient = Depends(get_prometheus_client),
    settings: Settings = Depends(get_settings),
) -> HostPredictionResponse:
    try:
        result = predict_host_metrics(prometheus, provider=settings.host_metrics_provider)

    except InsufficientDataError as exc:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "detail": str(exc),
                "code": exc.code,
                "metric": getattr(exc, "metric", None),
                "data_quality": exc.data_quality,
            },
        )

    except PrometheusError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Historical infrastructure metrics are unavailable.",
        ) from exc

    return HostPredictionResponse.model_validate(result)


from app.schemas.predictions import MiniShopPredictionResponse
from app.services.prediction_service import predict_minishop_metrics


@router.get("/minishop", response_model=MiniShopPredictionResponse)
def get_minishop_predictions(
    _user: User = Depends(get_current_user),
    prometheus: PrometheusClient = Depends(get_prometheus_client),
) -> MiniShopPredictionResponse:
    try:
        result = predict_minishop_metrics(prometheus)

    except InsufficientDataError as exc:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "detail": str(exc),
                "code": exc.code,
                "metric": getattr(exc, "metric", None),
                "data_quality": exc.data_quality,
            },
        )

    except PrometheusError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Historical MiniShop metrics are unavailable.",
        ) from exc

    return MiniShopPredictionResponse.model_validate(result)


