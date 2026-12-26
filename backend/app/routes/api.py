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






