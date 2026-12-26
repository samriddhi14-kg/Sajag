"""
API Router module.
Defines HTTP endpoints for system health checks, detection processing, hardware control, and dashboard metrics.
Integrates disaster detection model (YOLO) with Telegram alerts, debouncing, and live annotated MJPEG streams.
"""
import cv2
import os
import time
import threading
import datetime
import html
import re
import shutil
import uuid
import numpy as np
from typing import Optional, Dict, Any, List
from fastapi import APIRouter, status, Query, Body, UploadFile, File, Form, HTTPException
from fastapi.responses import FileResponse, StreamingResponse, JSONResponse
from app.utils.logger import get_logger
from app.services.email_service import email_service
from app.services.lora_service import lora_service
from app.services.camera_detection_store import (
    get_camera_detection_image_path,
    get_camera_detections,
    save_camera_detection,
    save_camera_detection_image,
)

# Load env vars (.env file at project root)
from dotenv import load_dotenv
load_dotenv()

logger = get_logger(__name__)
router = APIRouter()


# ============================================================================
# Telegram Alert Helper & Direct Endpoint Resolution
# ============================================================================


def _record_detection_supabase(cam_id: int, object_class: str, confidence: float,
                               vehicle_info: Optional[Dict[str, Any]] = None,
                               detection_id: Optional[str] = None,
                               timestamp: Optional[str] = None) -> None:
    """Save disaster detection event to Supabase DB asynchronously."""
    sup_url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    sup_key = os.getenv("SUPABASE_SERVICE_KEY") or os.getenv("SUPABASE_KEY", "").strip()
    if not sup_url or not sup_key:
        return
    try:
        import requests as _req
        headers = {
            "apikey": sup_key,
            "Authorization": f"Bearer {sup_key}",
            "Content-Type": "application/json",
            "Prefer": "return=representation"
        }
        device_name = f"CAM-0{cam_id}"
        meta: Dict[str, Any] = {
            "cam_id": cam_id,
            "timestamp": timestamp or datetime.datetime.now().astimezone().isoformat(),
            "location": "Bagmati Monitoring Zone",
            "source": "live_camera",
        }
        if detection_id:
            meta["event_id"] = detection_id
        if vehicle_info:
            meta["vehicle_counts"] = vehicle_info.get("vehicle_counts", {})
            meta["ambulance_low"] = vehicle_info.get("ambulance_low")
            meta["ambulance_high"] = vehicle_info.get("ambulance_high")

        payload = {
            "device_id": device_name,
            "object_class": object_class,
            "confidence": round(float(confidence) * 100, 1),
            "metadata": meta
        }
        url = f"{sup_url}/rest/v1/detections"
        resp = _req.post(url, json=payload, headers=headers, timeout=5)
        if resp.status_code in (200, 201):
            logger.info(f"[Supabase] Logged detection for {device_name}: {object_class}")
        else:
            logger.warning(f"[Supabase] Detection insert returned {resp.status_code}: {resp.text[:200]}")
    except Exception as exc:
        logger.error(f"[Supabase] Logging error: {exc}")




@router.get(
    "/health",
    status_code=status.HTTP_200_OK,
    summary="System Health Check",
    tags=["System"]
)
async def health_check():
    """Returns the operational status of the Sajag backend API."""
    return {
        "status":        "online",
        "service":       "Sajag Disaster Detection Backend API",
        "version":       "2.0.0",
        "model_loaded":  _disaster_model is not None,
        "model_classes": _disaster_class_names,
    }


# ---- Keep original controller-based routes with safe import fallback ----
try:
    from app.models.schemas import DetectionPayload, DetectionResponse
    from app.controllers.detection_controller import detection_controller
    _ctrl_ok = True
except Exception:
    _ctrl_ok = False


@router.post(
    "/detect",
    status_code=status.HTTP_200_OK,
    summary="Process Object Detection Event",
    tags=["Detection"]
)
async def handle_detection(payload: dict = Body(...)):
    """Receives detection data payloads."""
    if _ctrl_ok:
        from app.models.schemas import DetectionPayload as DP
        return await detection_controller.process_detection(DP(**payload))
    return {"status": "received", "payload": payload}


@router.get(
    "/dashboard/summary",
    status_code=status.HTTP_200_OK,
    summary="Get Dashboard Summary Metrics",
    tags=["Dashboard"]
)
def get_dashboard_summary():
    if _ctrl_ok:
        return detection_controller.get_dashboard_summary()
    return {"message": "unavailable"}


def _detection_sort_key(record: Dict[str, Any]) -> float:
    """Orders local (+05:45) and Supabase (UTC) records by actual instant, not by text."""
    raw = record.get("created_at") or (record.get("metadata") or {}).get("timestamp") or ""
    try:
        return datetime.datetime.fromisoformat(str(raw).replace("Z", "+00:00")).timestamp()
    except (ValueError, OSError):
        return 0.0


@router.get(
    "/detections",
    status_code=status.HTTP_200_OK,
    summary="Get Detection History Records",
    tags=["Detection"]
)
def get_detections(limit: int = Query(default=50, ge=1, le=200)):
    records = get_camera_detections(limit=limit)
    if _ctrl_ok:
        records.extend(detection_controller.get_detections_history(limit=limit))

    unique_records = []
    seen_ids = set()
    for record in records:
        metadata = record.get("metadata") or {}
        event_id = metadata.get("event_id")
        if event_id and event_id in seen_ids:
            continue
        if event_id:
            seen_ids.add(event_id)
        unique_records.append(record)
    records = sorted(
        unique_records,
        key=_detection_sort_key,
        reverse=True,
    )[:limit]
    # Ensure vehicle_counts, ambulance_low, ambulance_high are flattened for consumers
    enriched = []
    for rec in (records or []):
        meta = rec.get("metadata") or {}
        rec_copy = dict(rec)
        if "vehicle_counts" in meta:
            rec_copy["vehicle_counts"] = meta.get("vehicle_counts")
        if "ambulance_low" in meta:
            rec_copy["ambulance_low"] = meta.get("ambulance_low")
        if "ambulance_high" in meta:
            rec_copy["ambulance_high"] = meta.get("ambulance_high")
        enriched.append(rec_copy)
    return {"detections": enriched}


@router.get(
    "/detections/{detection_id}/image",
    status_code=status.HTTP_200_OK,
    summary="Get Stored Camera Detection Image",
    tags=["Detection"],
)
async def get_detection_image(detection_id: str):
    image_path = get_camera_detection_image_path(detection_id)
    if image_path is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Detection image not found")
    return FileResponse(image_path, media_type="image/jpeg")


@router.get(
    "/speakers",
    status_code=status.HTTP_200_OK,
    summary="Get Speaker Hardware Status",
    tags=["Hardware"]
)
def get_speakers():
    if _ctrl_ok:
        return detection_controller.get_speaker_status()
    return {"speakers": []}


@router.post(
    "/speakers/control",
    status_code=status.HTTP_200_OK,
    summary="Manual Speaker Override Control",
    tags=["Hardware"]
)
def control_speaker(action: str = Query(..., description="'ON' or 'OFF'")):
    if _ctrl_ok:
        return detection_controller.trigger_speaker(action=action)
    return {"status": f"speaker {action}"}


@router.post(
    "/lights/control",
    status_code=status.HTTP_200_OK,
    summary="Manual Flash Light Override Control",
    tags=["Hardware"]
)
def control_light(action: str = Query(..., description="'ON' or 'OFF'")):
    if _ctrl_ok:
        return detection_controller.trigger_light(action=action)
    return {"status": f"light {action}"}


@router.get(
    "/notifications",
    status_code=status.HTTP_200_OK,
    summary="Get Notification History Logs",
    tags=["Notifications"]
)
def get_notifications(limit: int = Query(default=50, ge=1, le=200)):
    if _ctrl_ok:
        return detection_controller.get_notifications(limit=limit)
    return {"notifications": []}


@router.get(
    "/analytics",
    status_code=status.HTTP_200_OK,
    summary="Get Analytics Metrics",
    tags=["Analytics"]
)
def get_analytics():
    if _ctrl_ok:
        return detection_controller.get_analytics()
    return {"analytics": {}}



# ============================================================================
# Camera Stream Manager — SPLIT THREAD ARCHITECTURE
#
# Camera thread  : captures frames at ~30fps, encodes JPEG → never blocked
# Inference thread: runs YOLO asynchronously → never blocks the camera thread
# Result is shared via locks; annotations overlay the latest result on every frame
# ============================================================================


# ============================================================================
# Citizen Incident Report Submission
# ============================================================================
_UPLOAD_DIR = os.path.join(_PROJECT_ROOT, "uploads", "reports")
os.makedirs(_UPLOAD_DIR, exist_ok=True)




@router.post("/reports/submit", summary="Submit a citizen incident report", tags=["Reports"])
def submit_report(
    incident_type: str = Form(...),
    incident_time: str = Form(...),
    location:      str = Form(...),
    description:   str = Form(...),
    evidence: List[UploadFile] = File(default=[]),
):
    """
    Accepts a citizen incident report (multipart/form-data).
    Saves uploaded evidence files to disk under uploads/reports/<report_id>/
    and sends Telegram notification alerts to authorities.
    """
    report_id  = "RK-" + str(uuid.uuid4())[:6].upper()
    report_dir = os.path.join(_UPLOAD_DIR, report_id)
    os.makedirs(report_dir, exist_ok=True)

    saved_files: List[str] = []
    for upload in evidence:
        if not upload.filename:
            continue
        # drop any directory part and the characters Windows gives a meaning (drive, stream)
        base_name = os.path.basename(upload.filename.replace("\\", "/"))
        safe_name = re.sub(r'[<>:"|?*\x00-\x1f]', "_", base_name).strip(". ") or "evidence"
        stem, ext = os.path.splitext(safe_name)
        safe_name = f"{stem[:100]}{ext[:10]}"
        if safe_name in saved_files:
            safe_name = f"{stem[:100]}_{len(saved_files) + 1}{ext[:10]}"
        dest = os.path.join(report_dir, safe_name)
        with open(dest, "wb") as f:
            shutil.copyfileobj(upload.file, f)
        saved_files.append(safe_name)
        logger.info(f"[Report {report_id}] saved evidence file: {safe_name}")

    logger.info(
        f"[Report {report_id}] submitted — type={incident_type!r} "
        f"location={location!r} files={len(saved_files)}"
    )

    # Dispatch Telegram alert in background thread
    threading.Thread(
        target=_send_citizen_report_telegram,
        args=(report_id, incident_type, incident_time, location, description, saved_files, report_dir),
        daemon=True
    ).start()

    # Dispatch Email alert to authorities in background thread
    threading.Thread(
        target=email_service.send_citizen_report_email,
        args=(report_id, incident_type, incident_time, location, description, saved_files, report_dir),
        daemon=True
    ).start()

    # Dispatch LoRa offline broadcast to remote field stations in background thread
    threading.Thread(
        target=lora_service.send_citizen_alert,
        args=(report_id, incident_type, location, incident_time),
        daemon=True
    ).start()

    return JSONResponse({
        "success":       True,
        "report_id":     report_id,
        "incident_type": incident_type,
        "incident_time": incident_time,
        "location":      location,
        "files_saved":   saved_files,
        "message":       "Report received. Authorities have been notified.",
    })


