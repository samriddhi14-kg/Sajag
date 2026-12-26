import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from backend.app.config.settings import Settings
from backend.app.main import create_app
from backend.app.services.supabase_service import merge_detections

JPEG_BYTES = b"\xff\xd8\xff\xe0sajag-test"


class FakeSupabaseResponse:
    def __init__(self, data: list[dict[str, Any]]) -> None:
        self.data = data


class FakeSupabaseQuery:
    def __init__(self, client: "FakeSupabaseClient", table: str) -> None:
        self.client = client
        self.table_name = table

    def upsert(self, record: dict[str, Any], on_conflict: str | None = None):
        self.client.upserts.append((self.table_name, record))
        if self.table_name == "detections":
            self.client.records = [item for item in self.client.records if item["id"] != record["id"]]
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


def build_app(tmp_path: Path, supabase_client: Any | None = None):
    settings = Settings(
        project_root=tmp_path,
        database_path=Path("data/sajag.sqlite3"),
        static_dir=Path("static"),
        report_upload_dir=Path("uploads/reports"),
        max_upload_bytes=128,
        supabase_url="",
        supabase_key="",
        log_level="WARNING",
    )
    return create_app(settings, supabase_client)


def send_detection(client: TestClient):
    event = {
        "device_id": "highway-camera-1",
        "object_class": "landslide",
        "confidence": 0.92,
        "metadata": {"road": "Prithvi Highway"},
    }
    return client.post(
        "/api/detect",
        data={"event": json.dumps(event)},
        files={"image": ("road.jpg", JPEG_BYTES, "image/jpeg")},
    )


def test_detection_is_saved_locally_synced_and_image_is_served(tmp_path):
    supabase = FakeSupabaseClient()
    app = build_app(tmp_path, supabase)

    with TestClient(app) as client:
        response = send_detection(client)
        record = response.json()
        image = client.get(f"/api/detections/{record['id']}/image")
        detections = client.get("/api/detections?limit=1")

    assert response.status_code == 201
    assert record["image_path"] == f"detections/{record['id']}.jpg"
    assert image.status_code == 200
    assert image.content == JPEG_BYTES
    assert detections.json() == [record]
    assert len(supabase.upserts) == 1


def test_invalid_detection_image_is_rejected_without_saving_event(tmp_path):
    app = build_app(tmp_path)
    event = {
        "device_id": "camera-1",
        "object_class": "flood",
        "confidence": 0.75,
        "metadata": {},
    }

    with TestClient(app) as client:
        invalid = client.post(
            "/api/detect",
            data={"event": json.dumps(event)},
            files={"image": ("image.exe", b"MZnot-an-image", "application/octet-stream")},
        )
        records = client.get("/api/detections")

    assert invalid.status_code == 415
    assert records.json() == []


def test_detection_merge_deduplicates_and_orders_across_timezones():
    local = [{"id": "shared", "created_at": "2026-12-25T10:00:00+05:45", "object_class": "local"}]
    remote = [
        {"id": "shared", "created_at": "2026-12-25T04:15:00Z", "object_class": "remote"},
        {"id": "newer", "created_at": "2026-12-25T04:16:00Z"},
        {"id": "older", "created_at": "2026-12-25T04:00:00Z"},
    ]

    result = merge_detections(local, remote, limit=2)

    assert [item["id"] for item in result] == ["newer", "shared"]
    assert result[1]["object_class"] == "local"
