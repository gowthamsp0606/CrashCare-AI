"""FastAPI application entry point for CrashCare AI."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from backend.app.config import Settings, get_settings
from backend.app.database import SessionLocal, check_database_connection, init_db
from backend.app.routes import api_router
from backend.app.routes.data_sources import root_router as data_sources_root_router
from backend.app.schemas.common import ErrorResponse, HealthResponse, RootResponse

logger = logging.getLogger(__name__)


def _seed_demo_if_empty() -> None:
    """Populate initial demo records in an empty container when AUTO_SEED_DEMO is enabled."""
    try:
        from backend.app.models.incident import Incident
        from backend.app.services.demo_service import reset_and_run_hero_scenario

        with SessionLocal() as db:
            if db.query(Incident).count() == 0:
                reset_and_run_hero_scenario(db)
    except Exception as exc:  # pragma: no cover - defensive startup guard
        logger.warning("Optional AUTO_SEED_DEMO skipped: %s", exc)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Initialize required directories and database schema on startup."""
    settings = get_settings()
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    if settings.auto_seed_demo:
        _seed_demo_if_empty()
    yield


def _register_exception_handlers(app: FastAPI, settings: Settings) -> None:
    """Attach centralized JSON exception handlers to the FastAPI app."""

    @app.exception_handler(HTTPException)
    async def http_exception_handler(
        request: Request,
        exc: HTTPException,
    ) -> JSONResponse:
        payload = ErrorResponse(
            error="HTTPException",
            detail=exc.detail,
            status_code=exc.status_code,
            path=request.url.path,
        )
        return JSONResponse(status_code=exc.status_code, content=payload.model_dump())

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        payload = ErrorResponse(
            error="ValidationError",
            detail=jsonable_encoder(exc.errors()),
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            path=request.url.path,
        )
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=payload.model_dump(),
        )

    @app.exception_handler(SQLAlchemyError)
    async def sqlalchemy_exception_handler(
        request: Request,
        exc: SQLAlchemyError,
    ) -> JSONResponse:
        logger.exception("Database error on %s", request.url.path, exc_info=exc)
        detail = str(exc) if settings.debug else "A database error occurred."
        payload = ErrorResponse(
            error="DatabaseError",
            detail=detail,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            path=request.url.path,
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=payload.model_dump(),
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(
        request: Request,
        exc: Exception,
    ) -> JSONResponse:
        logger.exception("Unhandled server error on %s", request.url.path, exc_info=exc)
        detail = str(exc) if settings.debug else "An internal server error occurred."
        payload = ErrorResponse(
            error="InternalServerError",
            detail=detail,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            path=request.url.path,
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=payload.model_dump(),
        )


def create_app() -> FastAPI:
    """Create and configure the CrashCare AI FastAPI application."""
    settings = get_settings()

    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "CrashCare AI backend API for multi-source accident intelligence "
            "and emergency response coordination."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_origin_regex=settings.cors_allow_origin_regex,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    _register_exception_handlers(application, settings)

    @application.get(
        "/",
        response_model=RootResponse,
        tags=["System"],
        summary="Service root status",
    )
    def read_root() -> RootResponse:
        """Return project metadata and running status."""
        return RootResponse(
            project=settings.project_name,
            status="running",
        )

    @application.get(
        "/health",
        response_model=HealthResponse,
        tags=["System"],
        summary="Service and database health check",
    )
    def health_check() -> JSONResponse:
        """Execute a live database probe and return real health status."""
        is_connected, error_message = check_database_connection()
        if is_connected:
            payload = HealthResponse(status="healthy", database="connected")
            return JSONResponse(
                status_code=status.HTTP_200_OK,
                content=payload.model_dump(),
            )

        logger.error("Health check database probe failed: %s", error_message)
        payload = HealthResponse(status="unhealthy", database="disconnected")
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload.model_dump(),
        )

    @application.get(
        "/health/details",
        tags=["System"],
        summary="Detailed backend and external dependency health status",
    )
    def health_details() -> JSONResponse:
        """Report database probe plus cached status for OSRM, Overpass, Nominatim, and MoRTH."""
        is_connected, error_message = check_database_connection()
        ext_summary: dict = {}
        try:
            from backend.app.services.external_data_manager import get_external_data_status

            with SessionLocal() as db:
                ext_summary = get_external_data_status(db, settings=settings)
        except Exception as exc:  # pragma: no cover - defensive health guard
            ext_summary = {"error": str(exc)}

        return JSONResponse(
            status_code=status.HTTP_200_OK if is_connected else status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "healthy" if is_connected else "unhealthy",
                "database": "connected" if is_connected else "disconnected",
                "database_error": error_message,
                "dependencies": ext_summary,
            },
        )

    application.include_router(api_router, prefix=settings.api_v1_prefix)
    application.include_router(data_sources_root_router)
    return application


app = create_app()
