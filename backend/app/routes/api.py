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
# Disaster Detection Model — loaded ONCE at module startup
# ============================================================================
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"
# Suppress noisy OpenCV VideoCapture 'camera index out of range' error spam
os.environ["OPENCV_LOG_LEVEL"] = "SILENT"
try:
    cv2.setLogLevel(0)  # 0 = SILENT
except Exception:
    pass


_disaster_model = None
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
        _disaster_model = YOLO(model_path)
        names = getattr(_disaster_model, "names", {})
        if isinstance(names, list):
            _disaster_class_names = {i: n for i, n in enumerate(names)}
        elif isinstance(names, dict):
            _disaster_class_names = {int(k): str(v) for k, v in names.items()}
        # The first inference does one-off setup that takes seconds (far longer on a busy
        # CPU). Do it now so it cannot delay the first alert once a camera is streaming.
        _disaster_model(np.zeros((720, 1280, 3), dtype=np.uint8), verbose=False)
        logger.info(f"Disaster model loaded. Classes: {_disaster_class_names}")
    except Exception as exc:
        logger.error(f"Failed to load disaster model: {exc}")
        _disaster_model = None


_load_disaster_model()

# Global inference lock — prevents two camera threads from running YOLO simultaneously
_inference_lock = threading.Lock()

# ============================================================================
# Telegram Alert Helper & Direct Endpoint Resolution
# ============================================================================









# ============================================================================
# Camera Stream Manager — SPLIT THREAD ARCHITECTURE
#
# Camera thread  : captures frames at ~30fps, encodes JPEG → never blocked
# Inference thread: runs YOLO asynchronously → never blocks the camera thread
# Result is shared via locks; annotations overlay the latest result on every frame
# ============================================================================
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
        self._init_lock = threading.Lock()

    # ------------------------------------------------------------------
    def _create_standby_frame(self, camera_id: int) -> bytes:
        img = np.zeros((720, 1280, 3), dtype=np.uint8)
        img[:] = (24, 28, 26)
        cam_label = "Laptop Camera (Index 0)" if camera_id == 0 else "External USB Webcam (Index 1)"
        cv2.putText(img, f"CAM-0{camera_id + 1} - {cam_label}",
                    (60, 320), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (255, 255, 255), 2, cv2.LINE_AA)
        cv2.putText(img, "Status: Standby / Waiting for connection...",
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

        while not self._stop_events[camera_id].is_set():
            # ---- open / reconnect ----
            if cap is None or not cap.isOpened():
                try:
                    cap = cv2.VideoCapture(camera_id, cv2.CAP_DSHOW)
                    if not cap.isOpened():
                        cap = cv2.VideoCapture(camera_id)
                except Exception as e:
                    logger.debug(f"[CamThread {camera_id}] open error: {e}")
                    cap = None

                if cap and cap.isOpened():
                    try:
                        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc('M', 'J', 'P', 'G'))
                        cap.set(cv2.CAP_PROP_FRAME_WIDTH,  1280)
                        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
                        cap.set(cv2.CAP_PROP_FPS,          30)
                        cap.set(cv2.CAP_PROP_BUFFERSIZE,   1)  # keep buffer tiny → minimal latency
                    except Exception:
                        pass
                    self._online_status[camera_id] = True
                    consecutive_errors = 0
                    logger.info(f"[CamThread {camera_id}] camera connected.")
                else:
                    self._online_status[camera_id] = False
                    with self._jpeg_locks[camera_id]:
                        self._latest_jpeg[camera_id] = self._create_standby_frame(camera_id)
                    time.sleep(5.0)  # wait 5s before retrying — avoids OpenCV error spam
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

        if cap and cap.isOpened():
            try:
                cap.release()
            except Exception:
                pass
        logger.info(f"[CamThread {camera_id}] stopped.")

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
            self._online_status[camera_id] = False
            self._latest_frame[camera_id]  = None
            self._latest_jpeg[camera_id]   = self._create_standby_frame(camera_id)
            self._last_result[camera_id]   = None

            # camera thread
            ct = threading.Thread(target=self._camera_worker, args=(camera_id,),
                                  daemon=True, name=f"CamThread_{camera_id}")
            self._cam_threads[camera_id] = ct
            ct.start()

            # inference thread (only if model is loaded)
            if _disaster_model is not None:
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
        """Enable or disable a camera (frontend toggle). Thread-safe."""
        with self._init_lock:
            self._disabled[camera_id] = not enabled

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
    logger.info(f"Camera {camera_id} enabled via API.")
    return {"camera_id": camera_id, "enabled": True}


@router.post("/cameras/{camera_id}/disable", summary="Disable a camera", tags=["Live Feed"])
async def disable_camera(camera_id: int):
    """Disable a camera so it stops sending a live stream (shows an off-screen)."""
    if camera_id not in (0, 1):
        raise HTTPException(status_code=404, detail="Unknown camera ID")
    camera_stream_manager.set_camera_enabled(camera_id, False)
    logger.info(f"Camera {camera_id} disabled via API.")
    return {"camera_id": camera_id, "enabled": False}


# ============================================================================
# Citizen Incident Report Submission
# ============================================================================






