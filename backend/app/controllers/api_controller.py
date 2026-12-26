from __future__ import annotations

import base64
import binascii
import json
import logging
from typing import Any

from fastapi import BackgroundTasks, HTTPException, Request
from pydantic import ValidationError
from starlette.datastructures import UploadFile

from backend.app.models.schemas import DetectionCreate
from backend.app.services.file_storage import InvalidUpload
from backend.app.services.supabase_service import merge_detections

logger = logging.getLogger(__name__)


def _services(request: Request) -> Any:
    return request.app.state.services


async def _read_limited(file: UploadFile, maximum: int) -> bytes:
    content = await file.read(maximum + 1)
    if len(content) > maximum:
        raise HTTPException(status_code=413, detail=f"Uploaded files must be at most {maximum} bytes.")
    return content


def _detection_event(values: dict[str, Any]) -> DetectionCreate:
    raw_metadata = values.get("metadata", {})
    if isinstance(raw_metadata, str):
        try:
            raw_metadata = json.loads(raw_metadata) if raw_metadata else {}
        except json.JSONDecodeError as error:
            raise HTTPException(status_code=422, detail="Detection metadata must be valid JSON.") from error
    values["metadata"] = raw_metadata
    try:
        return DetectionCreate.model_validate(values)
    except ValidationError as error:
        raise HTTPException(status_code=422, detail=error.errors(include_url=False)) from error


async def ingest_detection(request: Request, background_tasks: BackgroundTasks) -> dict[str, Any]:
    services = _services(request)
    content_type = request.headers.get("content-type", "").lower()
    image_filename: str
    image_content_type: str
    image_content: bytes
    if content_type.startswith("multipart/form-data"):
        form = await request.form()
        event_json = form.get("event")
        if event_json is not None:
            if not isinstance(event_json, str):
                raise HTTPException(status_code=422, detail="The event form field must contain JSON text.")
            try:
                event_data = json.loads(event_json)
            except json.JSONDecodeError as error:
                raise HTTPException(status_code=422, detail="Detection event must be valid JSON.") from error
            if not isinstance(event_data, dict):
                raise HTTPException(status_code=422, detail="Detection event must be a JSON object.")
        else:
            event_data = dict(form)
        image_file = form.get("image", form.get("file"))
        if not isinstance(image_file, UploadFile):
            raise HTTPException(status_code=422, detail="A detection image file is required.")
        image_filename = image_file.filename or "detection.jpg"
        image_content_type = image_file.content_type or ""
        image_content = await _read_limited(image_file, services.settings.max_upload_bytes)
    else:
        try:
            payload = await request.json()
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise HTTPException(status_code=422, detail="Request body must be JSON or multipart form data.") from error
        if not isinstance(payload, dict):
            raise HTTPException(status_code=422, detail="Detection event must be a JSON object.")
        image_encoded = payload.pop("image_base64", None)
        image_filename = str(payload.pop("image_filename", "detection.jpg"))
        image_content_type = str(payload.pop("image_content_type", "image/jpeg"))
        if not isinstance(image_encoded, str):
            raise HTTPException(status_code=422, detail="A base64 detection image is required.")
        try:
            image_content = base64.b64decode(image_encoded, validate=True)
        except (binascii.Error, ValueError) as error:
            raise HTTPException(status_code=422, detail="Detection image must be valid base64.") from error
        if len(image_content) > services.settings.max_upload_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"Uploaded images must be at most {services.settings.max_upload_bytes} bytes.",
            )
        event_data = payload

    if not isinstance(event_data, dict):
        raise HTTPException(status_code=422, detail="Detection event must be a JSON object.")
    event = _detection_event(dict(event_data))

    try:
        services.storage.validate_detection_image(image_filename, image_content_type, image_content)
    except InvalidUpload as error:
        raise HTTPException(status_code=415, detail=str(error)) from error

    record = services.database.save_detection(event)
    try:
        relative_image_path = services.storage.save_detection_image(
            record["id"],
            image_filename,
            image_content_type,
            image_content,
        )
        services.database.set_detection_image(record["id"], relative_image_path)
        record["image_path"] = relative_image_path
    except InvalidUpload as error:
        logger.error("Detection %s was stored but its image was rejected: %s", record["id"], error)
        raise HTTPException(status_code=415, detail=str(error)) from error
    except OSError as error:
        logger.exception("Detection %s was stored but its image could not be saved.", record["id"])
        raise HTTPException(status_code=500, detail="Detection was stored, but its image could not be saved.") from error

    background_tasks.add_task(services.supabase.copy_detection, record)
    return record


def list_detections(request: Request, limit: int) -> list[dict[str, Any]]:
    services = _services(request)
    local = services.database.list_detections(limit)
    remote = services.supabase.list_detections(limit)
    return merge_detections(local, remote, limit)


def detection_image(request: Request, detection_id: str):
    services = _services(request)
    record = services.database.get_detection(detection_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Detection was not found.")
    image_path = record.get("image_path")
    if not image_path:
        raise HTTPException(status_code=404, detail="Detection image is not available.")
    try:
        path = services.storage.resolve_detection_image(image_path)
    except ValueError as error:
        logger.error("Stored image path for detection %s is invalid.", detection_id)
        raise HTTPException(status_code=500, detail="Stored detection image path is invalid.") from error
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Detection image is not available.")
    return path
