from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.app.config.settings import Settings
from backend.app.routes.api import router
from backend.app.routes.detections import router as detections_router
from backend.app.services.database import Database
from backend.app.services.file_storage import FileStorage
from backend.app.services.supabase_service import SupabaseService
from backend.app.utils.logger import configure_logging

logger = logging.getLogger(__name__)


@dataclass
class AppServices:
    settings: Settings
    database: Database
    storage: FileStorage
    supabase: SupabaseService


def create_app(settings: Settings | None = None, supabase_client: Any | None = None) -> FastAPI:
    active_settings = settings or Settings()
    configure_logging(active_settings.log_level, active_settings.project_root)
    active_settings.resolved_static_dir.mkdir(parents=True, exist_ok=True)
    database = Database(active_settings.resolved_database_path)
    storage = FileStorage(
        static_dir=active_settings.resolved_static_dir,
        report_upload_dir=active_settings.resolved_report_upload_dir,
        max_upload_bytes=active_settings.max_upload_bytes,
    )
    supabase = SupabaseService(active_settings, client=supabase_client)
    services = AppServices(active_settings, database, storage, supabase)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        database.initialize()
        logger.info("Sajag backend is ready; SQLite database: %s", database.path)
        yield
        logger.info("Sajag backend shutting down.")

    application = FastAPI(
        title="Sajag Backend API",
        description="Offline-first incident data and authority operations.",
        version="1.0.0",
        lifespan=lifespan,
    )
    application.state.services = services
    application.add_middleware(
        CORSMiddleware,
        allow_origins=sorted({active_settings.frontend_origin, "http://localhost:3000"}),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.mount(
        "/static",
        StaticFiles(directory=str(active_settings.resolved_static_dir)),
        name="static",
    )
    application.include_router(router)
    application.include_router(detections_router)

    @application.exception_handler(HTTPException)
    async def http_error_handler(request: Request, error: HTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=error.status_code,
            content={"error": "request_error", "detail": error.detail},
            headers=error.headers,
        )

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, error: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"error": "validation_error", "detail": jsonable_encoder(error.errors())},
        )

    @application.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, error: Exception) -> JSONResponse:
        logger.exception("Unhandled request failure on %s %s.", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"error": "internal_server_error", "detail": "The request could not be completed."},
        )

    return application


app = create_app()
