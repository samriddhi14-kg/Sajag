from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Query, Request
from fastapi.responses import FileResponse

from backend.app.controllers import api_controller

router = APIRouter(prefix="/api")


@router.post("/detect", status_code=201)
async def detect(request: Request, background_tasks: BackgroundTasks):
    return await api_controller.ingest_detection(request, background_tasks)


@router.get("/detections")
def detections(request: Request, limit: int = Query(default=50, ge=1, le=200)):
    return api_controller.list_detections(request, limit)


@router.get("/detections/{detection_id}/image")
def get_detection_image(detection_id: str, request: Request):
    image_path = api_controller.detection_image(request, detection_id)
    return FileResponse(image_path, headers={"Cache-Control": "no-store"})
