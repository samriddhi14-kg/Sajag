from __future__ import annotations

import base64
import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient

from backend.hardware_alerts.app import create_app
from backend.hardware_alerts.channels import EmailSender, TelegramSender
from backend.hardware_alerts.config import AlertSettings
from backend.hardware_alerts.dispatcher import AlertDispatcher
from backend.hardware_alerts.lora import LORA_MAX_BYTES, LORA_PREFIX, LoraSerialManager, format_incident_message
from backend.hardware_alerts.recipients import RecipientStore
from backend.hardware_alerts.routing import IncidentRouter
from backend.hardware_alerts.schemas import AlertEvent, PhotoAttachment

JPEG_BYTES = b"\xff\xd8\xff\xe0sajag-test"


class FakeChannel:
    configured = True

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.sent: list[tuple[str, AlertEvent]] = []
        self.tested: list[str] = []
        self.all_tests = 0
        self._lock = threading.Lock()

    def send_to_authority(self, authority: str, event: AlertEvent) -> None:
        with self._lock:
            self.sent.append((authority, event))
        if self.fail:
            raise RuntimeError("mock delivery failure")

    def send_test_to(self, address: str) -> None:
        self.tested.append(address)

    def send_test_to_all(self) -> None:
        self.all_tests += 1


class FakeLora:
    def __init__(self) -> None:
        self.manager = LoraSerialManager(reconnect_seconds=0.01)

    def start(self) -> None:
        self.manager.start()

    def stop(self) -> None:
        self.manager.stop()

    def status(self):
        return self.manager.status()

    def port_settings(self):
        return self.manager.port_settings()

    def available_ports(self):
        return []

    def set_port_settings(self, port, baud_rate=9600):
        return self.manager.set_port_settings(port, baud_rate)

    def broadcast_custom(self, message):
        return self.manager.broadcast_custom(message)

    def broadcast_incident(self, event):
        return self.manager.broadcast_incident(event)

    def control(self, device, command):
        return self.manager.control(device, command)

    def siren_test(self):
        return self.manager.siren_test()

    def receiver_messages(self, limit=100):
        return self.manager.receiver_messages(limit)

    def clear_receiver_messages(self):
        return self.manager.clear_receiver_messages()

    def transmissions(self, limit=100):
        return self.manager.transmissions(limit)


def test_incident_routing_and_ambulance_estimates():
    router = IncidentRouter()

    def event(kind: str) -> AlertEvent:
        return AlertEvent("camera", kind, "Highway", datetime.now(timezone.utc))

    bike = router.route(event("bike_accident"))
    car = router.route(event("car_accident"))
    bus = router.route(event("bus_accident"))
    flood = router.route(event("flood"))
    landslide = router.route(event("landslide"))
    fire = router.route(event("forest fire"))

    assert bike.authorities == ("ambulance", "rescue_force")
    assert bike.ambulances_needed == (1, 2)
    assert car.ambulances_needed == (3, 5)
    assert bus.ambulances_needed == (15, 20)
    assert flood.authorities == ("ambulance", "rescue_force", "road_authority")
    assert landslide.authorities == ("ambulance", "rescue_force", "road_authority")
    assert fire.authorities == ("ambulance", "rescue_force", "fire_brigade")


def test_dispatch_isolates_failed_channel_from_other_channels(caplog):
    telegram = FakeChannel(fail=True)
    email = FakeChannel()
    lora = FakeLora()
    dispatcher = AlertDispatcher(IncidentRouter(), telegram, email, lora)
    event = AlertEvent(
        source="citizen",
        incident_type="flood",
        location="Bagmati highway",
        occurred_at=datetime.now(timezone.utc),
    )
    routed, _ = IncidentRouter().prepare_event(event)

    dispatcher.dispatch(routed)

    assert len(telegram.sent) == 3
    assert len(email.sent) == 3
    assert lora.manager.transmissions()[0]["mode"] == "simulation"
    assert "Telegram alert delivery failed" in caplog.text


def test_lora_messages_are_single_line_and_within_240_utf8_bytes():
    event = AlertEvent(
        source="camera",
        incident_type="landslide",
        location="भक्तपुर" * 100,
        occurred_at=datetime.now(timezone.utc),
        confidence=0.91,
        description="माटो" * 100,
    )

    message = format_incident_message(event)

    assert message.startswith(LORA_PREFIX)
    assert "\n" not in message and "\r" not in message
    assert len(message.encode("utf-8")) <= LORA_MAX_BYTES


def test_recipient_store_persists_normalizes_and_prevents_duplicates(tmp_path):
    store = RecipientStore(tmp_path / "recipients.json")

    assert store.add("ambulance", "Dispatch@Example.com") == ["dispatch@example.com"]
    assert json.loads((tmp_path / "recipients.json").read_text(encoding="utf-8"))["ambulance"] == [
        "dispatch@example.com"
    ]
    try:
        store.add("ambulance", "dispatch@example.com")
    except FileExistsError:
        pass
    else:
        raise AssertionError("duplicate recipients should be rejected")
    assert store.remove("ambulance", "DISPATCH@example.com") == []


def test_alert_api_runs_offline_with_mocked_senders_and_routes_camera_and_citizen_inputs(tmp_path):
    settings = AlertSettings(
        project_root=tmp_path,
        recipients_file=Path("recipients.json"),
        telegram_bot_token="",
        smtp_username="",
        smtp_app_password="",
        lora_serial_port="",
    )
    telegram = FakeChannel()
    email = FakeChannel()
    lora = FakeLora()
    app = create_app(
        settings,
        telegram_sender=telegram,
        email_sender=email,
        lora_manager=lora,
    )
    encoded_photo = base64.b64encode(JPEG_BYTES).decode("ascii")
    with TestClient(app) as client:
        health = client.get("/api/health")
        camera = client.post(
            "/api/detect",
            json={
                "object_class": "bus_accident",
                "location": "Prithvi Highway",
                "confidence": 0.87,
                "photo_base64": encoded_photo,
            },
        )
        report = client.post(
            "/api/reports/submit",
            data={
                "type": "Forest Fire",
                "time": "2026-12-26T07:00:00+05:45",
                "location": "Chitwan",
                "description": "Fire near the highway.",
            },
            files={"evidence": ("fire.jpg", JPEG_BYTES, "image/jpeg")},
        )
        simulation = client.post("/api/lora/broadcast", json={"message": "Road closed"})

    assert health.status_code == 200
    assert health.json()["email_configured"] is True
    assert health.json()["lora"]["mode"] == "simulation"
    assert camera.status_code == 202
    assert camera.json()["routed_to"] == ["ambulance", "rescue_force"]
    assert camera.json()["ambulances_needed"] == {"minimum": 15, "maximum": 20}
    assert report.status_code == 202
    assert report.json()["routed_to"] == ["ambulance", "rescue_force", "fire_brigade"]
    assert any(event.photos for _, event in email.sent)
    assert simulation.status_code == 200
    assert simulation.json()["mode"] == "simulation"


def test_missing_credentials_and_hardware_never_send_real_alerts(tmp_path):
    app = create_app(
        AlertSettings(
            project_root=tmp_path,
            recipients_file=Path("recipients.json"),
            telegram_bot_token="",
            smtp_username="",
            smtp_app_password="",
            lora_serial_port="",
        ),
        lora_manager=FakeLora(),
    )
    with TestClient(app) as client:
        health = client.get("/api/health")
        email_status = client.get("/api/email/status")
        email_test = client.post("/api/email/test")
        detection = client.post(
            "/api/detect",
            json={"object_class": "flood", "location": "Highway"},
        )

    assert health.json()["email_configured"] is False
    assert health.json()["telegram_configured"] is False
    assert email_status.json()["configured"] is False
    assert email_test.status_code == 503
    assert detection.status_code == 202
    assert detection.json()["routed_to"] == ["ambulance", "rescue_force", "road_authority"]


def test_email_recipient_api_and_test_uses_injected_sender(tmp_path):
    settings = AlertSettings(project_root=tmp_path, recipients_file=Path("recipients.json"))
    email = FakeChannel()
    app = create_app(
        settings,
        telegram_sender=FakeChannel(),
        email_sender=email,
        lora_manager=FakeLora(),
    )
    with TestClient(app) as client:
        status = client.get("/api/email/status")
        added = client.post(
            "/api/email/recipients",
            json={"authority": "ambulance", "email": "team@example.org"},
        )
        listed = client.get("/api/email/recipients")
        tested = client.post(
            "/api/email/recipients/test",
            json={"authority": "ambulance", "email": "team@example.org"},
        )
        test_all = client.post("/api/email/test")
        duplicate = client.post(
            "/api/email/recipients",
            json={"authority": "ambulance", "email": "team@example.org"},
        )
        removed = client.request(
            "DELETE",
            "/api/email/recipients",
            json={"authority": "ambulance", "email": "team@example.org"},
        )

    assert added.status_code == 201
    assert status.status_code == 200
    assert status.json()["configured"] is True
    assert listed.json()["ambulance"] == ["team@example.org"]
    assert tested.status_code == 202
    assert test_all.status_code == 202
    assert email.tested == ["team@example.org"]
    assert email.all_tests == 1
    assert duplicate.status_code == 409
    assert removed.status_code == 200


def test_lora_api_simulation_controls_and_both_pages(tmp_path):
    app = create_app(
        AlertSettings(project_root=tmp_path, recipients_file=Path("recipients.json")),
        telegram_sender=FakeChannel(),
        email_sender=FakeChannel(),
        lora_manager=FakeLora(),
    )
    with TestClient(app) as client:
        status = client.get("/api/lora/status")
        settings = client.get("/api/lora/settings")
        saved = client.post("/api/lora/settings", json={"port": "", "baud_rate": 9600})
        tested = client.post("/api/lora/test")
        broadcast = client.post("/api/lora/broadcast", json={"message": "Road closed"})
        log = client.get("/api/lora/messages")
        siren = client.post("/api/lora/receiver/siren-test")
        receiver = client.get("/api/lora/receiver/messages")
        cleared = client.delete("/api/lora/receiver/messages")
        speaker = client.post("/api/hardware/speaker", json={"command": "on"})
        light = client.post("/api/hardware/flashlight", json={"command": "off"})
        invalid = client.post("/api/lora/settings", json={"port": "COM1", "baud_rate": 115200})

    assert status.json()["mode"] == "simulation"
    assert settings.json()["baud_rate"] == 9600
    assert saved.json()["mode"] == "simulation"
    assert tested.json()["mode"] == "simulation"
    assert broadcast.json()["message"] == "[Sajag-LORA] Road closed"
    assert log.json()[0]["mode"] == "simulation"
    assert siren.json()["mode"] == "simulation"
    assert receiver.json() == []
    assert cleared.json() == {"cleared": 0}
    assert speaker.json()["mode"] == "simulation"
    assert light.json()["mode"] == "simulation"
    assert invalid.status_code == 422


def test_lora_serial_reconnects_and_reads_receiver_telemetry():
    class FakeSerial:
        def __init__(self, should_fail: bool = False) -> None:
            self.is_open = True
            self.should_fail = should_fail
            self.lines = [b"RECEIVER|-97|8.5|[Sajag-LORA] landslide\n"]
            self.writes: list[bytes] = []

        def readline(self):
            if self.should_fail:
                self.should_fail = False
                raise OSError("unplugged")
            if self.lines:
                return self.lines.pop(0)
            time.sleep(0.005)
            return b""

        def write(self, data: bytes):
            self.writes.append(data)
            return len(data)

        def flush(self):
            return None

        def close(self):
            self.is_open = False

    opened: list[FakeSerial] = []

    def serial_factory(port: str, baud_rate: int):
        instance = FakeSerial(should_fail=not opened)
        opened.append(instance)
        return instance

    manager = LoraSerialManager(
        port="TEST_PORT",
        serial_factory=serial_factory,
        reconnect_seconds=0.01,
    )
    manager.start()
    deadline = time.monotonic() + 2
    try:
        while time.monotonic() < deadline and (len(opened) < 2 or not manager.receiver_messages()):
            time.sleep(0.01)
        messages = manager.receiver_messages()
        assert len(opened) >= 2
        assert manager.status()["connected"] is True
        assert messages[0]["rssi"] == -97
        assert messages[0]["snr"] == 8.5
    finally:
        manager.stop()


def test_email_sender_builds_incident_photo_with_mock_smtp(tmp_path):
    sent_messages = []

    class FakeSMTP:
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
            sent_messages.append(message)

    settings = AlertSettings(
        smtp_username="alerts@example.org",
        smtp_app_password="mock-password",
    )
    recipients = RecipientStore(tmp_path / "recipients.json")
    recipients.add("ambulance", "dispatch@example.org")
    sender = EmailSender(settings, recipients, smtp_factory=FakeSMTP)
    event = AlertEvent(
        source="camera",
        incident_type="car_accident",
        location="Highway",
        occurred_at=datetime.now(timezone.utc),
        confidence=0.8,
        photos=(PhotoAttachment("scene.jpg", "image/jpeg", JPEG_BYTES),),
    )

    sender.send_to_authority("ambulance", event)

    assert len(sent_messages) == 1
    assert sent_messages[0]["To"] == "dispatch@example.org"
    assert "Confidence: 80%" in sent_messages[0].get_body().get_content()
    attachment = list(sent_messages[0].iter_attachments())[0]
    assert attachment.get_filename() == "scene.jpg"
    assert attachment.get_content() == JPEG_BYTES


def test_telegram_retries_without_network():
    class FakeResponse:
        def json(self):
            return {"ok": True}

        def raise_for_status(self):
            return None

    class FakeClient:
        attempts = 0
        requests = []

        def __init__(self, timeout: float) -> None:
            self.timeout = timeout

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, *args, **kwargs):
            type(self).attempts += 1
            type(self).requests.append((args, kwargs))
            if type(self).attempts < 3:
                raise httpx.ConnectError("mock network failure")
            return FakeResponse()

    settings = AlertSettings(
        telegram_bot_token="fake-token",
        telegram_ambulance_chat_id="fake-chat",
    )
    sender = TelegramSender(settings, client_factory=FakeClient)
    event = AlertEvent(
        "camera",
        "flood",
        "Highway",
        datetime.now(timezone.utc),
        confidence=0.75,
        photos=(PhotoAttachment("flood.jpg", "image/jpeg", JPEG_BYTES),),
    )

    sender.send_to_authority("ambulance", event)

    assert FakeClient.attempts == 3
    url, request = FakeClient.requests[-1]
    assert url[0].endswith("/sendPhoto")
    assert request["files"]["photo"][1] == JPEG_BYTES
    assert request["data"]["caption"].startswith("Sajag incident: flood")
