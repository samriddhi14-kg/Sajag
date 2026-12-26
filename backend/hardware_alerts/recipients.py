from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import threading
from pathlib import Path

from backend.hardware_alerts.schemas import Authority

logger = logging.getLogger(__name__)
AUTHORITIES = ("ambulance", "rescue_force", "road_authority", "fire_brigade")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class RecipientStoreError(RuntimeError):
    pass


class RecipientStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()

    def list_all(self) -> dict[str, list[str]]:
        with self._lock:
            if not self.path.exists():
                return {authority: [] for authority in AUTHORITIES}
            try:
                with self.path.open("r", encoding="utf-8") as recipient_file:
                    data = json.load(recipient_file)
            except (OSError, json.JSONDecodeError) as error:
                logger.exception("Could not read email recipient file %s.", self.path)
                raise RecipientStoreError("Email recipients could not be loaded.") from error
            if not isinstance(data, dict):
                raise RecipientStoreError("Email recipient data must be a JSON object.")
            result: dict[str, list[str]] = {}
            for authority in AUTHORITIES:
                values = data.get(authority, [])
                if not isinstance(values, list) or any(not isinstance(value, str) for value in values):
                    raise RecipientStoreError(f"Recipient list for {authority} is invalid.")
                result[authority] = list(dict.fromkeys(value.lower() for value in values))
            return result

    @staticmethod
    def validate_email(email: str) -> str:
        normalized = email.strip().lower()
        if len(normalized) > 254 or not _EMAIL.fullmatch(normalized):
            raise ValueError("Enter a valid email address.")
        return normalized

    def add(self, authority: Authority, email: str) -> list[str]:
        normalized = self.validate_email(email)
        with self._lock:
            recipients = self.list_all()
            if normalized in recipients[authority]:
                raise FileExistsError("This email is already listed for the authority.")
            recipients[authority].append(normalized)
            self._write(recipients)
            return recipients[authority]

    def remove(self, authority: Authority, email: str) -> list[str]:
        normalized = self.validate_email(email)
        with self._lock:
            recipients = self.list_all()
            if normalized not in recipients[authority]:
                raise FileNotFoundError("This email is not listed for the authority.")
            recipients[authority].remove(normalized)
            self._write(recipients)
            return recipients[authority]

    def for_authority(self, authority: str) -> list[str]:
        if authority not in AUTHORITIES:
            raise ValueError(f"Unknown authority: {authority}.")
        return self.list_all()[authority]

    def _write(self, recipients: dict[str, list[str]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                "w",
                encoding="utf-8",
                dir=self.path.parent,
                delete=False,
            ) as temporary:
                temporary_path = temporary.name
                json.dump(recipients, temporary, indent=2, sort_keys=True)
                temporary.write("\n")
            os.replace(temporary_path, self.path)
        except OSError as error:
            if temporary_path and os.path.exists(temporary_path):
                try:
                    os.unlink(temporary_path)
                except FileNotFoundError:
                    pass
                except OSError:
                    logger.exception("Could not remove temporary recipient file %s.", temporary_path)
            logger.exception("Could not save email recipients to %s.", self.path)
            raise RecipientStoreError("Email recipients could not be saved.") from error
