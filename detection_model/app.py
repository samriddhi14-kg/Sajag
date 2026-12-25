from __future__ import annotations

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse

from .cameras import CameraManager
from .config import camera_configs
from .detection import DetectionService

logger = logging.getLogger(__name__)


def create_app(
    camera_manager: CameraManager | None = None,
    detector: DetectionService | None = None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncGenerator[None, None]:
        manager = camera_manager
        if manager is None:
            active_detector = detector or DetectionService()
            manager = CameraManager(active_detector, camera_configs())
        application.state.camera_manager = manager
        manager.start()
        try:
            yield
        finally:
            manager.stop()

    application = FastAPI(
        title="Sajag Highway Camera Detection",
        description="Live highway camera streams and confirmed computer-vision events.",
        version="1.0.0",
        lifespan=lifespan,
    )

    def manager_for(request: Request) -> CameraManager:
        manager = getattr(request.app.state, "camera_manager", None)
        if manager is None:
            raise HTTPException(status_code=503, detail="Camera service is not ready.")
        return manager

    @application.get("/video_feed/{camera_id}")
    def video_feed(camera_id: str, request: Request) -> StreamingResponse:
        try:
            camera = manager_for(request).camera(camera_id)
        except KeyError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        return StreamingResponse(
            camera.frames(),
            media_type="multipart/x-mixed-replace; boundary=frame",
            headers={"Cache-Control": "no-cache", "Pragma": "no-cache"},
        )

    @application.get("/cameras/status")
    def camera_status(request: Request) -> list[dict]:
        return manager_for(request).statuses()

    @application.get("/live-alerts")
    def live_alerts(request: Request) -> list[dict]:
        return manager_for(request).latest_events()

    @application.post("/cameras/{camera_id}/enable")
    def enable_camera(camera_id: str, request: Request) -> dict:
        try:
            camera = manager_for(request).camera(camera_id)
        except KeyError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        camera.enable()
        return camera.status()

    @application.post("/cameras/{camera_id}/disable")
    def disable_camera(camera_id: str, request: Request) -> dict:
        try:
            camera = manager_for(request).camera(camera_id)
        except KeyError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        camera.disable()
        return camera.status()

    return application


app = create_app()
