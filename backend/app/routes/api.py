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
import sys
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
# Disaster Detection Model — loaded ONCE, in the background after startup
# ============================================================================
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"
# Suppress noisy OpenCV VideoCapture 'camera index out of range' error spam
os.environ["OPENCV_LOG_LEVEL"] = "SILENT"
try:
    cv2.setLogLevel(0)  # 0 = SILENT
except Exception:
    pass


_disaster_model = None   # stays None until loaded and warmed up
_disaster_class_names: Dict[int, str] = {}
CONF_THRES           = float(os.getenv("CONFIDENCE_THRESHOLD", "0.40"))
DEBOUNCE_FRAMES      = 3     # consecutive positives needed before alert fires
SMS_COOLDOWN_SECONDS = 15    # minimum seconds between Telegram alerts per camera

# Resolve model path: try detection_model/my_model/best.pt relative to project root
_SCRIPT_DIR   = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.abspath(os.path.join(_SCRIPT_DIR, "..", "..", ".."))

_configured_model_path = os.getenv("MODEL_PATH", "").strip()
_MODEL_CANDIDATES = (
    [
        os.path.join(_PROJECT_ROOT, _configured_model_path),
        os.path.join(_PROJECT_ROOT, "detection_model", _configured_model_path),
    ]
    if _configured_model_path and not os.path.isabs(_configured_model_path)
    else [_configured_model_path] if _configured_model_path else []
) + [
    os.path.join(_PROJECT_ROOT, "detection_model", "my_model", "best.pt"),
    os.path.join(_PROJECT_ROOT, "backend", "models", "best.pt"),
]


def _load_disaster_model() -> None:
    global _disaster_model, _disaster_class_names
    try:
        from ultralytics import YOLO
    except ImportError:
        logger.error("ultralytics not installed — disaster detection disabled.")
        return

    model_path = None
    for candidate in _MODEL_CANDIDATES:
        if candidate and os.path.exists(candidate):
            model_path = candidate
            break

    if not model_path:
        logger.warning(
            f"Disaster model not found. Searched: {_MODEL_CANDIDATES}. "
            "Video feed will stream without AI inference."
        )
        return

    try:
        logger.info(f"Loading disaster detection model from: {model_path}")
        model = YOLO(model_path)
        names = getattr(model, "names", {})
        if isinstance(names, list):
            _disaster_class_names = {i: n for i, n in enumerate(names)}
        elif isinstance(names, dict):
            _disaster_class_names = {int(k): str(v) for k, v in names.items()}
        # The first inference does one-off setup that takes seconds (far longer on a busy
        # CPU). Do it now so it cannot delay the first alert once a camera is streaming.
        model(np.zeros((720, 1280, 3), dtype=np.uint8), verbose=False)
        _disaster_model = model
        logger.info(f"Disaster model loaded. Classes: {_disaster_class_names}")
    except Exception as exc:
        logger.error(f"Failed to load disaster model: {exc}")
        _disaster_model = None


_model_thread: Optional[threading.Thread] = None
_model_thread_lock = threading.Lock()


def start_model_loading() -> None:
    """Loads the model on its own thread (once), so live video never waits for it."""
    global _model_thread
    with _model_thread_lock:
        if _model_thread is None:
            _model_thread = threading.Thread(target=_load_disaster_model, daemon=True, name="ModelLoader")
            _model_thread.start()


# Global inference lock — prevents two camera threads from running YOLO simultaneously
_inference_lock = threading.Lock()

# ============================================================================
# Telegram Alert Helper & Direct Endpoint Resolution
# ============================================================================
try:
    import urllib3.util.connection
    _orig_create_connection = urllib3.util.connection.create_connection

    def _patched_create_connection(address, *args, **kwargs):
        host, port = address
        if host == "api.telegram.org":
            host = "149.154.166.110"
        return _orig_create_connection((host, port), *args, **kwargs)

    urllib3.util.connection.create_connection = _patched_create_connection
except Exception as _patch_exc:
    logger.debug(f"Telegram DNS patch skipped: {_patch_exc}")

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID   = os.getenv("TELEGRAM_CHAT_ID",   "").strip()

DISASTER_DISPLAY: Dict[str, tuple] = {
    "flood":         ("🌊", "FLOOD"),
    "road_accident": ("🚗", "ROAD ACCIDENT"),
    "car_accident":  ("🚗", "CAR ACCIDENT"),
    "bike_accident": ("🏍️", "BIKE ACCIDENT"),
    "bus_accident":  ("🚌", "BUS ACCIDENT"),
    "forest_fire":   ("🔥", "FOREST FIRE"),
    "landslide":     ("⛰️",  "LANDSLIDE"),
}


# ==============================================================================
# Authority → Chat ID mapping with disaster routing rules
# Ambulance  : 6750834913  → ALL disasters
# Rescue Force: 7175802906 → ALL disasters
# Road Authority: 5737435362 → flood, landslide
# Fire Brigade: 8846137970  → forest_fire
# ==============================================================================
AUTHORITY_ROUTING: List[Dict[str, Any]] = [
    {
        "name": "🚑 Ambulance",
        "chat_id": "6750834913",
        "triggers": "all",   # receives every detected disaster
    },
    {
        "name": "⛑️ Rescue Force",
        "chat_id": "7175802906",
        "triggers": "all",
    },
    {
        "name": "🛣️ Road Authority",
        "chat_id": "5737435362",
        "triggers": ["flood", "landslide"],
    },
    {
        "name": "🔥 Fire Brigade",
        "chat_id": "8846137970",
        "triggers": ["forest_fire"],
    },
]


def _get_target_authorities(incident_key: str) -> List[Dict[str, Any]]:
    """
    Returns the list of AUTHORITY_ROUTING entries that should be notified
    for a given incident type key (normalised lowercase + underscores).
    """
    matched = []
    for auth in AUTHORITY_ROUTING:
        if auth["triggers"] == "all" or incident_key in auth["triggers"]:
            matched.append(auth)
    return matched


# Ambulance tier mapping for accident classes (per detected box)
ACCIDENT_TIERS: Dict[str, tuple] = {
    "bike_accident": (1, 2, "bike"),
    "car_accident":  (3, 5, "car"),
    "bus_accident":  (15, 20, "bus"),
}


def _compute_accident_vehicle_info(detections: Optional[List[Dict[str, Any]]]) -> Dict[str, Any]:
    """
    Computes vehicle counts and required ambulance range based on detected accident boxes.
    Tiers per box:
      bike_accident -> 1-2 ambulances
      car_accident  -> 3-5 ambulances
      bus_accident  -> 15-20 ambulances
    """
    counts: Dict[str, int] = {}
    if detections:
        for det in detections:
            cname = det.get("cls_name", "").lower().strip().replace(" ", "_")
            if cname in ACCIDENT_TIERS:
                counts[cname] = counts.get(cname, 0) + 1

    if not counts:
        return {
            "vehicle_counts": {},
            "ambulance_low": None,
            "ambulance_high": None,
            "vehicles_line": "none identified",
            "ambulances_line": "unable to estimate - manual assessment required"
        }

    total_low = 0
    total_high = 0
    vehicle_parts = []
    # Consistent ordering
    for cname in ["car_accident", "bus_accident", "bike_accident"]:
        if cname in counts:
            cnt = counts[cname]
            low_per, high_per, label = ACCIDENT_TIERS[cname]
            total_low += cnt * low_per
            total_high += cnt * high_per
            vehicle_parts.append(f"{cnt} x {label}")

    return {
        "vehicle_counts": counts,
        "ambulance_low": total_low,
        "ambulance_high": total_high,
        "vehicles_line": ", ".join(vehicle_parts) if vehicle_parts else "none identified",
        "ambulances_line": f"{total_low}-{total_high}"
    }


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


def _save_incident_snapshot(image_bytes: Optional[bytes], cam_id: int, class_name: str) -> Optional[str]:
    """Saves a JPEG snapshot to backend/static/incidents/ and returns its site-relative URL."""
    if not image_bytes:
        return None
    try:
        _script_dir = os.path.dirname(os.path.abspath(__file__))
        _backend_dir = os.path.abspath(os.path.join(_script_dir, "..", ".."))
        incidents_dir = os.path.join(_backend_dir, "static", "incidents")
        os.makedirs(incidents_dir, exist_ok=True)
        ts = int(time.time())
        safe_name = class_name.lower().replace(" ", "_")
        filename = f"cam{cam_id}_{safe_name}_{ts}.jpg"
        filepath = os.path.join(incidents_dir, filename)
        with open(filepath, "wb") as f:
            f.write(image_bytes)
        return f"/static/incidents/{filename}"
    except Exception as exc:
        logger.warning(f"[Snapshot] Failed to save incident image: {exc}")
        return None


def _send_telegram_alert(cam_id: int, class_name: str, confidence: float,
                          image_bytes: Optional[bytes] = None,
                          frame_detections: Optional[List[Dict[str, Any]]] = None,
                          detection_id: Optional[str] = None,
                          timestamp: Optional[str] = None) -> None:
    clean_key = class_name.lower().strip().replace(" ", "_")
    is_accident = clean_key in ("bike_accident", "car_accident", "bus_accident", "road_accident")

    vehicle_info = None
    if is_accident:
        vehicle_info = _compute_accident_vehicle_info(frame_detections)

    # Also log to Supabase in background
    threading.Thread(
        target=_record_detection_supabase,
        args=(cam_id, class_name, confidence, vehicle_info, detection_id, timestamp),
        daemon=True
    ).start()

    # Also dispatch Email alert to authorities in background
    threading.Thread(
        target=email_service.send_detection_email,
        args=(cam_id, class_name, confidence, image_bytes, vehicle_info),
        daemon=True
    ).start()

    # Save snapshot and dispatch LoRa offline alert (with incident image URL) to field outposts
    snapshot_url = _save_incident_snapshot(image_bytes, cam_id, class_name)
    threading.Thread(
        target=lora_service.send_detection_alert,
        kwargs={
            "cam_id": cam_id,
            "class_name": class_name,
            "confidence": confidence,
            "vehicle_info": vehicle_info,
            "image_url": snapshot_url,
        },
        daemon=True
    ).start()

    if not TELEGRAM_BOT_TOKEN:
        logger.info(
            f"[Telegram] No token — simulated alert cam {cam_id}: "
            f"{class_name} {confidence:.1%}"
        )
        return

    emoji, label = DISASTER_DISPLAY.get(
        clean_key, ("🚨", class_name.replace("_", " ").upper())
    )

    # Determine which authorities should receive this alert
    target_authorities = _get_target_authorities(clean_key)
    if not target_authorities:
        logger.warning(f"[Telegram] No authorities configured for incident type '{clean_key}'. Skipping.")
        return

    try:
        import requests as _req
        for auth in target_authorities:
            target_chat_id = auth["chat_id"]
            auth_name      = auth["name"]
            try:
                # Build per-authority caption with role header
                auth_caption = (
                    f"{emoji} <b>Sajag DISASTER ALERT!</b>\n"
                    f"👤 <b>Notified:</b> {auth_name}\n\n"
                    f"📷 <b>Camera:</b> CAM-0{cam_id}\n"
                    f"⚠️ <b>Event:</b> {label}\n"
                    f"🎯 <b>Confidence:</b> {round(confidence * 100, 1)}%\n"
                    f"⏰ <b>Time:</b> {datetime.datetime.now().strftime('%I:%M %p')}\n"
                    f"📍 <b>Location:</b> Bagmati Monitoring Zone"
                )
                # Append vehicle/ambulance info for accident events
                if is_accident and vehicle_info is not None:
                    auth_caption += (
                        f"\n🚗 <b>Vehicles Involved:</b> {vehicle_info['vehicles_line']}\n"
                        f"🚑 <b>Ambulances Needed:</b> {vehicle_info['ambulances_line']}"
                    )

                if image_bytes:
                    url  = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
                    files = {"photo": (f"{clean_key}.jpg", image_bytes, "image/jpeg")}
                    data  = {"chat_id": target_chat_id, "caption": auth_caption, "parse_mode": "HTML"}
                    resp  = _req.post(url, data=data, files=files, timeout=10)
                else:
                    url  = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
                    data = {"chat_id": target_chat_id, "text": auth_caption, "parse_mode": "HTML"}
                    resp = _req.post(url, json=data, timeout=10)
                if resp.status_code == 200:
                    logger.info(f"[Telegram] Alert sent to {auth_name} ({target_chat_id}) — cam {cam_id}: {label}")
                else:
                    logger.warning(f"[Telegram] API {resp.status_code} for {auth_name} ({target_chat_id}): {resp.text[:200]}")
            except Exception as e:
                logger.error(f"[Telegram] Error sending to {auth_name} ({target_chat_id}): {e}")
    except Exception as exc:
        logger.error(f"[Telegram] Send error: {exc}")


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


_supabase_det_lock = threading.Lock()
_supabase_det_cache: Dict[str, Any] = {
    "records": [],
    "updated_at": 0.0,
    "refreshing": False,
}
_SUPABASE_CACHE_TTL_SEC = 15.0


def _refresh_supabase_detections(limit: int) -> None:
    try:
        if _ctrl_ok:
            fresh = detection_controller.get_detections_history(limit=limit)
            with _supabase_det_lock:
                _supabase_det_cache["records"] = fresh or []
                _supabase_det_cache["updated_at"] = time.time()
    except Exception as exc:
        logger.warning(f"[DetectionsCache] Background Supabase refresh failed: {exc}")
    finally:
        with _supabase_det_lock:
            _supabase_det_cache["refreshing"] = False


def _get_cached_supabase_detections(limit: int) -> List[Dict[str, Any]]:
    now = time.time()
    should_refresh = False
    with _supabase_det_lock:
        records = list(_supabase_det_cache["records"])
        if not _supabase_det_cache["refreshing"] and (now - _supabase_det_cache["updated_at"]) > _SUPABASE_CACHE_TTL_SEC:
            _supabase_det_cache["refreshing"] = True
            should_refresh = True

    if should_refresh:
        threading.Thread(
            target=_refresh_supabase_detections,
            args=(max(limit, 100),),
            daemon=True,
        ).start()

    return records[:limit]


@router.get(
    "/detections",
    status_code=status.HTTP_200_OK,
    summary="Get Detection History Records",
    tags=["Detection"]
)
def get_detections(limit: int = Query(default=50, ge=1, le=200)):
    records = get_camera_detections(limit=limit)
    if _ctrl_ok:
        records.extend(_get_cached_supabase_detections(limit=limit))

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
    "/detections/live",
    status_code=status.HTTP_200_OK,
    summary="Get Live Camera Detection Records",
    tags=["Detection"],
)
def get_live_camera_detections(limit: int = Query(default=50, ge=1, le=200)):
    """Return local live-camera events without waiting on the remote history store."""
    return {"detections": get_camera_detections(limit=limit)}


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
def _open_camera(camera_id: int) -> Optional[cv2.VideoCapture]:
    """
    Opens a camera at 720p and returns it, or None if it is missing or gives no picture.
    Windows: Media Foundation starts faster and at a higher frame rate than DirectShow,
    which remains the fallback for webcams that only work there.
    """
    backends = [cv2.CAP_MSMF, cv2.CAP_DSHOW] if sys.platform == "win32" else [cv2.CAP_ANY]
    for backend in backends:
        cap = cv2.VideoCapture(camera_id, backend)
        if cap.isOpened():
            if backend != cv2.CAP_MSMF:   # Media Foundation picks its own fast format
                cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc('M', 'J', 'P', 'G'))
            cap.set(cv2.CAP_PROP_FRAME_WIDTH,  1280)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
            if backend != cv2.CAP_MSMF:
                cap.set(cv2.CAP_PROP_FPS,          30)
                cap.set(cv2.CAP_PROP_BUFFERSIZE,   1)  # keep buffer tiny → minimal latency
            if cap.read()[0]:
                return cap
        cap.release()
    return None


class CameraStreamManager:
    """
    Thread-safe, dual-thread camera manager.
    - _camera_worker: grabs frames from hardware at ~30fps and encodes annotated JPEG
    - _inference_worker: reads the latest raw frame and runs YOLO asynchronously

    Video display is NEVER blocked by inference; inference updates the overlay
    in the background and the camera thread uses whatever result is current.
    """

    def __init__(self):
        self._cam_threads:   Dict[int, threading.Thread] = {}
        self._inf_threads:   Dict[int, threading.Thread] = {}
        self._frame_locks:   Dict[int, threading.Lock]   = {}   # guards latest raw frame
        self._result_locks:  Dict[int, threading.Lock]   = {}   # guards last inference result
        self._jpeg_locks:    Dict[int, threading.Lock]   = {}   # guards encoded JPEG
        self._stop_events:   Dict[int, threading.Event]  = {}
        self._latest_frame:  Dict[int, Optional[np.ndarray]] = {}
        self._latest_jpeg:   Dict[int, bytes]            = {}
        self._last_result:   Dict[int, Optional[Dict]]   = {}
        self._online_status: Dict[int, bool]             = {}
        self._latest_disaster: Dict[int, Dict[str, Any]] = {}
        self._disabled:        Dict[int, bool]             = {}   # True = user turned camera off
        self._wake_events:     Dict[int, threading.Event]  = {}   # set when a camera is switched on or off
        self._init_lock = threading.Lock()

    # ------------------------------------------------------------------
    def _create_standby_frame(self, camera_id: int,
                              message: str = "Starting camera...") -> bytes:
        img = np.zeros((720, 1280, 3), dtype=np.uint8)
        img[:] = (24, 28, 26)
        cam_label = "Laptop Camera (Index 0)" if camera_id == 0 else "External USB Webcam (Index 1)"
        cv2.putText(img, f"CAM-0{camera_id + 1} - {cam_label}",
                    (60, 320), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (255, 255, 255), 2, cv2.LINE_AA)
        cv2.putText(img, f"Status: {message}",
                    (60, 375), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (120, 180, 150), 2, cv2.LINE_AA)
        cv2.putText(img, f"Bagmati Monitoring Grid - {time.strftime('%Y-%m-%d %H:%M:%S')}",
                    (60, 430), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (160, 165, 160), 1, cv2.LINE_AA)
        _, enc = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 90])
        return enc.tobytes()

    def _create_disabled_frame(self, camera_id: int) -> bytes:
        """Dark frame shown in the MJPEG stream when the camera is turned off."""
        img = np.zeros((720, 1280, 3), dtype=np.uint8)
        img[:] = (10, 10, 12)
        cam_label = "Laptop Camera (Index 0)" if camera_id == 0 else "External USB Webcam (Index 1)"
        cv2.putText(img, f"CAM-0{camera_id + 1} - {cam_label}",
                    (60, 310), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (200, 200, 200), 2, cv2.LINE_AA)
        cv2.putText(img, "Camera disabled - turn on to resume monitoring",
                    (60, 368), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (80, 80, 90), 2, cv2.LINE_AA)
        cv2.putText(img, f"Bagmati Monitoring Grid - {time.strftime('%Y-%m-%d %H:%M:%S')}",
                    (60, 422), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (55, 60, 65), 1, cv2.LINE_AA)
        _, enc = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 90])
        return enc.tobytes()

    # ------------------------------------------------------------------
    def _annotate(self, frame: np.ndarray, result: Optional[Dict],
                  camera_id: int) -> np.ndarray:
        """Draw bounding boxes and status text onto a copy of frame."""
        display  = frame.copy()
        cam_name = "CAM-01 (Laptop)" if camera_id == 0 else "CAM-02 (Webcam)"

        if result is None:
            cv2.putText(display,
                        f"{cam_name}  LIVE  |  {time.strftime('%H:%M:%S')}",
                        (18, 38), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 255, 128), 2, cv2.LINE_AA)
            return display

        debounced  = result.get("debounced", False)
        detections = result.get("detections", [])
        count      = result.get("consecutive_count", 0)

        for det in detections:
            x1, y1, x2, y2 = det["bbox"]
            conf  = det["conf"]
            cname = det["cls_name"]
            _, lbl = DISASTER_DISPLAY.get(cname.lower().replace(" ", "_"), ("X", cname.upper()))
            color = (0, 0, 255) if debounced else (0, 255, 255)
            text  = f"{lbl}: {conf * 100:.1f}%"
            cv2.rectangle(display, (x1, y1), (x2, y2), color, 2)
            (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
            ly = max(y1 - 8, th + 8)
            cv2.rectangle(display, (x1, ly - th - 6), (x1 + tw + 6, ly + 2), color, -1)
            cv2.putText(display, text, (x1 + 3, ly - 3),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 2)

        if debounced and detections:
            top = detections[0]["cls_name"].upper()
            cv2.putText(display, f"ALERT: {top} [{count}/{DEBOUNCE_FRAMES}]",
                        (10, 38), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (0, 0, 255), 2, cv2.LINE_AA)
        elif detections:
            cv2.putText(display, f"VERIFYING... [{count}/{DEBOUNCE_FRAMES}]",
                        (10, 38), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (0, 255, 255), 2, cv2.LINE_AA)
        else:
            cv2.putText(display,
                        f"{cam_name}  LIVE  |  {time.strftime('%H:%M:%S')}",
                        (18, 38), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 255, 128), 2, cv2.LINE_AA)
        return display

    # ------------------------------------------------------------------
    def _camera_worker(self, camera_id: int):
        """
        CAMERA THREAD — pure capture + encode loop. ~30fps.
        No inference here. Just reads camera, overlays last result, encodes JPEG.
        """
        logger.info(f"[CamThread {camera_id}] Starting camera capture thread")
        cap = None
        consecutive_errors = 0

        wake = self._wake_events[camera_id]

        while not self._stop_events[camera_id].is_set():
            wake.clear()   # cleared before the check below, so a later switch is never missed

            # Release the device while disabled, but keep the worker ready to resume.
            if not self.is_camera_enabled(camera_id):
                if cap is not None:
                    cap.release()
                    cap = None
                    logger.info(f"[CamThread {camera_id}] switched off, camera released.")
                self._online_status[camera_id] = False
                consecutive_errors = 0
                self._clear_detection_state(camera_id)
                with self._jpeg_locks[camera_id]:
                    self._latest_jpeg[camera_id] = self._create_disabled_frame(camera_id)
                wake.wait()
                continue

            # ---- open / reconnect ----
            if cap is None or not cap.isOpened():
                try:
                    cap = _open_camera(camera_id)
                except Exception as e:
                    logger.debug(f"[CamThread {camera_id}] open error: {e}")
                    cap = None

                if cap and cap.isOpened():
                    self._online_status[camera_id] = True
                    consecutive_errors = 0
                    logger.info(f"[CamThread {camera_id}] camera connected.")
                else:
                    self._online_status[camera_id] = False
                    with self._jpeg_locks[camera_id]:
                        self._latest_jpeg[camera_id] = self._create_standby_frame(
                            camera_id, "Camera not found, retrying...")
                    wake.wait(5.0)  # wait 5s before retrying, or less if the camera is switched
                    continue

            # ---- read ----
            try:
                ret, frame = cap.read()
            except Exception as e:
                ret, frame = False, None

            if not ret or frame is None:
                consecutive_errors += 1
                if consecutive_errors > 10:
                    logger.warning(f"[CamThread {camera_id}] too many read failures, re-opening")
                    try:
                        cap.release()
                    except Exception:
                        pass
                    cap = None
                    self._online_status[camera_id] = False
                    self._clear_detection_state(camera_id)
                    consecutive_errors = 0
                time.sleep(0.05)
                continue

            consecutive_errors = 0
            self._online_status[camera_id] = True

            # share raw frame with inference thread (non-blocking copy)
            with self._frame_locks[camera_id]:
                self._latest_frame[camera_id] = frame

            # fetch the last inference result (never waits for inference)
            with self._result_locks[camera_id]:
                result = self._last_result.get(camera_id)

            # annotate + encode (fast CPU ops, never blocks on YOLO)
            annotated = self._annotate(frame, result, camera_id)
            ok, enc = cv2.imencode('.jpg', annotated, [cv2.IMWRITE_JPEG_QUALITY, 88])
            if ok:
                with self._jpeg_locks[camera_id]:
                    self._latest_jpeg[camera_id] = enc.tobytes()

            # no sleep here — let the camera read at full hardware speed;
            # the encode time (~2-4ms) provides natural pacing

        if cap is not None:
            try:
                cap.release()
            except Exception:
                pass
        self._online_status[camera_id] = False
        logger.info(f"[CamThread {camera_id}] stopped and hardware released.")

    # ------------------------------------------------------------------
    def _inference_worker(self, camera_id: int):
        """
        INFERENCE THREAD — runs YOLO on the latest frame, completely independent
        of the camera thread. Speed limited only by the model, not the stream.
        """
        logger.info(f"[InfThread {camera_id}] Starting inference thread")
        debounce_count = 0
        last_sms_time  = 0.0

        while not self._stop_events[camera_id].is_set():
            if _disaster_model is None:
                time.sleep(0.5)
                continue

            # camera switched off in the UI: no inference and no alerts
            if not self.is_camera_enabled(camera_id):
                debounce_count = 0
                self._clear_detection_state(camera_id)
                time.sleep(0.2)
                continue

            # take the latest frame; consuming it means one frame is never counted
            # twice for debouncing, and a lost camera cannot keep raising alerts
            with self._frame_locks[camera_id]:
                frame = self._latest_frame.get(camera_id)
                self._latest_frame[camera_id] = None

            if frame is None:
                if not self._online_status.get(camera_id, False):
                    debounce_count = 0
                time.sleep(0.01)
                continue

            # run YOLO (this is the slow step — happens on its own thread)
            try:
                with _inference_lock:
                    results = _disaster_model(frame, verbose=False, conf=CONF_THRES)
                detections = []
                if results and len(results[0].boxes) > 0:
                    for box in results[0].boxes:
                        xyxy     = box.xyxy[0].cpu().numpy().astype(int).tolist()
                        conf     = float(box.conf[0].item())
                        cls_id   = int(box.cls[0].item())
                        cls_name = _disaster_class_names.get(cls_id, f"class_{cls_id}")
                        if cls_name.lower().strip().replace(" ", "_") not in DISASTER_DISPLAY:
                            continue
                        detections.append({"bbox": xyxy, "conf": conf,
                                           "cls_id": cls_id, "cls_name": cls_name})

            except Exception as exc:
                logger.debug(f"[InfThread {camera_id}] inference error: {exc}")
                time.sleep(0.1)
                continue

            # switched off while this frame was being analysed
            if not self.is_camera_enabled(camera_id):
                continue

            # debounce
            if detections:
                debounce_count += 1
            else:
                debounce_count = 0

            debounced = debounce_count >= DEBOUNCE_FRAMES
            best_conf = max((d["conf"] for d in detections), default=0.0)

            # store result for camera thread to overlay
            with self._result_locks[camera_id]:
                self._last_result[camera_id] = {
                    "detections":        detections,
                    "debounced":         debounced,
                    "consecutive_count": debounce_count,
                    "best_conf":         best_conf,
                }

            # Telegram alert on confirmed detection
            if debounced and detections and (time.time() - last_sms_time >= SMS_COOLDOWN_SECONDS):
                last_sms_time = time.time()
                top = max(detections, key=lambda d: d["conf"])
                detection_id = str(uuid.uuid4())
                detection_timestamp = datetime.datetime.now().astimezone().isoformat()
                # evidence is the frame the boxes were computed on, not a later one
                img_bytes = None
                evidence_frame = self._annotate(
                    frame,
                    {"detections": detections, "debounced": True,
                     "consecutive_count": debounce_count},
                    camera_id,
                )
                ok, buf = cv2.imencode('.jpg', evidence_frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
                if ok:
                    img_bytes = buf.tobytes()

                # Update camera manager's latest confirmed disaster state
                cname_clean = top["cls_name"].lower().strip().replace(" ", "_")
                is_acc = cname_clean in ("bike_accident", "car_accident", "bus_accident", "road_accident")
                v_info = _compute_accident_vehicle_info(detections) if is_acc else None
                detection_metadata = {
                    "cam_id": camera_id + 1,
                    "timestamp": detection_timestamp,
                    "location": "Bagmati Monitoring Zone",
                    "source": "live_camera",
                    "event_id": detection_id,
                    "vehicle_counts": v_info.get("vehicle_counts", {}) if v_info else {},
                    "ambulance_low": v_info.get("ambulance_low") if v_info else None,
                    "ambulance_high": v_info.get("ambulance_high") if v_info else None,
                }
                if img_bytes:
                    try:
                        if save_camera_detection_image(detection_id, img_bytes):
                            detection_metadata["image_url"] = f"/api/detections/{detection_id}/image"
                    except Exception as exc:
                        logger.error(f"[DetectionStore] Could not persist camera image: {exc}")

                self._latest_disaster[camera_id] = {
                    "event": top["cls_name"],
                    "confidence": round(float(top["conf"]) * 100, 1),
                    "timestamp": detection_timestamp,
                    "vehicle_counts": v_info.get("vehicle_counts", {}) if v_info else {},
                    "ambulance_low": v_info.get("ambulance_low") if v_info else None,
                    "ambulance_high": v_info.get("ambulance_high") if v_info else None,
                }

                try:
                    save_camera_detection(
                        detection_id=detection_id,
                        created_at=detection_timestamp,
                        device_id=f"CAM-0{camera_id + 1}",
                        object_class=top["cls_name"],
                        confidence=round(float(top["conf"]) * 100, 1),
                        metadata=detection_metadata,
                    )
                except Exception as exc:
                    logger.error(f"[DetectionStore] Could not persist camera event: {exc}")

                threading.Thread(
                    target=_send_telegram_alert,
                    args=(camera_id + 1, top["cls_name"], top["conf"], img_bytes, detections,
                          detection_id, detection_timestamp),
                    daemon=True
                ).start()
                logger.warning(
                    f"[InfThread {camera_id}] DISASTER CONFIRMED: "
                    f"{top['cls_name']} ({top['conf']:.1%}) — Telegram dispatched."
                )

            # no fixed sleep — run as fast as the model allows
            # (typically 5-20 FPS on CPU; stream stays at 30fps regardless)

        logger.info(f"[InfThread {camera_id}] stopped.")

    # ------------------------------------------------------------------
    def ensure_camera(self, camera_id: int):
        with self._init_lock:
            if self._disabled.get(camera_id, False):
                return
            need_start = (
                camera_id not in self._cam_threads
                or not self._cam_threads[camera_id].is_alive()
            )
            if not need_start:
                return

            # initialise shared state
            self._frame_locks[camera_id]  = threading.Lock()
            self._result_locks[camera_id] = threading.Lock()
            self._jpeg_locks[camera_id]   = threading.Lock()
            self._stop_events[camera_id]  = threading.Event()
            self._wake_events[camera_id]  = threading.Event()
            self._online_status[camera_id] = False
            self._latest_frame[camera_id]  = None
            self._latest_jpeg[camera_id]   = self._create_standby_frame(camera_id)
            self._last_result[camera_id]   = None

            # camera thread
            ct = threading.Thread(target=self._camera_worker, args=(camera_id,),
                                  daemon=True, name=f"CamThread_{camera_id}")
            self._cam_threads[camera_id] = ct
            ct.start()

            # inference thread (waits by itself until the model has loaded)
            start_model_loading()
            it = threading.Thread(target=self._inference_worker, args=(camera_id,),
                                  daemon=True, name=f"InfThread_{camera_id}")
            self._inf_threads[camera_id] = it
            it.start()

    def _clear_detection_state(self, camera_id: int) -> None:
        """Forgets the pending frame and overlay so nothing stale is analysed or drawn."""
        with self._frame_locks[camera_id]:
            self._latest_frame[camera_id] = None
        with self._result_locks[camera_id]:
            self._last_result[camera_id] = None

    def set_camera_enabled(self, camera_id: int, enabled: bool) -> None:
        """Switch a camera on or off (frontend toggle). Thread-safe."""
        with self._init_lock:
            self._disabled[camera_id] = not enabled
            wake = self._wake_events.get(camera_id)
        if wake:
            wake.set()

    def is_camera_enabled(self, camera_id: int) -> bool:
        return not self._disabled.get(camera_id, False)

    def get_jpeg_frame(self, camera_id: int) -> bytes:
        # Return a static disabled frame without touching camera threads
        if self._disabled.get(camera_id, False):
            return self._create_disabled_frame(camera_id)
        self.ensure_camera(camera_id)
        with self._jpeg_locks.get(camera_id, self._init_lock):
            return self._latest_jpeg.get(camera_id, self._create_standby_frame(camera_id))

    def get_status(self) -> Dict[str, Any]:
        cams = []
        for cid, (cname, ctype) in enumerate([("CAM-01 (Laptop Camera)", "Integrated"),
                                              ("CAM-02 (USB Webcam)", "External")]):
            disaster_info = self._latest_disaster.get(cid, {})
            cam_data: Dict[str, Any] = {
                "id":      cid,
                "name":    cname,
                "type":    ctype,
                "online":  self._online_status.get(cid, False),
                "enabled": self.is_camera_enabled(cid),
            }
            if disaster_info:
                cam_data["latest_event"]    = disaster_info.get("event")
                cam_data["confidence"]      = disaster_info.get("confidence")
                cam_data["timestamp"]       = disaster_info.get("timestamp")
                cam_data["vehicle_counts"]  = disaster_info.get("vehicle_counts", {})
                cam_data["ambulance_low"]   = disaster_info.get("ambulance_low")
                cam_data["ambulance_high"]  = disaster_info.get("ambulance_high")
            cams.append(cam_data)

        return {
            "cameras": cams,
            "total": 2,
            "online_count": sum(
                1 for v in [self._online_status.get(0, False),
                             self._online_status.get(1, False)] if v
            )
        }


camera_stream_manager = CameraStreamManager()


def generate_camera_stream(camera_id: int = 0):
    """Generator that yields an endless MJPEG stream for the given camera."""
    camera_stream_manager.ensure_camera(camera_id)
    while True:
        frame_bytes = camera_stream_manager.get_jpeg_frame(camera_id)
        if frame_bytes:
            yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')
        time.sleep(0.033)   # ~30fps pacing for the HTTP generator


@router.get("/video_feed", summary="Live Camera MJPEG Stream", tags=["Live Feed"])
async def video_feed(camera_id: int = Query(default=0, ge=0, le=5)):
    """Returns a continuous MJPEG video stream (0=Laptop, 1=Webcam)."""
    return StreamingResponse(
        generate_camera_stream(camera_id),
        media_type="multipart/x-mixed-replace; boundary=frame"
    )


@router.get("/video_feed/{camera_id}", summary="Live Camera MJPEG Stream by ID", tags=["Live Feed"])
async def video_feed_by_id(camera_id: int):
    """Returns a continuous MJPEG video stream from the specified camera ID."""
    return StreamingResponse(
        generate_camera_stream(camera_id),
        media_type="multipart/x-mixed-replace; boundary=frame"
    )


@router.get("/cameras/status", summary="Get Camera Operational Status", tags=["Live Feed"])
async def get_cameras_status():
    """Returns online/offline status of configured cameras."""
    return camera_stream_manager.get_status()


@router.get("/live-alerts", summary="Latest Confirmed Disaster Alerts", tags=["Alerts"])
async def get_live_alerts():
    """
    Returns the latest confirmed disaster event detected per camera.
    The frontend polls this endpoint every few seconds to update the Incident Alerts table.
    """
    alerts = []
    status = camera_stream_manager.get_status()
    for cam in status.get("cameras", []):
        event = cam.get("latest_event")
        if not event:
            continue
        ambulance_low  = cam.get("ambulance_low")
        ambulance_high = cam.get("ambulance_high")
        vehicle_counts = cam.get("vehicle_counts", {})
        total_vehicles = sum(vehicle_counts.values()) if vehicle_counts else None
        alerts.append({
            "camera_id":      cam["id"],
            "camera_name":    cam["name"],
            "event":          event,
            "confidence":     cam.get("confidence"),
            "timestamp":      cam.get("timestamp"),
            "vehicle_counts": vehicle_counts,
            "total_vehicles": total_vehicles,
            "ambulance_low":  ambulance_low,
            "ambulance_high": ambulance_high,
        })
    # Sort newest first
    alerts.sort(key=lambda a: a["timestamp"] or "", reverse=True)
    return {"alerts": alerts, "count": len(alerts)}


@router.post("/cameras/{camera_id}/enable", summary="Enable a camera", tags=["Live Feed"])
async def enable_camera(camera_id: int):
    """Re-enable a camera that was previously disabled via the UI toggle."""
    if camera_id not in (0, 1):
        raise HTTPException(status_code=404, detail="Unknown camera ID")
    camera_stream_manager.set_camera_enabled(camera_id, True)
    camera_stream_manager.ensure_camera(camera_id)
    logger.info(f"Camera {camera_id} enabled via API.")
    return {"camera_id": camera_id, "enabled": True}


@router.post("/cameras/{camera_id}/disable", summary="Disable a camera", tags=["Live Feed"])
async def disable_camera(camera_id: int):
    """Switch a camera off: releases the device and stops its detection and alerts."""
    if camera_id not in (0, 1):
        raise HTTPException(status_code=404, detail="Unknown camera ID")
    camera_stream_manager.set_camera_enabled(camera_id, False)
    logger.info(f"Camera {camera_id} disabled via API.")
    return {"camera_id": camera_id, "enabled": False}


# ============================================================================
# Citizen Incident Report Submission
# ============================================================================
_UPLOAD_DIR = os.path.join(_PROJECT_ROOT, "uploads", "reports")
os.makedirs(_UPLOAD_DIR, exist_ok=True)


def _send_citizen_report_telegram(
    report_id: str,
    incident_type: str,
    incident_time: str,
    location: str,
    description: str,
    saved_files: List[str],
    report_dir: str
) -> None:
    """Dispatches a formatted Telegram alert to the relevant authorities when a citizen submits an incident."""
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip() or TELEGRAM_BOT_TOKEN
    if not bot_token:
        logger.warning(f"[Report {report_id}] Telegram not sent: bot token not configured.")
        return

    # Normalise incident type to match routing keys
    t_clean = incident_type.lower().replace("-", "_").replace(" ", "_")

    # Map citizen-reported type keywords to canonical routing keys
    routing_key = t_clean
    if any(k in t_clean for k in ["accident", "crash", "car", "bike", "bus", "vehicle"]):
        routing_key = "car_accident"   # accident bucket → Ambulance + Rescue Force
    elif any(k in t_clean for k in ["flood", "water", "river"]):
        routing_key = "flood"
    elif any(k in t_clean for k in ["slide", "landslide"]):
        routing_key = "landslide"
    elif any(k in t_clean for k in ["fire", "smoke", "burn"]):
        routing_key = "forest_fire"

    target_authorities = _get_target_authorities(routing_key)
    if not target_authorities:
        logger.warning(f"[Report {report_id}] No authorities matched for type '{routing_key}'. Sending to all.")
        target_authorities = AUTHORITY_ROUTING  # fallback: notify all

    # Choose incident emoji
    emoji = "🚨"
    if any(k in t_clean for k in ["accident", "crash", "car", "bike", "bus", "vehicle"]):
        emoji = "🚗"
    elif any(k in t_clean for k in ["flood", "water", "river"]):
        emoji = "🌊"
    elif any(k in t_clean for k in ["slide", "landslide"]):
        emoji = "⛰️"
    elif any(k in t_clean for k in ["fire", "smoke", "burn"]):
        emoji = "🔥"
    elif any(k in t_clean for k in ["block", "blocked", "traffic"]):
        emoji = "🚧"

    # Truncate description if too long so total caption doesn't exceed 1000 chars for sendPhoto
    clean_desc = (description or "").strip()
    if len(clean_desc) > 400:
        clean_desc = clean_desc[:397] + "..."
    clean_desc = html.escape(clean_desc, quote=False)
    incident_type, incident_time, location = (
        html.escape(str(v), quote=False) for v in (incident_type, incident_time, location)
    )

    files_text = f"{len(saved_files)} file(s)"
    if saved_files:
        files_text += html.escape(f" ({', '.join(saved_files)})", quote=False)

    # Check for image file in saved_files
    primary_image_path = None
    image_exts = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
    for fname in saved_files:
        _, ext = os.path.splitext(fname.lower())
        if ext in image_exts:
            full_path = os.path.join(report_dir, fname)
            if os.path.isfile(full_path):
                primary_image_path = full_path
                break

    img_bytes = None
    if primary_image_path:
        try:
            with open(primary_image_path, "rb") as f:
                img_bytes = f.read()
        except Exception as e:
            logger.warning(f"[Report {report_id}] Could not read evidence image {primary_image_path}: {e}")

    try:
        import requests as _req
        for auth in target_authorities:
            target_chat_id = auth["chat_id"]
            auth_name      = auth["name"]
            try:
                # Per-authority caption with role header
                caption = (
                    f"📢 <b>Sajag CITIZEN INCIDENT REPORT</b>\n"
                    f"👤 <b>Notified:</b> {auth_name}\n\n"
                    f"🆔 <b>Report ID:</b> <code>{report_id}</code>\n"
                    f"⚠️ <b>Incident Type:</b> {emoji} <b>{incident_type}</b>\n"
                    f"📍 <b>Location:</b> {location}\n"
                    f"⏰ <b>Incident Time:</b> {incident_time}\n"
                    f"🕒 <b>Submitted:</b> {datetime.datetime.now().strftime('%Y-%m-%d %I:%M %p')}\n"
                    f"📝 <b>Description:</b>\n{clean_desc}\n\n"
                    f"📎 <b>Evidence:</b> {files_text}"
                )
                if img_bytes:
                    url = f"https://api.telegram.org/bot{bot_token}/sendPhoto"
                    files = {"photo": (os.path.basename(primary_image_path), img_bytes, "image/jpeg")}
                    data = {"chat_id": target_chat_id, "caption": caption, "parse_mode": "HTML"}
                    resp = _req.post(url, data=data, files=files, timeout=10)
                else:
                    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
                    data = {"chat_id": target_chat_id, "text": caption, "parse_mode": "HTML"}
                    resp = _req.post(url, json=data, timeout=10)

                if resp.status_code == 200:
                    logger.info(f"[Report {report_id}] Telegram alert delivered to {auth_name} ({target_chat_id})")
                else:
                    logger.warning(f"[Report {report_id}] Telegram API {resp.status_code} for {auth_name} ({target_chat_id}): {resp.text[:200]}")
            except Exception as e:
                logger.error(f"[Report {report_id}] Error sending Telegram alert to {auth_name} ({target_chat_id}): {e}")
    except Exception as exc:
        logger.error(f"[Report {report_id}] Unexpected error in Telegram alert dispatch: {exc}")


@router.post("/reports/submit", summary="Submit a citizen incident report", tags=["Reports"])
def submit_report(
    incident_type:   str = Form(...),
    incident_time:   str = Form(...),
    location:        str = Form(...),
    description:     str = Form(...),
    evidence_source: str = Form(...),
    captured_at:     List[str] = Form(default=[]),
    evidence:        List[UploadFile] = File(default=[]),
):
    """
    Accepts a citizen incident report (multipart/form-data).
    Only live camera JPEG captures are accepted (gallery uploads are rejected).
    Saves captured photos under uploads/reports/<report_id>/
    and sends notification alerts to authorities.
    """
    if evidence_source.strip().lower() != "live_camera":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only live camera photos are allowed. Gallery uploads are disabled.",
        )

    valid_uploads = [u for u in evidence if u and u.filename]
    if len(valid_uploads) < 5:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least 5 live camera photos are required to submit a report.",
        )
    if len(valid_uploads) > 10:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A maximum of 10 live photos is allowed per report.",
        )

    # Require capture timestamps and ensure every photo was taken right now (within 5 minutes)
    if len(captured_at) != len(valid_uploads):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Each live photo must include a capture timestamp. Please retake using your camera.",
        )

    now_utc = datetime.datetime.now(datetime.timezone.utc)
    for ts in captured_at:
        try:
            parsed = datetime.datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=datetime.timezone.utc)
            age_sec = (now_utc - parsed).total_seconds()
            if age_sec > 300 or age_sec < -60:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Photo is older than 5 minutes. Please take a new live photo and submit again.",
                )
        except HTTPException:
            raise
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid capture timestamp format.",
            )

    max_file_bytes = 10 * 1024 * 1024  # 10 MB per photo
    validated_files: List[tuple] = []
    for idx, upload in enumerate(valid_uploads):
        content_type = (upload.content_type or "").lower()
        base_name = os.path.basename(upload.filename.replace("\\", "/"))
        _, ext = os.path.splitext(base_name.lower())

        if content_type not in ("image/jpeg", "image/jpg") or ext not in (".jpg", ".jpeg"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only live camera JPEG photos are accepted.",
            )

        data = upload.file.read(max_file_bytes + 1)
        if len(data) > max_file_bytes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Captured photo exceeds the 10 MB size limit.",
            )
        # Verify JPEG magic bytes
        if not data.startswith(b"\xff\xd8\xff"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid JPEG image data. Please retake the photo using your camera.",
            )

        safe_name = f"live_{int(time.time())}_{idx + 1}.jpg"
        validated_files.append((safe_name, data))

    report_id  = "RK-" + str(uuid.uuid4())[:6].upper()
    report_dir = os.path.join(_UPLOAD_DIR, report_id)
    os.makedirs(report_dir, exist_ok=True)

    saved_files: List[str] = []
    for safe_name, data in validated_files:
        dest = os.path.join(report_dir, safe_name)
        with open(dest, "wb") as f:
            f.write(data)
        saved_files.append(safe_name)
        logger.info(f"[Report {report_id}] saved live camera photo: {safe_name}")

    logger.info(
        f"[Report {report_id}] submitted — type={incident_type!r} "
        f"location={location!r} source=live_camera files={len(saved_files)}"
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


@router.get("/email/status", summary="Check Email Alert Service Status", tags=["Notifications"])
async def email_status():
    """Returns the configuration status of the Gmail alert system."""
    user = email_service.gmail_user
    configured = email_service.is_configured()
    recipients = email_service._get_recipients()
    return {
        "configured": configured,
        "sender": user,
        "recipients": recipients,
        "smtp_host": os.getenv("SMTP_HOST", "smtp.gmail.com"),
        "smtp_port": int(os.getenv("SMTP_PORT", 587)),
        "note": "Configured and ready" if configured else "GMAIL_APP_PASSWORD not set in .env. Generate a 16-char App Password in Google Account -> Security -> App Passwords."
    }


@router.post("/email/test", summary="Send Test Alert Email", tags=["Notifications"])
def test_email(to_email: Optional[str] = Query(default=None, description="Optional recipient email override")):
    """Sends a test alert email via Gmail SMTP to verify configuration."""
    subject = "🧪 [Sajag] Test Emergency Alert Email"
    html_body = """
    <div style="font-family:sans-serif; max-width:500px; padding:20px; border:1px solid #ddd; border-radius:8px;">
      <h2 style="color:#b91c1c;">Sajag Email Alert System</h2>
      <p>This is a test notification confirming that Gmail SMTP alerts are working successfully.</p>
      <p style="font-size:12px; color:#666;">Bagmati Disaster & Incident Monitoring Operations</p>
    </div>
    """
    recipients = [to_email] if to_email else None
    result = email_service.send_email(
        subject=subject,
        html_content=html_body,
        text_content="Sajag Email Alert System test notification.",
        to_emails=recipients
    )
    return result


@router.get("/alerts/recipients", summary="Get Camera Alert Email Recipients", tags=["Notifications"])
async def get_alert_recipients():
    """Returns the list of recipient emails configured to receive live camera detection alerts."""
    return {
        "success": True,
        "sender": email_service.gmail_user,
        "configured": email_service.is_configured(),
        "recipients": email_service.get_recipients(),
        "smtp_host": email_service.smtp_host,
        "smtp_port": email_service.smtp_port,
    }


@router.post("/alerts/recipients", summary="Add or update alert recipients", tags=["Notifications"])
async def add_alert_recipient(payload: dict = Body(...)):
    """
    Adds an email address or replaces the full list of recipient emails.
    Accepts {"email": "user@gmail.com"} or {"emails": ["user1@gmail.com", "user2@gmail.com"]}
    """
    if "email" in payload:
        email = str(payload.get("email", "")).strip()
        if not email or "@" not in email:
            raise HTTPException(status_code=400, detail="A valid email address is required.")
        updated = email_service.add_recipient(email)
    elif "emails" in payload:
        emails = payload.get("emails", [])
        if not isinstance(emails, list):
            raise HTTPException(status_code=400, detail="'emails' must be an array of strings.")
        updated = email_service.set_recipients(emails)
    else:
        raise HTTPException(status_code=400, detail="Provide 'email' or 'emails' in JSON payload.")

    return {
        "success": True,
        "message": "Alert recipients updated successfully.",
        "recipients": updated,
        "count": len(updated),
    }


@router.delete("/alerts/recipients", summary="Remove an alert recipient", tags=["Notifications"])
async def remove_alert_recipient(email: str = Query(..., description="Email address to remove")):
    """Removes an email address from the alert recipients list."""
    clean_email = email.strip()
    if not clean_email:
        raise HTTPException(status_code=400, detail="Email parameter cannot be empty.")
    updated = email_service.remove_recipient(clean_email)
    return {
        "success": True,
        "message": f"Removed {clean_email} from alert recipients.",
        "recipients": updated,
        "count": len(updated),
    }


@router.post("/alerts/recipients/test", summary="Send Test Alert to Recipients", tags=["Notifications"])
def test_alert_recipients(payload: dict = Body(default={})):
    """Sends a sample camera detection alert email to verify delivery to configured recipients."""
    to_email = payload.get("email")
    recipients = [to_email.strip()] if to_email else email_service.get_recipients()

    # Create a dummy test frame image
    dummy_img = np.zeros((360, 640, 3), dtype=np.uint8)
    dummy_img[:] = (30, 35, 40)
    cv2.putText(dummy_img, "SAJAG LIVE CAMERA TEST", (40, 160), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 128), 2)
    cv2.putText(dummy_img, f"Alert System Verification - {time.strftime('%Y-%m-%d %H:%M:%S')}", (40, 210), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (200, 200, 200), 1)
    ok, buf = cv2.imencode('.jpg', dummy_img)
    img_bytes = buf.tobytes() if ok else None

    result = email_service.send_detection_email(
        cam_id=1,
        class_name="road_accident",
        confidence=0.942,
        image_bytes=img_bytes,
        vehicle_info={
            "vehicles_line": "1 x car, 1 x bike (simulated test)",
            "ambulances_line": "1-2"
        },
        to_emails=recipients
    )
    return result


# ==============================================================================
# LoRa Offline Radio Alert API Endpoints
# ==============================================================================
@router.get("/alerts/lora/status", summary="Get LoRa Radio Service Status", tags=["LoRa"])
def get_lora_status():
    """Returns real-time connection status, transmitter serial port, and alert statistics for LoRa."""
    return lora_service.get_status()


@router.post("/alerts/lora/test", summary="Send Test LoRa Alert Broadcast", tags=["LoRa"])
def test_lora_broadcast():
    """Broadcasts a verification test packet over LoRa radio."""
    return lora_service.test_alert()


@router.post("/alerts/lora/broadcast", summary="Send Custom LoRa Alert", tags=["LoRa"])
def broadcast_custom_lora(payload: dict = Body(default={})):
    """Broadcasts a custom or simulated emergency disaster message over LoRa radio."""
    message = payload.get("message")
    event_type = payload.get("event_type")
    cam_id = payload.get("cam_id", 1)
    confidence = payload.get("confidence")
    location = payload.get("location", "Bagmati Monitoring Zone")

    vehicle_info = payload.get("vehicle_info")

    if event_type:
        return lora_service.send_detection_alert(
            cam_id=int(cam_id),
            class_name=str(event_type),
            confidence=float(confidence) if confidence is not None else None,
            vehicle_info=vehicle_info,
            location=str(location),
        )
    elif message:
        return lora_service.send_custom_alert(str(message))
    else:
        return lora_service.test_alert()


@router.post("/alerts/lora/config", summary="Reconfigure LoRa Port & Settings", tags=["LoRa"])
def configure_lora(payload: dict = Body(...)):
    """Dynamically updates the LoRa serial COM port or baud rate and re-establishes connection."""
    port = payload.get("port")
    baud_rate = payload.get("baud_rate")
    return lora_service.reconnect(port=port, baud_rate=int(baud_rate) if baud_rate else None)


@router.get("/alerts/lora/receiver", summary="Get LoRa Receiver Telemetry & Packets", tags=["LoRa"])
async def get_lora_receiver():
    """Returns incoming emergency LoRa packets, signal telemetry, and siren state."""
    return lora_service.get_receiver_data()


@router.post("/alerts/lora/receiver/test-siren", summary="Test Community Siren Alarm", tags=["LoRa"])
async def test_lora_receiver_siren():
    """Triggers an offline community siren test packet."""
    return lora_service.trigger_siren_test()


@router.post("/alerts/lora/receiver/clear", summary="Clear LoRa Receiver Packets", tags=["LoRa"])
async def clear_lora_receiver_packets():
    """Clears stored incoming packets from the receiver node memory."""
    lora_service.clear_received_packets()
    return {"success": True, "message": "Receiver logs cleared"}
