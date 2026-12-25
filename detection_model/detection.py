from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from .config import confidence_threshold, model_path, vehicle_model_path

logger = logging.getLogger(__name__)

VEHICLE_TYPES = ("bike", "bus", "car", "truck")


@dataclass(frozen=True)
class BoxDetection:
    class_id: int
    name: str
    confidence: float
    xyxy: tuple[int, int, int, int]


@dataclass(frozen=True)
class DetectionSnapshot:
    detections: tuple[BoxDetection, ...] = ()
    vehicle_counts: dict[str, int] | None = None


def _names(model: Any) -> dict[int, str]:
    names = model.names
    if isinstance(names, dict):
        return {int(key): str(value) for key, value in names.items()}
    return {index: str(value) for index, value in enumerate(names)}


def _values(value: Any) -> list[Any]:
    if hasattr(value, "detach"):
        value = value.detach()
    if hasattr(value, "cpu"):
        value = value.cpu()
    if hasattr(value, "tolist"):
        value = value.tolist()
    return value


def _vehicle_type(class_name: str) -> str | None:
    normalized = class_name.lower().replace("-", " ").replace("_", " ")
    if normalized in {"bicycle", "bike", "motorcycle", "motorbike"}:
        return "bike"
    if normalized in {"bus", "car", "truck"}:
        return normalized
    return None


def _vehicle_counts(model: Any, results: Any) -> dict[str, int]:
    counts = {vehicle_type: 0 for vehicle_type in VEHICLE_TYPES}
    if not results:
        return counts
    names = _names(model)
    boxes = getattr(results[0], "boxes", None)
    if boxes is None:
        return counts
    for class_id in _values(boxes.cls):
        kind = _vehicle_type(names.get(int(class_id), ""))
        if kind:
            counts[kind] += 1
    return counts


def _detections(model: Any, results: Any) -> tuple[BoxDetection, ...]:
    if not results:
        return ()
    boxes = getattr(results[0], "boxes", None)
    if boxes is None:
        return ()
    names = _names(model)
    coordinates = _values(boxes.xyxy)
    class_ids = _values(boxes.cls)
    confidences = _values(boxes.conf)
    return tuple(
        BoxDetection(
            class_id=int(class_id),
            name=names.get(int(class_id), f"class_{int(class_id)}"),
            confidence=float(confidence),
            xyxy=tuple(int(round(value)) for value in coordinates[index]),
        )
        for index, (class_id, confidence) in enumerate(zip(class_ids, confidences))
    )


class DetectionService:
    """Serializes inference for all cameras and keeps annotated frames optional."""

    def __init__(
        self,
        configured_model_path: Path | None = None,
        confidence: float | None = None,
        model: Any | None = None,
        vehicle_model: Any | None = None,
        warmup: bool = True,
    ) -> None:
        self.model_path = configured_model_path or model_path()
        self.confidence = confidence_threshold() if confidence is None else confidence
        if not 0 < self.confidence <= 1:
            raise ValueError("Confidence threshold must be greater than 0 and at most 1.")
        self._inference_lock = threading.Lock()
        self.model = model
        self.names: dict[int, str] = {}
        self._vehicle_model = vehicle_model
        self._vehicle_model_attempted = vehicle_model is not None
        self._vehicle_path = vehicle_model_path()

        if self.model is None:
            if not self.model_path.is_file():
                logger.warning(
                    "Detection model not found at %s; cameras will stream without detection.",
                    self.model_path,
                )
            else:
                self.model = self._load_model(self.model_path)
        if self.model is not None:
            self.names = _names(self.model)
            logger.info("Loaded detection model classes: %s", self.names)
            if warmup:
                self._warmup()

    @staticmethod
    def _load_model(path: str | Path) -> Any | None:
        try:
            from ultralytics import YOLO

            return YOLO(str(path))
        except Exception:
            logger.exception("Could not load YOLO model from %s.", path)
            return None

    def _warmup(self) -> None:
        try:
            warmup_frame = np.zeros((640, 640, 3), dtype=np.uint8)
            self.model.predict(
                warmup_frame,
                imgsz=640,
                conf=self.confidence,
                verbose=False,
            )
            logger.info("YOLO warm-up prediction completed.")
        except Exception:
            logger.exception("YOLO warm-up prediction failed; live inference remains enabled.")

    def _load_vehicle_model(self) -> Any | None:
        if not self._vehicle_model_attempted:
            self._vehicle_model_attempted = True
            self._vehicle_model = self._load_model(self._vehicle_path)
        return self._vehicle_model

    def detect(self, frame: np.ndarray) -> DetectionSnapshot:
        if self.model is None:
            return DetectionSnapshot()
        with self._inference_lock:
            try:
                results = self.model.predict(
                    frame,
                    imgsz=640,
                    conf=self.confidence,
                    verbose=False,
                )
                detections = _detections(self.model, results)
                if not any("accident" in detection.name.lower() for detection in detections):
                    return DetectionSnapshot(detections=detections)
                vehicle_model = self._load_vehicle_model()
                if vehicle_model is None:
                    logger.warning(
                        "Vehicle counts unavailable: vehicle model '%s' could not be loaded.",
                        self._vehicle_path,
                    )
                    return DetectionSnapshot(detections=detections)
                vehicle_results = vehicle_model.predict(
                    frame,
                    imgsz=640,
                    conf=self.confidence,
                    verbose=False,
                )
                return DetectionSnapshot(
                    detections=detections,
                    vehicle_counts=_vehicle_counts(vehicle_model, vehicle_results),
                )
            except Exception:
                logger.exception("YOLO inference failed for a camera frame.")
                return DetectionSnapshot()


def draw_detections(frame: np.ndarray, detections: tuple[BoxDetection, ...]) -> np.ndarray:
    for detection in detections:
        color = (
            70 + (detection.class_id * 61) % 150,
            80 + (detection.class_id * 37) % 140,
            100 + (detection.class_id * 83) % 130,
        )
        x1, y1, x2, y2 = detection.xyxy
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
        label = f"{detection.name} {detection.confidence:.2f}"
        (text_width, text_height), baseline = cv2.getTextSize(
            label,
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            1,
        )
        label_top = max(y1, text_height + baseline + 4)
        cv2.rectangle(
            frame,
            (x1, label_top - text_height - baseline - 4),
            (x1 + text_width + 6, label_top),
            color,
            cv2.FILLED,
        )
        cv2.putText(
            frame,
            label,
            (x1 + 3, label_top - baseline - 2),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )
    return frame
