from __future__ import annotations

import base64
import binascii
import logging
import re
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request
from pydantic import ValidationError
from starlette.datastructures import UploadFile

from backend.hardware_alerts.schemas import (
    AlertEvent,
    CitizenReportInput,
    DetectionAlertInput,
    HardwareCommand,
    LoraBroadcastInput,
    LoraPortSettingsInput,
    PhotoAttachment,
    RecipientInput,
)
from backend.hardware_alerts.recipients import RecipientStoreError

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")
_PHOTO_TYPES = {
    ".jpg": ("image/jpeg", b"\xff\xd8\xff"),
    ".jpeg": ("image/jpeg", b"\xff\xd8\xff"),
    ".png": ("image/png", b"\x89PNG\r\n\x1a\n"),
    ".webp": ("image/webp", b"RIFF"),
}


def _services(request: Request) -> Any:
    return request.app.state.alert_services


@router.get("/health")
def health(request: Request) -> dict[str, Any]:
    services = _services(request)
    return {
        "status": "ok",
        "email_configured": services.email.configured,
        "telegram_configured": services.telegram.configured,
        "lora": services.lora.status(),
    }


def _safe_filename(filename: str) -> str:
    basename = re.split(r"[/\\]", filename)[-1]
    return re.sub(r"[^A-Za-z0-9._-]", "_", basename)[:120] or "incident.jpg"


def _validate_photo(filename: str, content_type: str, content: bytes) -> PhotoAttachment:
    safe_name = _safe_filename(filename)
    extension = Path(safe_name).suffix.lower()
    expected = _PHOTO_TYPES.get(extension)
    if expected is None or content_type.lower() != expected[0]:
        raise HTTPException(status_code=415, detail="Photos must be JPEG, PNG, or WebP images.")
    if not content.startswith(expected[1]):
        raise HTTPException(status_code=415, detail="Photo content does not match its file type.")
    if extension == ".webp" and content[8:12] != b"WEBP":
        raise HTTPException(status_code=415, detail="The uploaded WebP photo is invalid.")
    return PhotoAttachment(safe_name, expected[0], content)


async def _read_upload(file: UploadFile, services: Any) -> PhotoAttachment:
    content = await file.read(services.settings.max_upload_bytes + 1)
    if len(content) > services.settings.max_upload_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"Each photo must be at most {services.settings.max_upload_bytes} bytes.",
        )
    return _validate_photo(file.filename or "incident.jpg", file.content_type or "", content)


def _validate_payload(model: Any, values: dict[str, Any]):
    try:
        return model.model_validate(values)
    except ValidationError as error:
        raise HTTPException(status_code=422, detail=error.errors(include_url=False)) from error


def _decode_photo(payload: DetectionAlertInput, maximum: int) -> tuple[PhotoAttachment, ...]:
    if not payload.photo_base64:
        return ()
    maximum_encoded = ((maximum + 2) // 3) * 4
    if len(payload.photo_base64) > maximum_encoded:
        raise HTTPException(status_code=413, detail=f"Photo must be at most {maximum} bytes.")
    try:
        content = base64.b64decode(payload.photo_base64, validate=True)
    except (binascii.Error, ValueError) as error:
        raise HTTPException(status_code=422, detail="Photo must be valid base64.") from error
    if len(content) > maximum:
        raise HTTPException(status_code=413, detail=f"Photo must be at most {maximum} bytes.")
    photo = _validate_photo(payload.photo_filename, payload.photo_content_type, content)
    return (photo,)


@router.post("/detect", status_code=202)
def accept_detection(
    payload: DetectionAlertInput,
    request: Request,
    background_tasks: BackgroundTasks,
) -> dict[str, Any]:
    services = _services(request)
    metadata = payload.metadata
    location = payload.location or str(
        metadata.get("location") or metadata.get("road") or "Location unavailable"
    )
    event = AlertEvent(
        source="camera",
        incident_type=payload.object_class,
        location=location,
        occurred_at=payload.created_at,
        confidence=payload.confidence,
        description=payload.description,
        device_id=payload.device_id,
        metadata=metadata,
        photos=_decode_photo(payload, services.settings.max_upload_bytes),
    )
    queued = services.dispatcher.schedule(background_tasks, event)
    return {"incident_id": str(uuid.uuid4()), **queued}


@router.post("/reports/submit", status_code=202)
async def accept_citizen_report(request: Request, background_tasks: BackgroundTasks) -> dict[str, Any]:
    services = _services(request)
    form = await request.form()
    report = _validate_payload(
        CitizenReportInput,
        {
            "report_type": form.get("report_type", form.get("type")),
            "occurred_at": form.get("occurred_at", form.get("time")),
            "location": form.get("location"),
            "description": form.get("description"),
        },
    )
    items = [*form.getlist("photo"), *form.getlist("evidence"), *form.getlist("files")]
    if len(items) > services.settings.max_photos:
        raise HTTPException(
            status_code=413,
            detail=f"A report can include at most {services.settings.max_photos} photos.",
        )
    photos: list[PhotoAttachment] = []
    for item in items:
        if not isinstance(item, UploadFile):
            raise HTTPException(status_code=422, detail="Every photo field must contain a file.")
        photos.append(await _read_upload(item, services))
    event = AlertEvent(
        source="citizen",
        incident_type=report.report_type,
        location=report.location,
        occurred_at=report.occurred_at,
        description=report.description,
        photos=tuple(photos),
    )
    queued = services.dispatcher.schedule(background_tasks, event)
    return {"report_id": str(uuid.uuid4()), **queued}


@router.get("/email/status")
def email_status(request: Request) -> dict[str, Any]:
    services = _services(request)
    try:
        recipients = services.recipients.list_all()
    except RecipientStoreError as error:
        raise HTTPException(status_code=500, detail=str(error)) from error
    return {
        "configured": services.email.configured,
        "smtp_host": services.settings.smtp_host,
        "recipient_counts": {authority: len(items) for authority, items in recipients.items()},
    }


@router.post("/email/test", status_code=202)
def email_test(request: Request, background_tasks: BackgroundTasks) -> dict[str, str]:
    services = _services(request)
    if not services.email.configured:
        raise HTTPException(status_code=503, detail="Gmail SMTP credentials are not configured.")
    try:
        has_recipients = any(services.recipients.list_all().values())
    except RecipientStoreError as error:
        raise HTTPException(status_code=500, detail=str(error)) from error
    if not has_recipients:
        raise HTTPException(status_code=409, detail="Add at least one email recipient before testing.")
    background_tasks.add_task(services.email.send_test_to_all)
    return {"status": "queued"}


@router.get("/email/recipients")
def list_email_recipients(request: Request) -> dict[str, list[str]]:
    return _services(request).recipients.list_all()


@router.post("/email/recipients", status_code=201)
def add_email_recipient(payload: RecipientInput, request: Request) -> dict[str, Any]:
    services = _services(request)
    try:
        recipients = services.recipients.add(payload.authority, payload.email)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except FileExistsError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except RecipientStoreError as error:
        raise HTTPException(status_code=500, detail=str(error)) from error
    return {"authority": payload.authority, "recipients": recipients}


@router.delete("/email/recipients")
def remove_email_recipient(payload: RecipientInput, request: Request) -> dict[str, Any]:
    services = _services(request)
    try:
        recipients = services.recipients.remove(payload.authority, payload.email)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except RecipientStoreError as error:
        raise HTTPException(status_code=500, detail=str(error)) from error
    return {"authority": payload.authority, "recipients": recipients}


@router.post("/email/recipients/test", status_code=202)
def test_email_recipient(
    payload: RecipientInput,
    request: Request,
    background_tasks: BackgroundTasks,
) -> dict[str, str]:
    services = _services(request)
    if not services.email.configured:
        raise HTTPException(status_code=503, detail="Gmail SMTP credentials are not configured.")
    try:
        address = services.recipients.validate_email(payload.email)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    background_tasks.add_task(services.email.send_test_to, address)
    return {"status": "queued"}


@router.get("/lora/status")
def lora_status(request: Request) -> dict[str, Any]:
    return _services(request).lora.status()


@router.get("/lora/settings")
def get_lora_settings(request: Request) -> dict[str, Any]:
    services = _services(request)
    return {
        **services.lora.port_settings(),
        "available_ports": services.lora.available_ports(),
    }


@router.post("/lora/settings")
def set_lora_settings(payload: LoraPortSettingsInput, request: Request) -> dict[str, Any]:
    try:
        settings = _services(request).lora.set_port_settings(payload.port, payload.baud_rate)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {**settings, "mode": _services(request).lora.status()["mode"]}


@router.post("/lora/test")
def lora_test(request: Request) -> dict[str, Any]:
    return _services(request).lora.broadcast_custom("Sajag LoRa test message")


@router.post("/lora/broadcast")
def lora_broadcast(payload: LoraBroadcastInput, request: Request) -> dict[str, Any]:
    try:
        return _services(request).lora.broadcast_custom(payload.message)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/lora/messages")
def lora_messages(request: Request, limit: int = Query(default=100, ge=1, le=200)):
    return _services(request).lora.transmissions(limit)


@router.get("/lora/receiver/messages")
def lora_receiver_messages(request: Request, limit: int = Query(default=100, ge=1, le=200)):
    return _services(request).lora.receiver_messages(limit)


@router.post("/lora/receiver/siren-test")
def lora_siren_test(request: Request) -> dict[str, Any]:
    return _services(request).lora.siren_test()


@router.delete("/lora/receiver/messages")
def clear_lora_receiver_messages(request: Request) -> dict[str, int]:
    return {"cleared": _services(request).lora.clear_receiver_messages()}


@router.post("/hardware/speaker")
def speaker_control(payload: HardwareCommand, request: Request) -> dict[str, Any]:
    return _services(request).lora.control("SPEAKER", payload.command)


@router.post("/hardware/flashlight")
def flashlight_control(payload: HardwareCommand, request: Request) -> dict[str, Any]:
    return _services(request).lora.control("FLASH", payload.command)
