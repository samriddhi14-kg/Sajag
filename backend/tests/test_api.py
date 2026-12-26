from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from backend.app.config.settings import Settings
from backend.app.main import create_app
from backend.app.services.supabase_service import merge_detections

JPEG_BYTES = b"\xff\xd8\xff\xe0sajag-test"


class FakeSupabaseResponse:
    def __init__(self, data: list[dict[str, Any]] | None = None) -> None:
        self.data = data or []


class FakeSupabaseQuery:
    def __init__(self, client: "FakeSupabaseClient", table: str) -> None:
        self.client = client
        self.table_name = table

    def upsert(self, record: dict[str, Any], on_conflict: str | None = None):
        self.client.upserts.append((self.table_name, record))
        if self.table_name == "detections":
            self.client.records = [
                current for current in self.client.records if current["id"] != record["id"]
            ]
            self.client.records.append(record)
        return self

    def select(self, columns: str):
        return self

    def order(self, column: str, desc: bool = False):
        return self

    def limit(self, value: int):
        return self

    def execute(self):
        return FakeSupabaseResponse(list(self.client.records))


class FakeSupabaseClient:
    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []
        self.upserts: list[tuple[str, dict[str, Any]]] = []

    def table(self, table_name: str):
        return FakeSupabaseQuery(self, table_name)


def build_app(
    tmp_path: Path,
    *,
    supabase_client: Any | None = None,
    report_callback=None,
):
    settings = Settings(
        project_root=tmp_path,
        database_path=Path("data/sajag.sqlite3"),
        static_dir=Path("static"),
        report_upload_dir=Path("uploads/reports"),
        supabase_url="",
        supabase_key="",
        max_upload_bytes=128,
        max_report_files=2,
        frontend_origin="http://localhost:3000",
        log_level="WARNING",
    )
    return create_app(settings, supabase_client, report_callback)


def send_detection(client: TestClient, *, object_class: str = "landslide"):
    event = {
        "device_id": "highway-camera-1",
        "object_class": object_class,
        "confidence": 0.92,
        "metadata": {"road": "Prithvi Highway"},
    }
    return client.post(
        "/api/detect",
        data={"event": json.dumps(event)},
        files={"image": ("../../road.jpg", JPEG_BYTES, "image/jpeg")},
    )


def test_health_and_frontend_cors_work_without_supabase(tmp_path):
    app = build_app(tmp_path)

    with TestClient(app) as client:
        response = client.get("/api/health", headers={"Origin": "http://localhost:3000"})

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "connected", "supabase": False}
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_detection_is_saved_before_background_sync_and_image_is_served(tmp_path):
    supabase = FakeSupabaseClient()
    app = build_app(tmp_path, supabase_client=supabase)

    with TestClient(app) as client:
        response = send_detection(client)
        assert response.status_code == 201
        record = response.json()
        assert record["image_path"] == f"detections/{record['id']}.jpg"

        image = client.get(f"/api/detections/{record['id']}/image")
        detections = client.get("/api/detections?limit=1")

    assert image.status_code == 200
    assert image.content == JPEG_BYTES
    assert detections.json() == [record]
    assert len(supabase.upserts) == 1
    assert supabase.upserts[0][0] == "detections"
    stored_images = list((tmp_path / "static" / "detections").iterdir())
    assert [path.name for path in stored_images] == [f"{record['id']}.jpg"]


def test_detection_requires_an_image_and_rejects_invalid_uploads(tmp_path):
    app = build_app(tmp_path)
    event = {
        "device_id": "camera-1",
        "object_class": "flood",
        "confidence": 0.75,
        "metadata": {},
    }
    with TestClient(app) as client:
        missing = client.post("/api/detect", json=event)
        invalid = client.post(
            "/api/detect",
            data={"event": json.dumps(event)},
            files={"image": ("image.exe", b"MZnot-an-image", "application/octet-stream")},
        )
        records = client.get("/api/detections")

    assert missing.status_code == 422
    assert invalid.status_code == 415
    assert records.json() == []


def test_merged_detections_deduplicate_and_sort_timestamps_across_timezones():
    local = [
        {
            "id": "shared",
            "created_at": "2026-12-25T10:00:00+05:45",
            "object_class": "local-copy",
        }
    ]
    remote = [
        {
            "id": "shared",
            "created_at": "2026-12-25T04:15:00Z",
            "object_class": "remote-copy",
        },
        {"id": "newer", "created_at": "2026-12-25T04:16:00Z"},
        {"id": "older", "created_at": "2026-12-25T04:00:00Z"},
    ]

    result = merge_detections(local, remote, limit=2)

    assert [item["id"] for item in result] == ["newer", "shared"]
    assert result[1]["object_class"] == "local-copy"


def test_dashboard_analytics_and_notifications_return_offline_data(tmp_path):
    app = build_app(tmp_path)

    with TestClient(app) as client:
        send_detection(client)
        notification = app.state.services.database.create_notification(
            "incident",
            "Landslide reported",
            {"device_id": "highway-camera-1"},
        )
        summary = client.get("/api/dashboard/summary").json()
        analytics = client.get("/api/analytics").json()
        notifications = client.get("/api/notifications").json()

    assert summary["detections_today"] == 1
    assert analytics[0]["detection_count"] == 1
    assert notification["id"] == notifications[0]["id"]


def test_speaker_and_light_controls_are_recorded_without_hardware(tmp_path):
    app = build_app(tmp_path)

    with TestClient(app) as client:
        speaker = client.post(
            "/api/speakers/control",
            json={"speaker_id": "station-1", "command": "on", "message": "Stay safe"},
        )
        speakers = client.get("/api/speakers")
        light = client.post("/api/lights/control", json={"light_id": "bridge-1", "command": "OFF"})
        invalid = client.post("/api/lights/control", json={"command": "BLINK"})

    assert speaker.status_code == 202
    assert speaker.json()["result"] == "queued_offline"
    assert speakers.json()[0]["id"] == "station-1"
    assert speakers.json()[0]["is_active"] is True
    assert light.status_code == 202
    assert invalid.status_code == 422


def test_citizen_report_has_unique_safe_evidence_paths_and_background_callback(tmp_path):
    callbacks: list[dict[str, Any]] = []
    app = build_app(tmp_path, report_callback=callbacks.append)
    fields = {
        "type": "Road obstruction",
        "time": "2026-12-25T10:00:00+05:45",
        "location": "Naubise, Prithvi Highway",
        "description": "A fallen tree is blocking one lane.",
    }
    uploads = [
        ("evidence", ("../../road photo.jpg", JPEG_BYTES, "image/jpeg")),
        ("evidence", ("../../road photo.jpg", JPEG_BYTES, "image/jpeg")),
    ]

    with TestClient(app) as client:
        first = client.post("/api/reports/submit", data=fields, files=uploads)
        second = client.post(
            "/api/reports/submit",
            data=fields,
            files={"files": ("road.jpg", JPEG_BYTES, "image/jpeg")},
        )

    assert first.status_code == 201
    first_report = first.json()
    report_id = first_report["report_id"]
    assert first_report["occurred_at"] == "2026-12-25T04:15:00+00:00"
    assert first_report["evidence"] == [
        f"{report_id}/01-road-photo.jpg",
        f"{report_id}/02-road-photo.jpg",
    ]
    report_dir = tmp_path / "uploads" / "reports" / report_id
    assert sorted(path.name for path in report_dir.iterdir()) == [
        "01-road-photo.jpg",
        "02-road-photo.jpg",
    ]
    assert second.status_code == 201
    assert second.json()["report_id"] != report_id
    assert len(callbacks) == 2


def test_citizen_report_rejects_large_evidence_and_requires_report_fields(tmp_path):
    app = build_app(tmp_path)
    with TestClient(app) as client:
        oversized = client.post(
            "/api/reports/submit",
            data={
                "type": "Flooding",
                "time": "2026-12-25T10:00:00Z",
                "location": "Bagmati",
                "description": "Water across the road.",
            },
            files={"files": ("flood.jpg", JPEG_BYTES + b"x" * 256, "image/jpeg")},
        )
        invalid = client.post("/api/reports/submit", data={"type": "Flooding"})

    assert oversized.status_code == 413
    assert invalid.status_code == 422


def test_report_callback_failures_do_not_change_a_saved_report(tmp_path, caplog):
    def broken_callback(report):
        raise RuntimeError("callback unavailable")

    app = build_app(tmp_path, report_callback=broken_callback)
    with TestClient(app) as client:
        response = client.post(
            "/api/reports/submit",
            data={
                "type": "Flooding",
                "time": datetime(2026, 12, 25, tzinfo=timezone.utc).isoformat(),
                "location": "Kathmandu",
                "description": "Road flooded.",
            },
        )

    assert response.status_code == 201
    assert "Citizen report callback failed" in caplog.text
