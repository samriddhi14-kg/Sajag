from __future__ import annotations

import logging
import uuid
from collections.abc import Callable, Iterable
from datetime import datetime
from typing import Any

from backend.app.services.database import Database
from backend.app.services.file_storage import FileStorage

logger = logging.getLogger(__name__)

ReportCallback = Callable[[dict[str, Any]], None]


def create_report(
    database: Database,
    storage: FileStorage,
    report_type: str,
    occurred_at: datetime,
    location: str,
    description: str,
    files: Iterable[tuple[str, str, bytes]],
) -> dict[str, Any]:
    report_id = str(uuid.uuid4())
    evidence = storage.save_report_files(report_id, files)
    try:
        return database.save_report(
            report_id=report_id,
            report_type=report_type,
            occurred_at=occurred_at,
            location=location,
            description=description,
            evidence=evidence,
        )
    except Exception:
        logger.exception("Could not save citizen report %s to SQLite.", report_id)
        storage.remove_report_files(report_id)
        raise


def notify_report_callback(callback: ReportCallback | None, report: dict[str, Any]) -> None:
    if callback is None:
        return
    try:
        callback(report)
    except Exception:
        logger.exception("Citizen report callback failed for report %s.", report["report_id"])
