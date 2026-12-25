from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any


PACKAGE_DIR = Path(__file__).resolve().parent


def confidence_threshold() -> float:
    raw_value = os.getenv("CONFIDENCE_THRESHOLD", "0.40")
    try:
        value = float(raw_value)
    except ValueError as error:
        raise ValueError("CONFIDENCE_THRESHOLD must be a number between 0 and 1.") from error
    if not 0 < value <= 1:
        raise ValueError("CONFIDENCE_THRESHOLD must be greater than 0 and at most 1.")
    return value


def model_path() -> Path:
    configured = os.getenv("MODEL_PATH")
    path = Path(configured).expanduser() if configured else PACKAGE_DIR / "my_model" / "best.pt"
    return path.resolve()


def vehicle_model_path() -> str:
    return os.getenv("VEHICLE_MODEL_PATH", "yolo26n.pt")


@dataclass(frozen=True)
class CameraConfig:
    camera_id: str
    source: int | str
    enabled: bool = True


def _camera_source(value: Any) -> int | str:
    if isinstance(value, bool):
        raise ValueError("Camera sources cannot be boolean values.")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            raise ValueError("Camera sources cannot be empty.")
        if stripped.isdecimal():
            return int(stripped)
        return stripped
    raise ValueError("Camera sources must be camera indices or URL strings.")


def camera_configs(raw_value: str | None = None) -> list[CameraConfig]:
    raw_value = os.getenv("SAJAG_CAMERAS") if raw_value is None else raw_value
    if not raw_value:
        return [CameraConfig(camera_id="camera-1", source=0)]
    try:
        entries = json.loads(raw_value)
    except json.JSONDecodeError as error:
        raise ValueError("SAJAG_CAMERAS must be a JSON array of camera definitions.") from error
    if not isinstance(entries, list) or not entries:
        raise ValueError("SAJAG_CAMERAS must contain at least one camera definition.")

    configs: list[CameraConfig] = []
    seen_ids: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Each SAJAG_CAMERAS entry must be a JSON object.")
        camera_id = entry.get("id")
        if not isinstance(camera_id, str) or not camera_id.strip():
            raise ValueError("Each camera needs a non-empty string id.")
        camera_id = camera_id.strip()
        if camera_id in seen_ids:
            raise ValueError(f"Duplicate camera id: {camera_id}")
        seen_ids.add(camera_id)
        enabled = entry.get("enabled", True)
        if not isinstance(enabled, bool):
            raise ValueError(f"Camera '{camera_id}' enabled must be true or false.")
        if "source" not in entry:
            raise ValueError(f"Camera '{camera_id}' is missing its source.")
        configs.append(
            CameraConfig(
                camera_id=camera_id,
                source=_camera_source(entry["source"]),
                enabled=enabled,
            )
        )
    return configs
