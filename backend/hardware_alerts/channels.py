from __future__ import annotations

import logging
import smtplib
import ssl
import time
from email.message import EmailMessage
from typing import Any

import httpx

from backend.hardware_alerts.config import AlertSettings
from backend.hardware_alerts.recipients import RecipientStore
from backend.hardware_alerts.schemas import AlertEvent, PhotoAttachment

logger = logging.getLogger(__name__)


class ChannelUnavailable(RuntimeError):
    pass


def format_alert_details(event: AlertEvent) -> str:
    confidence = "not provided" if event.confidence is None else f"{event.confidence:.0%}"
    time_text = event.normalized_time.isoformat()
    lines = [
        f"Sajag incident: {event.incident_type.replace('_', ' ')}",
        f"Source: {event.source}",
        f"Location: {event.location}",
        f"Time: {time_text}",
        f"Confidence: {confidence}",
        f"Routed to: {', '.join(event.routed_to) or 'not set'}",
    ]
    if event.ambulances_needed:
        low, high = event.ambulances_needed
        lines.append(f"Estimated ambulances needed: {low}-{high}")
    if event.device_id:
        lines.append(f"Device: {event.device_id}")
    if event.description:
        lines.extend(("", event.description))
    return "\n".join(lines)


def _telegram_caption(event: AlertEvent) -> str:
    details = format_alert_details(event)
    encoded = details.encode("utf-8")
    if len(encoded) <= 1000:
        return details
    return encoded[:997].decode("utf-8", errors="ignore") + "..."


class TelegramSender:
    def __init__(
        self,
        settings: AlertSettings,
        client_factory: Any = httpx.Client,
        attempts: int = 3,
    ) -> None:
        self.settings = settings
        self.client_factory = client_factory
        self.attempts = attempts

    @property
    def configured(self) -> bool:
        return bool(
            self.settings.telegram_bot_token
            and all(
                self.settings.telegram_chat_id(authority)
                for authority in ("ambulance", "rescue_force", "road_authority", "fire_brigade")
            )
        )

    def send_to_authority(self, authority: str, event: AlertEvent) -> None:
        token = self.settings.telegram_bot_token
        chat_id = self.settings.telegram_chat_id(authority)
        if not token or not chat_id:
            raise ChannelUnavailable(f"Telegram is not configured for {authority}.")
        caption = _telegram_caption(event)
        if not event.photos:
            self._post_with_retry(
                f"https://api.telegram.org/bot{token}/sendMessage",
                data={"chat_id": chat_id, "text": caption},
            )
            return
        for index, photo in enumerate(event.photos):
            photo_caption = caption if index == 0 else f"Additional evidence ({index + 1})"
            self._post_with_retry(
                f"https://api.telegram.org/bot{token}/sendPhoto",
                data={"chat_id": chat_id, "caption": photo_caption},
                files={"photo": (photo.filename, photo.content, photo.content_type)},
            )

    def _post_with_retry(
        self,
        url: str,
        *,
        data: dict[str, str],
        files: dict[str, tuple[str, bytes, str]] | None = None,
    ) -> None:
        for attempt in range(self.attempts):
            try:
                with self.client_factory(timeout=8.0) as client:
                    response = client.post(url, data=data, files=files)
                    response.raise_for_status()
                    result = response.json()
                    if not isinstance(result, dict) or result.get("ok") is not True:
                        raise httpx.HTTPError("Telegram API rejected the message.")
                return
            except (httpx.HTTPError, OSError):
                if attempt + 1 < self.attempts:
                    time.sleep(0.25 * (2**attempt))
        raise RuntimeError("Telegram delivery failed after retries.") from None


class EmailSender:
    def __init__(
        self,
        settings: AlertSettings,
        recipients: RecipientStore,
        smtp_factory: Any = smtplib.SMTP,
        smtp_ssl_factory: Any = smtplib.SMTP_SSL,
    ) -> None:
        self.settings = settings
        self.recipients = recipients
        self.smtp_factory = smtp_factory
        self.smtp_ssl_factory = smtp_ssl_factory

    @property
    def configured(self) -> bool:
        return bool(self.settings.smtp_username and self.settings.smtp_app_password)

    def send_to_authority(self, authority: str, event: AlertEvent) -> None:
        addresses = self.recipients.for_authority(authority)
        if not addresses:
            logger.info("No email recipients are configured for %s.", authority)
            return
        for address in addresses:
            try:
                self._send(address, format_alert_details(event), event.photos)
            except ChannelUnavailable as error:
                logger.warning("Email alert for %s was skipped: %s", address, error)
            except Exception:
                logger.exception("Email alert delivery failed for %s.", address)

    def send_test_to(self, address: str) -> None:
        if not self.configured:
            raise ChannelUnavailable("Gmail SMTP credentials are not configured.")
        self._send(address, "This is a Sajag alert-email test.", ())

    def send_test_to_all(self) -> None:
        if not self.configured:
            raise ChannelUnavailable("Gmail SMTP credentials are not configured.")
        for authority, addresses in self.recipients.list_all().items():
            for address in addresses:
                try:
                    self.send_test_to(address)
                except Exception:
                    logger.exception("Test email delivery failed for %s.", address)

    def _send(self, address: str, body: str, photos: tuple[PhotoAttachment, ...]) -> None:
        if not self.configured:
            raise ChannelUnavailable("Gmail SMTP credentials are not configured.")
        message = EmailMessage()
        message["From"] = self.settings.sender_email
        message["To"] = address
        message["Subject"] = "[Sajag] Highway incident alert"
        message.set_content(body)
        for photo in photos:
            maintype, _, subtype = photo.content_type.partition("/")
            message.add_attachment(
                photo.content,
                maintype=maintype or "application",
                subtype=subtype or "octet-stream",
                filename=photo.filename,
            )
        if self.settings.smtp_port == 465:
            with self.smtp_ssl_factory(
                self.settings.smtp_host,
                self.settings.smtp_port,
                timeout=10,
                context=ssl.create_default_context(),
            ) as smtp:
                smtp.login(self.settings.smtp_username, self.settings.smtp_app_password)
                smtp.send_message(message)
            return
        with self.smtp_factory(self.settings.smtp_host, self.settings.smtp_port, timeout=10) as smtp:
            smtp.ehlo()
            smtp.starttls(context=ssl.create_default_context())
            smtp.ehlo()
            smtp.login(self.settings.smtp_username, self.settings.smtp_app_password)
            smtp.send_message(message)
