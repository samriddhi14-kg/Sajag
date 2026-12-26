from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(PROJECT_ROOT / ".env", override=False)


def _positive_integer(name: str, default: int) -> int:
    raw = os.getenv(name, str(default))
    try:
        value = int(raw)
    except ValueError as error:
        raise ValueError(f"{name} must be a positive integer.") from error
    if value <= 0:
        raise ValueError(f"{name} must be a positive integer.")
    return value


@dataclass(frozen=True)
class Settings:
    project_root: Path = PROJECT_ROOT
    database_path: Path = Path(os.getenv("SAJAG_DATABASE_PATH", "backend/data/sajag.sqlite3"))
    static_dir: Path = Path(os.getenv("SAJAG_STATIC_DIR", "backend/static"))
    report_upload_dir: Path = Path(os.getenv("SAJAG_REPORT_UPLOAD_DIR", "uploads/reports"))
    supabase_url: str = os.getenv("SUPABASE_URL", "")
    supabase_key: str = os.getenv("SUPABASE_KEY", "")
    max_upload_bytes: int = _positive_integer("MAX_UPLOAD_BYTES", 10 * 1024 * 1024)
    max_report_files: int = _positive_integer("MAX_REPORT_FILES", 5)
    frontend_origin: str = os.getenv("FRONTEND_ORIGIN", "http://localhost:3000")
    log_level: str = os.getenv("LOG_LEVEL", "INFO").upper()

    def resolve(self, path: Path) -> Path:
        expanded = path.expanduser()
        return expanded.resolve() if expanded.is_absolute() else (self.project_root / expanded).resolve()

    @property
    def resolved_database_path(self) -> Path:
        return self.resolve(self.database_path)

    @property
    def resolved_static_dir(self) -> Path:
        return self.resolve(self.static_dir)

    @property
    def resolved_report_upload_dir(self) -> Path:
        return self.resolve(self.report_upload_dir)
