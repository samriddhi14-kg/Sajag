from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import httpx

from backend.hardware_alerts.channels import EmailSender, TelegramSender
from backend.hardware_alerts.config import AlertSettings
from backend.hardware_alerts.dispatcher import AlertDispatcher
from backend.hardware_alerts.lora import LoraSerialManager
from backend.hardware_alerts.recipients import RecipientStore
from backend.hardware_alerts.routing import IncidentRouter
from backend.hardware_alerts.schemas import AlertEvent


class FakeSMTP:
    sent = []

    def __init__(self, host: str, port: int, timeout: int) -> None:
        self.host = host
        self.port = port

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def ehlo(self):
        return None

    def starttls(self, context):
        return None

    def login(self, username: str, password: str):
        return None

    def send_message(self, message):
        type(self).sent.append(message)


def test_email_sender_uses_saved_recipients_and_mock_smtp(tmp_path):
    FakeSMTP.sent.clear()
    settings = AlertSettings(
        smtp_username="alerts@example.org",
        smtp_app_password="mock-password",
    )
    recipients = RecipientStore(tmp_path / "recipients.json")
    recipients.add("ambulance", "dispatch@example.org")
    sender = EmailSender(settings, recipients, smtp_factory=FakeSMTP)
    event = AlertEvent(
        "camera",
        "bike_accident",
        "Highway 1",
        datetime.now(timezone.utc),
        confidence=0.8,
        routed_to=("ambulance",),
        ambulances_needed=(1, 2),
    )

    sender.send_to_authority("ambulance", event)

    assert sender.configured is True
    assert len(FakeSMTP.sent) == 1
    assert FakeSMTP.sent[0]["To"] == "dispatch@example.org"
    assert "Estimated ambulances needed: 1-2" in FakeSMTP.sent[0].get_body().get_content()


def test_telegram_sender_retries_using_mock_http_client():
    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"ok": True}

    class FakeClient:
        attempts = 0

        def __init__(self, timeout: float) -> None:
            self.timeout = timeout

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, *args, **kwargs):
            type(self).attempts += 1
            if type(self).attempts < 2:
                raise httpx.ConnectError("mock failure")
            return FakeResponse()

    sender = TelegramSender(
        AlertSettings(
            telegram_bot_token="mock-token",
            telegram_ambulance_chat_id="mock-chat",
        ),
        client_factory=FakeClient,
        attempts=2,
    )
    event = AlertEvent("citizen", "flood", "Highway", datetime.now(timezone.utc))

    sender.send_to_authority("ambulance", event)

    assert FakeClient.attempts == 2


def test_dispatch_attempts_lora_even_when_authority_channels_fail(caplog):
    class BrokenChannel:
        def send_to_authority(self, authority, event):
            raise RuntimeError("expected mock failure")

    router = IncidentRouter()
    event, _ = router.prepare_event(
        AlertEvent("citizen", "flood", "Highway", datetime.now(timezone.utc))
    )
    lora = LoraSerialManager()
    dispatcher = AlertDispatcher(router, BrokenChannel(), BrokenChannel(), lora)

    dispatcher.dispatch(event)

    transmissions = lora.transmissions()
    assert transmissions[0]["mode"] == "simulation"
    assert transmissions[0]["message"].startswith("[Sajag-LORA]")
    assert "alert delivery failed" in caplog.text
