"""Admin-only live service numbers (app/core/metrics.py)."""

from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.api.deps import CurrentAdmin
from app.core.metrics import metrics

router = APIRouter(prefix="/ops", tags=["ops"])


class RouteMetrics(BaseModel):
    method: str
    route: str
    requests: int
    status_2xx: int
    status_3xx: int
    status_4xx: int
    status_5xx: int
    p50_ms: float | None
    p95_ms: float | None


class ServiceMetrics(BaseModel):
    since: datetime = Field(description="When this API process started counting")
    uptime_seconds: int
    requests: int
    client_errors: int = Field(description="4xx: mostly expected (validation, auth, not found)")
    server_errors: int = Field(description="5xx: failures to look at")
    server_error_rate: float
    routes: list[RouteMetrics]


@router.get("/metrics", response_model=ServiceMetrics)
def service_metrics(_: CurrentAdmin) -> ServiceMetrics:
    """Request counts, error counts and latency per route since this API process started
    (admin only). Per process, reset on restart; latency percentiles cover recent requests."""
    return ServiceMetrics.model_validate(metrics.snapshot())
