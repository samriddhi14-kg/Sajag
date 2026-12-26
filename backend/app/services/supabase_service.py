from __future__ import annotations

import logging
from typing import Any

from backend.app.config.settings import Settings
from backend.app.services.database import parse_timestamp

logger = logging.getLogger(__name__)


class SupabaseService:
    def __init__(self, settings: Settings, client: Any | None = None) -> None:
        self.client = client
        if self.client is None and settings.supabase_url and settings.supabase_key:
            try:
                from supabase import create_client

                self.client = create_client(settings.supabase_url, settings.supabase_key)
                logger.info("Supabase client configured.")
            except ImportError:
                logger.warning("Supabase credentials are configured but the optional client is not installed.")
            except Exception:
                logger.exception("Could not initialize Supabase; using local SQLite only.")
        if self.client is None:
            logger.info("Supabase is not configured; local SQLite remains the system of record.")

    @property
    def enabled(self) -> bool:
        return self.client is not None

    def copy_detection(self, detection: dict[str, Any]) -> None:
        if not self.enabled:
            return
        try:
            self.client.table("detections").upsert(detection, on_conflict="id").execute()
        except Exception:
            logger.exception("Could not copy detection %s to Supabase; SQLite copy retained.", detection["id"])

    def list_detections(self, limit: int) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        try:
            response = (
                self.client.table("detections")
                .select("id,created_at,device_id,object_class,confidence,metadata,image_path")
                .order("created_at", desc=True)
                .limit(limit)
                .execute()
            )
            records = getattr(response, "data", None)
            if not isinstance(records, list):
                logger.error("Supabase returned an invalid detections response; using SQLite only.")
                return []
            return [dict(record) for record in records if isinstance(record, dict)]
        except Exception:
            logger.exception("Could not read detections from Supabase; using SQLite records.")
            return []

    def upsert_record(self, table_name: str, record: dict[str, Any]) -> None:
        if not self.enabled:
            return
        try:
            self.client.table(table_name).upsert(record, on_conflict="id").execute()
        except Exception:
            logger.exception("Could not mirror %s record to Supabase; local copy retained.", table_name)


def merge_detections(
    local_records: list[dict[str, Any]],
    remote_records: list[dict[str, Any]],
    limit: int,
) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for record in remote_records:
        identifier = record.get("id")
        if identifier is not None:
            merged[str(identifier)] = record
    for record in local_records:
        identifier = record.get("id")
        if identifier is not None:
            merged[str(identifier)] = record
    return sorted(
        merged.values(),
        key=lambda record: (parse_timestamp(record.get("created_at")), str(record.get("id", ""))),
        reverse=True,
    )[:limit]
