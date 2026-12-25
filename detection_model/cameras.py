from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable

import cv2
import numpy as np

from .config import CameraConfig, camera_configs
from .detection import DetectionService, DetectionSnapshot, draw_detections

logger = logging.getLogger(__name__)

CONFIRMATION_FRAMES = 3
ALERT_COOLDOWN_SECONDS = 15.0
CAMERA_RETRY_SECONDS = 2.0
CAMERA_ONLINE_TIMEOUT_SECONDS = 5.0
JPEG_QUALITY = 80

EventCallback = Callable[[dict[str, Any]], None]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class CameraWorker:
    def __init__(
        self,
        config: CameraConfig,
        detector: DetectionService,
        on_event: EventCallback,
    ) -> None:
        self.config = config
        self.detector = detector
        self.on_event = on_event
        self._state_lock = threading.RLock()
        self._stop_event = threading.Event()
        self._capture: cv2.VideoCapture | None = None
        self._capture_thread: threading.Thread | None = None
        self._detection_thread: threading.Thread | None = None
        self._enabled = False
        self._online = False
        self._last_frame_at: datetime | None = None
        self._frame: np.ndarray | None = None
        self._jpeg: bytes = self._offline_jpeg("Camera disabled")
        self._sequence = 0
        self._detections: tuple[Any, ...] = ()
        self._vehicle_counts: dict[str, int] = {}
        self._positive_streak = 0
        self._last_alert_at: float | None = None
        self._last_alert: dict[str, Any] | None = None
        if config.enabled:
            self.enable()

    @staticmethod
    def _offline_jpeg(message: str) -> bytes:
        frame = np.zeros((360, 640, 3), dtype=np.uint8)
        frame[:] = (42, 49, 44)
        cv2.putText(
            frame,
            message,
            (30, 190),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            (230, 230, 230),
            2,
            cv2.LINE_AA,
        )
        success, encoded = cv2.imencode(".jpg", frame)
        if not success:
            raise RuntimeError("Could not create the camera offline frame.")
        return encoded.tobytes()

    def enable(self) -> None:
        with self._state_lock:
            if self._enabled and self._capture_thread and self._capture_thread.is_alive():
                return
            self._stop_event = threading.Event()
            self._enabled = True
            self._jpeg = self._offline_jpeg("Waiting for camera")
            self._capture_thread = threading.Thread(
                target=self._capture_loop,
                name=f"sajag-capture-{self.config.camera_id}",
                daemon=True,
            )
            self._detection_thread = threading.Thread(
                target=self._detection_loop,
                name=f"sajag-detection-{self.config.camera_id}",
                daemon=True,
            )
            self._capture_thread.start()
            self._detection_thread.start()

    def disable(self) -> None:
        with self._state_lock:
            self._enabled = False
            self._online = False
            self._stop_event.set()
            capture = self._capture
            self._capture = None
        if capture is not None:
            capture.release()
        for worker_thread in (self._capture_thread, self._detection_thread):
            if worker_thread and worker_thread.is_alive():
                worker_thread.join(timeout=2.0)
        with self._state_lock:
            self._frame = None
            self._detections = ()
            self._vehicle_counts = {}
            self._jpeg = self._offline_jpeg("Camera disabled")

    def status(self) -> dict[str, Any]:
        with self._state_lock:
            online = (
                self._online
                and self._last_frame_at is not None
                and (_utc_now() - self._last_frame_at).total_seconds()
                < CAMERA_ONLINE_TIMEOUT_SECONDS
            )
            return {
                "camera_id": self.config.camera_id,
                "enabled": self._enabled,
                "online": online,
                "source": str(self.config.source),
                "last_frame_at": self._last_frame_at.isoformat() if self._last_frame_at else None,
            }

    def last_alert(self) -> dict[str, Any] | None:
        with self._state_lock:
            return dict(self._last_alert) if self._last_alert else None

    def frames(self):
        while True:
            with self._state_lock:
                frame = self._jpeg
                enabled = self._enabled
            if not enabled:
                frame = self._offline_jpeg("Camera disabled")
            yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + frame + b"\r\n"
            time.sleep(0.08)

    def _capture_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                capture = cv2.VideoCapture(self.config.source)
                opened = capture.isOpened()
            except Exception:
                logger.exception("Could not initialize camera %s.", self.config.camera_id)
                self._stop_event.wait(CAMERA_RETRY_SECONDS)
                continue
            if not opened:
                logger.warning(
                    "Camera %s could not open source %s.",
                    self.config.camera_id,
                    self.config.source,
                )
                capture.release()
                with self._state_lock:
                    self._online = False
                    self._jpeg = self._offline_jpeg("Camera offline")
                self._stop_event.wait(CAMERA_RETRY_SECONDS)
                continue

            with self._state_lock:
                self._capture = capture
            while not self._stop_event.is_set():
                try:
                    success, frame = capture.read()
                except Exception:
                    logger.exception("Camera %s failed while reading a frame.", self.config.camera_id)
                    success, frame = False, None
                if not success or frame is None:
                    logger.warning("Camera %s stopped returning frames.", self.config.camera_id)
                    with self._state_lock:
                        self._online = False
                        self._jpeg = self._offline_jpeg("Camera disconnected")
                    break
                now = _utc_now()
                with self._state_lock:
                    self._frame = frame
                    self._sequence += 1
                    self._online = True
                    self._last_frame_at = now
                    detections = self._detections
                annotated = draw_detections(frame.copy(), detections)
                try:
                    encoded_ok, encoded = cv2.imencode(
                        ".jpg",
                        annotated,
                        [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY],
                    )
                except Exception:
                    logger.exception("Could not encode a frame from camera %s.", self.config.camera_id)
                    continue
                if encoded_ok:
                    with self._state_lock:
                        self._jpeg = encoded.tobytes()
            with self._state_lock:
                if self._capture is capture:
                    self._capture = None
            capture.release()
            if not self._stop_event.is_set():
                self._stop_event.wait(CAMERA_RETRY_SECONDS)

    def _detection_loop(self) -> None:
        last_sequence = -1
        while not self._stop_event.is_set():
            with self._state_lock:
                frame = self._frame.copy() if self._frame is not None else None
                sequence = self._sequence
            if frame is None or sequence == last_sequence:
                self._stop_event.wait(0.02)
                continue
            last_sequence = sequence
            snapshot = self.detector.detect(frame)
            self._update_detections(snapshot)
            if snapshot.detections:
                self._confirm_detection(snapshot)
            else:
                with self._state_lock:
                    self._positive_streak = 0

    def _update_detections(self, snapshot: DetectionSnapshot) -> None:
        with self._state_lock:
            self._detections = snapshot.detections
            self._vehicle_counts = dict(snapshot.vehicle_counts)

    def _confirm_detection(self, snapshot: DetectionSnapshot) -> None:
        now = time.monotonic()
        with self._state_lock:
            self._positive_streak += 1
            if self._positive_streak < CONFIRMATION_FRAMES:
                return
            if (
                self._last_alert_at is not None
                and now - self._last_alert_at < ALERT_COOLDOWN_SECONDS
            ):
                return
            occurrence_counts: dict[str, int] = {}
            for detection in snapshot.detections:
                occurrence_counts[detection.name] = occurrence_counts.get(detection.name, 0) + 1
            event: dict[str, Any] = {
                "camera_id": self.config.camera_id,
                "occurred_at": _utc_now().isoformat(),
                "classes": occurrence_counts,
                "detections": [
                    {
                        "class_name": detection.name,
                        "confidence": detection.confidence,
                        "box": list(detection.xyxy),
                    }
                    for detection in snapshot.detections
                ],
            }
            if any("accident" in name.lower() for name in occurrence_counts):
                if snapshot.vehicle_counts is None:
                    event["vehicle_counts_available"] = False
                else:
                    event["vehicles"] = dict(snapshot.vehicle_counts)
                    event["vehicle_counts_available"] = True
            self._last_alert_at = now
            self._last_alert = event
            self._positive_streak = 0
        try:
            self.on_event(event)
        except Exception:
            logger.exception("The event callback failed for camera %s.", self.config.camera_id)


class CameraManager:
    def __init__(
        self,
        detector: DetectionService,
        configs: list[CameraConfig] | None = None,
        on_event: EventCallback | None = None,
    ) -> None:
        self.detector = detector
        self._events_lock = threading.Lock()
        self._latest_events: dict[str, dict[str, Any]] = {}
        self._external_callback = on_event
        self._callback = self._dispatch_event
        configs = camera_configs() if configs is None else configs
        self._cameras = {
            config.camera_id: CameraWorker(config, detector, self._callback)
            for config in configs
        }

    def _remember_event(self, event: dict[str, Any]) -> None:
        with self._events_lock:
            self._latest_events[event["camera_id"]] = event

    def _dispatch_event(self, event: dict[str, Any]) -> None:
        self._remember_event(event)
        if self._external_callback:
            self._external_callback(event)

    def start(self) -> None:
        for camera in self._cameras.values():
            if camera.status()["enabled"]:
                camera.enable()

    def stop(self) -> None:
        for camera in self._cameras.values():
            camera.disable()

    def camera(self, camera_id: str) -> CameraWorker:
        try:
            return self._cameras[camera_id]
        except KeyError as error:
            raise KeyError(f"Unknown camera: {camera_id}") from error

    def statuses(self) -> list[dict[str, Any]]:
        return [camera.status() for camera in self._cameras.values()]

    def latest_events(self) -> list[dict[str, Any]]:
        with self._events_lock:
            events = list(self._latest_events.values())
        return sorted(events, key=lambda event: event["occurred_at"], reverse=True)
