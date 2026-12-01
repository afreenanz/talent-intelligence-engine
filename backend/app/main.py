"""Application factory: wires middleware, error handlers and routers. No business logic here."""

import re
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import structlog
from fastapi import APIRouter, Depends, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api import health, ops, stats
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.metrics import UNMATCHED, metrics
from app.domains.agent.router import router as agent_router
from app.domains.auth.router import router as auth_router
from app.domains.candidates.router import router as candidates_router
from app.domains.evaluation.router import router as evaluations_router
from app.domains.interactions.router import router as interactions_router
from app.domains.jobs.router import router as jobs_router
from app.domains.preferences.router import router as preferences_router
from app.domains.resumes.router import router as resumes_router
from app.domains.search.router import router as search_router

_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9-]{1,64}$")


def _ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 1)


def _remember_route(request: Request) -> None:
    """App-wide dependency: note the matched route's template for the metrics middleware.

    The middleware can't read scope["route"] itself: included routers run on a copy of the
    scope (FastAPI 0.162). `request.state` is shared between the copies, so it carries it."""
    template = getattr(request.scope.get("route"), "path", None)
    if not template:
        return
    # Inside an included router the template is relative ("/jobs/{job_id}"). No route here uses a
    # path parameter that can contain "/", so the prefix is the leading segments of the real path.
    path = request.scope["path"].rstrip("/").split("/")
    parts = template.rstrip("/").split("/")
    prefix = "/".join(path[: len(path) - (len(parts) - 1)])  # both lists start with ""
    request.state.route_template = prefix + template


def _route_of(request: Request) -> str:
    """The matched route's template, so ids in paths don't become separate metrics."""
    return getattr(request.state, "route_template", None) or UNMATCHED


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    log = structlog.get_logger("http")

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        from app.domains.agent.checkpointer import close_checkpointer

        close_checkpointer()  # release the agent's checkpoint connection pool on shutdown

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
        dependencies=[Depends(_remember_route)],
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        # Reuse a caller-supplied request ID only if it is well-formed (avoids log injection).
        incoming = request.headers.get("x-request-id", "")
        request_id = incoming if _REQUEST_ID_RE.match(incoming) else uuid.uuid4().hex
        request.state.request_id = request_id
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            # Unhandled: the outer error middleware turns it into a 500; count it as one.
            metrics.record(request.method, _route_of(request), 500, _ms(start))
            raise
        response.headers["X-Request-ID"] = request_id
        duration = _ms(start)
        metrics.record(request.method, _route_of(request), response.status_code, duration)
        log.info(
            "request",
            method=request.method,
            path=request.url.path,
            status=response.status_code,
            duration_ms=duration,
        )
        return response

    register_exception_handlers(app)

    v1 = APIRouter(prefix="/api/v1")
    v1.include_router(auth_router)
    v1.include_router(stats.router)
    v1.include_router(candidates_router)
    v1.include_router(search_router)
    v1.include_router(jobs_router)
    v1.include_router(resumes_router)
    v1.include_router(interactions_router)
    v1.include_router(preferences_router)
    v1.include_router(agent_router)
    v1.include_router(evaluations_router)
    v1.include_router(ops.router)
    app.include_router(health.router)
    app.include_router(v1)
    return app


app = create_app()
