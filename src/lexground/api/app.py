"""FastAPI application factory for the local LexGround service boundary."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.middleware import Middleware

from lexground import __version__
from lexground.api.errors import install_exception_handlers
from lexground.api.routes import API_PREFIX, router
from lexground.api.security import (
    BodyLimitMiddleware,
    CorsMiddleware,
    HostAllowlistMiddleware,
    OriginCsrfMiddleware,
)
from lexground.api.tasks import WorkflowTaskManager
from lexground.config import Settings
from lexground.service import LexGroundService
from lexground.workflow import WorkflowService

OPENAPI_URL = f"{API_PREFIX}/openapi.json"


def create_app(
    settings: Settings | None = None,
    *,
    service: LexGroundService | None = None,
    workflow_service: WorkflowService | None = None,
) -> FastAPI:
    """Build the local-only API app with lifespan-managed shared services."""
    if settings is not None:
        resolved_settings = settings
    elif service is not None:
        resolved_settings = service.settings
    elif workflow_service is not None:
        resolved_settings = workflow_service.settings
    else:
        resolved_settings = Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if service is not None:
            resolved_service = service
        elif workflow_service is not None:
            resolved_service = workflow_service.analysis_service
        else:
            resolved_service = LexGroundService(resolved_settings)
        resolved_workflow = workflow_service or WorkflowService(
            resolved_settings,
            analysis_service=resolved_service,
        )
        task_manager = WorkflowTaskManager()
        app.state.service = resolved_service
        app.state.workflow = resolved_workflow
        app.state.tasks = task_manager
        try:
            yield
        finally:
            await task_manager.shutdown()

    allowed_origins = resolved_settings.allowed_origins
    middleware = [
        Middleware(HostAllowlistMiddleware),
        Middleware(CorsMiddleware, allowed_origins=allowed_origins),
        Middleware(OriginCsrfMiddleware, allowed_origins=allowed_origins),
        Middleware(BodyLimitMiddleware, max_pdf_bytes=resolved_settings.max_pdf_bytes),
    ]
    app = FastAPI(
        title="LexGround API",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=OPENAPI_URL,
        debug=False,
        telemetry={
            "tracing": False,
            "metrics": False,
            "logs": False,
            "operation_spans": False,
            "auto_configure": False,
        },
        middleware=middleware,
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    install_exception_handlers(app)
    app.include_router(router)
    return app


__all__ = ["OPENAPI_URL", "create_app"]
