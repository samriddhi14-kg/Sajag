from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env", override=False)


def _positive_int(name: str, default: int) -> int:
    raw = os.getenv(name, str(default))
    try:
        value = int(raw)
    except ValueError as error:
        raise ValueError(f"{name} must be a positive integer.") from error
    if value <= 0:
        raise ValueError(f"{name} must be a positive integer.")
    return value


@dataclass(frozen=True)
class AlertSettings:
    project_root: Path = PROJECT_ROOT
    recipients_file: Path = Path(
        os.getenv("ALERT_RECIPIENTS_FILE", "backend/data/email_recipients.json")
    )
    telegram_bot_token: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    telegram_ambulance_chat_id: str = os.getenv("TELEGRAM_CHAT_ID_AMBULANCE", "")
    telegram_rescue_chat_id: str = os.getenv("TELEGRAM_CHAT_ID_RESCUE_FORCE", "")
    telegram_road_chat_id: str = os.getenv("TELEGRAM_CHAT_ID_ROAD_AUTHORITY", "")
    telegram_fire_chat_id: str = os.getenv("TELEGRAM_CHAT_ID_FIRE_BRIGADE", "")
    smtp_host: str = os.getenv("SMTP_HOST", "smtp.gmail.com")
    smtp_port: int = _positive_int("SMTP_PORT", 587)
    smtp_username: str = os.getenv("SMTP_USERNAME", "")
    smtp_app_password: str = os.getenv("SMTP_APP_PASSWORD", "")
    smtp_from: str = os.getenv("SMTP_FROM", "")
    lora_serial_port: str = os.getenv("LORA_SERIAL_PORT", "")
    max_upload_bytes: int = _positive_int("ALERT_MAX_UPLOAD_BYTES", 5 * 1024 * 1024)
    max_photos: int = _positive_int("ALERT_MAX_PHOTOS", 3)

    @property
    def resolved_recipients_file(self) -> Path:
        path = self.recipients_file.expanduser()
        return path.resolve() if path.is_absolute() else (self.project_root / path).resolve()

    @property
    def sender_email(self) -> str:
        return self.smtp_from or self.smtp_username

    def telegram_chat_id(self, authority: str) -> str:
        chat_ids = {
            "ambulance": self.telegram_ambulance_chat_id,
            "rescue_force": self.telegram_rescue_chat_id,
            "road_authority": self.telegram_road_chat_id,
            "fire_brigade": self.telegram_fire_chat_id,
        }
        return chat_ids[authority]
