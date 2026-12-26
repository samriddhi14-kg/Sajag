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
