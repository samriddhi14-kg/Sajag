from __future__ import annotations

import json
import logging
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.app.models.schemas import DetectionCreate

logger = logging.getLogger(__name__)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_iso(value: datetime | str | None = None) -> str:
    if value is None:
        return utc_now().isoformat()
    parsed = value if isinstance(value, datetime) else datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat()


def parse_metadata(value: str | dict[str, Any] | None) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if not value:
        return {}
    try:
        decoded = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        logger.warning("Encountered invalid stored JSON metadata.")
        return {}
    return decoded if isinstance(decoded, dict) else {}


def parse_timestamp(value: str | datetime | None) -> float:
    if not value:
        return float("-inf")
    try:
        parsed = value if isinstance(value, datetime) else datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.timestamp()
    except (ValueError, TypeError, OverflowError):
        return float("-inf")


class Database:
    def __init__(self, database_path: Path) -> None:
        self.path = database_path

    def connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(str(self.path), timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    def initialize(self) -> None:
        with self.connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS detections (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    object_class TEXT NOT NULL,
                    confidence REAL NOT NULL CHECK(confidence >= 0 AND confidence <= 1),
                    metadata TEXT NOT NULL DEFAULT '{}',
                    image_path TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_detections_created_at
                    ON detections(created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_detections_device_id
                    ON detections(device_id);
                CREATE TABLE IF NOT EXISTS devices (
                    id TEXT PRIMARY KEY,
                    device_type TEXT NOT NULL,
                    name TEXT NOT NULL,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    metadata TEXT NOT NULL DEFAULT '{}',
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS notifications (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    category TEXT NOT NULL,
                    message TEXT NOT NULL,
                    metadata TEXT NOT NULL DEFAULT '{}',
                    is_read INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS idx_notifications_created_at
                    ON notifications(created_at DESC);
                CREATE TABLE IF NOT EXISTS speaker_logs (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    speaker_id TEXT NOT NULL,
                    command TEXT NOT NULL,
                    message TEXT,
                    result TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS system_logs (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    category TEXT NOT NULL,
                    message TEXT NOT NULL,
                    metadata TEXT NOT NULL DEFAULT '{}'
                );
                CREATE TABLE IF NOT EXISTS daily_analytics (
                    day TEXT PRIMARY KEY,
                    detection_count INTEGER NOT NULL DEFAULT 0,
                    report_count INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS reports (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    occurred_at TEXT NOT NULL,
                    report_type TEXT NOT NULL,
                    location TEXT NOT NULL,
                    description TEXT NOT NULL,
                    evidence TEXT NOT NULL DEFAULT '[]'
                );
                CREATE INDEX IF NOT EXISTS idx_reports_created_at
                    ON reports(created_at DESC);
                """
            )

    def save_detection(self, event: DetectionCreate) -> dict[str, Any]:
        identifier = str(uuid.uuid4())
        created_at = utc_iso()
        metadata_json = json.dumps(event.metadata, ensure_ascii=False, separators=(",", ":"))
        with self.connect() as connection:
            connection.execute(
                """INSERT INTO detections
                (id, created_at, device_id, object_class, confidence, metadata)
                VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    identifier,
                    created_at,
                    event.device_id,
                    event.object_class,
                    event.confidence,
                    metadata_json,
                ),
            )
            day = datetime.fromisoformat(created_at).date().isoformat()
            connection.execute(
                """INSERT INTO daily_analytics (day, detection_count, updated_at)
                VALUES (?, 1, ?)
                ON CONFLICT(day) DO UPDATE SET
                    detection_count = detection_count + 1,
                    updated_at = excluded.updated_at""",
                (day, created_at),
            )
        return {
            "id": identifier,
            "created_at": created_at,
            "device_id": event.device_id,
            "object_class": event.object_class,
            "confidence": event.confidence,
            "metadata": event.metadata,
            "image_path": None,
        }

    def set_detection_image(self, identifier: str, image_path: str) -> None:
        with self.connect() as connection:
            result = connection.execute(
                "UPDATE detections SET image_path = ? WHERE id = ?",
                (image_path, identifier),
            )
            if result.rowcount != 1:
                raise LookupError(f"Detection {identifier} no longer exists.")

    def _detection_from_row(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "created_at": row["created_at"],
            "device_id": row["device_id"],
            "object_class": row["object_class"],
            "confidence": row["confidence"],
            "metadata": parse_metadata(row["metadata"]),
            "image_path": row["image_path"],
        }

    def list_detections(self, limit: int = 200) -> list[dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM detections ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [self._detection_from_row(row) for row in rows]

    def get_detection(self, identifier: str) -> dict[str, Any] | None:
        with self.connect() as connection:
            row = connection.execute("SELECT * FROM detections WHERE id = ?", (identifier,)).fetchone()
        return self._detection_from_row(row) if row else None

    def save_report(
        self,
        report_id: str,
        report_type: str,
        occurred_at: datetime,
        location: str,
        description: str,
        evidence: list[str],
    ) -> dict[str, Any]:
        created_at = utc_iso()
        normalized_occurred_at = utc_iso(occurred_at)
        with self.connect() as connection:
            connection.execute(
                """INSERT INTO reports
                (id, created_at, occurred_at, report_type, location, description, evidence)
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    report_id,
                    created_at,
                    normalized_occurred_at,
                    report_type,
                    location,
                    description,
                    json.dumps(evidence, ensure_ascii=False),
                ),
            )
            day = datetime.fromisoformat(created_at).date().isoformat()
            connection.execute(
                """INSERT INTO daily_analytics (day, report_count, updated_at)
                VALUES (?, 1, ?)
                ON CONFLICT(day) DO UPDATE SET
                    report_count = report_count + 1,
                    updated_at = excluded.updated_at""",
                (day, created_at),
            )
        return {
            "report_id": report_id,
            "created_at": created_at,
            "occurred_at": normalized_occurred_at,
            "report_type": report_type,
            "location": location,
            "description": description,
            "evidence": evidence,
        }

    def upsert_device(self, device_id: str, device_type: str, name: str, active: bool = True) -> None:
        now = utc_iso()
        with self.connect() as connection:
            connection.execute(
                """INSERT INTO devices (id, device_type, name, is_active, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    device_type = excluded.device_type,
                    name = excluded.name,
                    is_active = excluded.is_active,
                    updated_at = excluded.updated_at""",
                (device_id, device_type, name, int(active), now),
            )

    def list_speakers(self) -> list[dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                """SELECT id, device_type, name, is_active, metadata, updated_at
                FROM devices WHERE lower(device_type) = 'speaker' ORDER BY name"""
            ).fetchall()
        return [
            {
                "id": row["id"],
                "device_type": row["device_type"],
                "name": row["name"],
                "is_active": bool(row["is_active"]),
                "metadata": parse_metadata(row["metadata"]),
                "updated_at": row["updated_at"],
            }
            for row in rows
        ]

    def log_speaker_control(self, speaker_id: str, command: str, message: str | None) -> dict[str, Any]:
        entry = {
            "id": str(uuid.uuid4()),
            "created_at": utc_iso(),
            "speaker_id": speaker_id,
            "command": command,
            "message": message,
            "result": "queued_offline",
        }
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO speaker_logs (id, created_at, speaker_id, command, message, result) VALUES (?, ?, ?, ?, ?, ?)",
                (entry["id"], entry["created_at"], speaker_id, command, message, entry["result"]),
            )
            connection.execute(
                """INSERT INTO devices (id, device_type, name, is_active, updated_at)
                VALUES (?, 'speaker', ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    is_active = excluded.is_active,
                    updated_at = excluded.updated_at""",
                (speaker_id, speaker_id, int(command == "ON"), entry["created_at"]),
            )
        return entry

    def log_system_event(self, category: str, message: str, metadata: dict[str, Any]) -> dict[str, Any]:
        entry = {
            "id": str(uuid.uuid4()),
            "created_at": utc_iso(),
            "category": category,
            "message": message,
            "metadata": metadata,
        }
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO system_logs (id, created_at, category, message, metadata) VALUES (?, ?, ?, ?, ?)",
                (
                    entry["id"],
                    entry["created_at"],
                    category,
                    message,
                    json.dumps(metadata, ensure_ascii=False),
                ),
            )
        return entry

    def create_notification(self, category: str, message: str, metadata: dict[str, Any]) -> dict[str, Any]:
        entry = {
            "id": str(uuid.uuid4()),
            "created_at": utc_iso(),
            "category": category,
            "message": message,
            "metadata": metadata,
            "is_read": False,
        }
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO notifications (id, created_at, category, message, metadata) VALUES (?, ?, ?, ?, ?)",
                (
                    entry["id"],
                    entry["created_at"],
                    category,
                    message,
                    json.dumps(metadata, ensure_ascii=False),
                ),
            )
        return entry

    def list_notifications(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM notifications ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            {
                "id": row["id"],
                "created_at": row["created_at"],
                "category": row["category"],
                "message": row["message"],
                "metadata": parse_metadata(row["metadata"]),
                "is_read": bool(row["is_read"]),
            }
            for row in rows
        ]

    def dashboard_summary(self) -> dict[str, Any]:
        today = utc_now().date().isoformat()
        with self.connect() as connection:
            detection_count = connection.execute(
                "SELECT COUNT(*) FROM detections WHERE created_at >= ?",
                (f"{today}T00:00:00",),
            ).fetchone()[0]
            report_count = connection.execute(
                "SELECT COUNT(*) FROM reports WHERE created_at >= ?",
                (f"{today}T00:00:00",),
            ).fetchone()[0]
            device_count = connection.execute(
                "SELECT COUNT(*) FROM devices WHERE is_active = 1"
            ).fetchone()[0]
            speaker_count = connection.execute(
                "SELECT COUNT(*) FROM devices WHERE lower(device_type) = 'speaker'"
            ).fetchone()[0]
            latest = connection.execute(
                "SELECT * FROM detections ORDER BY created_at DESC LIMIT 10"
            ).fetchall()
        return {
            "date": today,
            "detections_today": detection_count,
            "reports_today": report_count,
            "active_devices": device_count,
            "speakers": speaker_count,
            "latest_detections": [self._detection_from_row(row) for row in latest],
        }

    def list_analytics(self, limit: int = 30) -> list[dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT day, detection_count, report_count, updated_at FROM daily_analytics ORDER BY day DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]
