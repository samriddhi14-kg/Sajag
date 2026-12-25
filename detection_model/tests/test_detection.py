from __future__ import annotations

import threading
import time
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from detection_model.app import create_app
from detection_model.cameras import CameraManager, CameraWorker
from detection_model.config import CameraConfig, camera_configs
from detection_model.detection import DetectionService, DetectionSnapshot


class FakeBoxes:
    def __init__(self, names: dict[int, str], class_ids: list[int]) -> None:
        self.cls = class_ids
        self.conf = [0.9] * len(class_ids)
        self.xyxy = [[1, 2, 20, 30] for _ in class_ids]
        self.names = names


class FakeModel:
    def __init__(self, names: dict[int, str], class_ids: list[int]) -> None:
        self.names = names
        self.class_ids = class_ids
        self.calls = 0
        self.active = 0
        self.max_active = 0
        self._active_lock = threading.Lock()

    def predict(self, frame, **kwargs):
        with self._active_lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        time.sleep(0.01)
        self.calls += 1
        with self._active_lock:
            self.active -= 1
        return [type("Result", (), {"boxes": FakeBoxes(self.names, self.class_ids)})()]


def test_missing_detection_model_keeps_detector_optional(tmp_path):
    detector = DetectionService(
        configured_model_path=tmp_path / "missing.pt",
        confidence=0.4,
        warmup=False,
    )

    assert detector.detect(np.zeros((32, 32, 3), dtype=np.uint8)).detections == ()


def test_missing_model_startup_serves_an_offline_mjpeg_frame(tmp_path, monkeypatch):
    monkeypatch.setenv("MODEL_PATH", str(tmp_path / "missing.pt"))
    monkeypatch.setenv(
        "SAJAG_CAMERAS",
        '[{"id":"offline","source":0,"enabled":false}]',
    )
    app = create_app()

    with TestClient(app) as client:
        response = client.get("/cameras/status")
        assert response.status_code == 200
        assert response.json() == [
            {
                "camera_id": "offline",
                "enabled": False,
                "online": False,
                "source": "0",
                "last_frame_at": None,
            }
        ]
        manager = app.state.camera_manager
        chunk = next(manager.camera("offline").frames())
        assert chunk.startswith(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n")
        assert chunk.endswith(b"\r\n")


def test_model_names_warmup_boxes_and_vehicle_counts_are_used():
    hazard_model = FakeModel({0: "car_accident"}, [0])
    vehicle_model = FakeModel(
        {0: "person", 1: "bicycle", 2: "car", 3: "motorcycle", 5: "bus", 7: "truck"},
        [1, 2, 3, 5, 7],
    )
    detector = DetectionService(
        configured_model_path=Path("unused.pt"),
        confidence=0.4,
        model=hazard_model,
        vehicle_model=vehicle_model,
    )

    snapshot = detector.detect(np.zeros((32, 32, 3), dtype=np.uint8))

    assert hazard_model.calls == 2
    assert snapshot.detections[0].name == "car_accident"
    assert snapshot.vehicle_counts == {"bike": 2, "bus": 1, "car": 1, "truck": 1}


def test_predictions_are_serialized_across_threads():
    model = FakeModel({0: "landslide"}, [0])
    detector = DetectionService(
        configured_model_path=Path("unused.pt"),
        confidence=0.4,
        model=model,
        warmup=False,
    )
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    threads = [threading.Thread(target=detector.detect, args=(frame,)) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert model.calls == 8
    assert model.max_active == 1


def test_confirmed_accident_event_includes_vehicle_counts(monkeypatch):
    detector = DetectionService(
        configured_model_path=Path("unused.pt"),
        confidence=0.4,
        model=FakeModel({0: "car_accident"}, [0]),
        warmup=False,
    )
    events = []
    camera = CameraWorker(
        CameraConfig("highway-1", 0, enabled=False),
        detector,
        events.append,
    )
    snapshot = DetectionSnapshot(
        detections=(
            type("Detection", (), {
                "name": "car_accident",
                "confidence": 0.91,
                "xyxy": (1, 2, 20, 30),
            })(),
        ),
        vehicle_counts={"bike": 1, "bus": 0, "car": 2, "truck": 0},
    )
    monkeypatch.setattr("detection_model.cameras.time.monotonic", lambda: 30.0)

    for _ in range(2):
        camera._confirm_detection(snapshot)
    assert events == []

    camera._confirm_detection(snapshot)

    assert len(events) == 1
    assert events[0]["vehicles"]["car"] == 2
    assert events[0]["vehicle_counts_available"] is True
    assert events[0]["classes"] == {"car_accident": 1}


def test_camera_cooldown_delays_repeated_alerts_for_15_seconds(monkeypatch):
    detector = DetectionService(
        configured_model_path=Path("unused.pt"),
        confidence=0.4,
        model=FakeModel({0: "landslide"}, [0]),
        warmup=False,
    )
    events = []
    camera = CameraWorker(CameraConfig("highway-1", 0, enabled=False), detector, events.append)
    snapshot = DetectionSnapshot(
        detections=(
            type("Detection", (), {"name": "landslide", "confidence": 0.9, "xyxy": (1, 2, 3, 4)})(),
        )
    )
    clock = [0.0]
    monkeypatch.setattr("detection_model.cameras.time.monotonic", lambda: clock[0])

    for _ in range(3):
        camera._confirm_detection(snapshot)
    assert len(events) == 1

    clock[0] = 14.99
    for _ in range(3):
        camera._confirm_detection(snapshot)
    assert len(events) == 1

    clock[0] = 15.0
    for _ in range(3):
        camera._confirm_detection(snapshot)
    assert len(events) == 2


def test_camera_configuration_supports_disabled_and_multiple_cameras():
    configs = camera_configs(
        '[{"id":"front","source":0,"enabled":true},'
        '{"id":"remote","source":"rtsp://example/stream","enabled":false}]'
    )

    assert [(item.camera_id, item.source, item.enabled) for item in configs] == [
        ("front", 0, True),
        ("remote", "rtsp://example/stream", False),
    ]


def test_disconnected_camera_stays_available_as_an_offline_stream(monkeypatch):
    detector = DetectionService(
        configured_model_path=Path("unused.pt"),
        confidence=0.4,
        model=FakeModel({0: "landslide"}, [0]),
        warmup=False,
    )

    class DisconnectedCapture:
        def isOpened(self):
            return False

        def release(self):
            return None

    monkeypatch.setattr(
        "detection_model.cameras.cv2.VideoCapture",
        lambda source: DisconnectedCapture(),
    )
    camera = CameraWorker(CameraConfig("disconnected", 0), detector, lambda event: None)
    time.sleep(0.05)

    assert camera.status()["enabled"] is True
    assert camera.status()["online"] is False
    assert b"image/jpeg" in next(camera.frames())

    camera.disable()
    assert camera.status()["enabled"] is False


def test_api_status_events_and_camera_controls():
    detector = DetectionService(
        configured_model_path=Path("unused.pt"),
        confidence=0.4,
        model=FakeModel({0: "landslide"}, [0]),
        warmup=False,
    )
    manager = CameraManager(
        detector,
        configs=[CameraConfig("highway-1", 0, enabled=False)],
    )
    app = create_app(camera_manager=manager)

    with TestClient(app) as client:
        response = client.get("/cameras/status")
        assert response.status_code == 200
        assert response.json()[0]["enabled"] is False
        assert client.get("/video_feed/unknown").status_code == 404
        assert client.get("/live-alerts").json() == []
        manager._dispatch_event(
            {
                "camera_id": "highway-1",
                "occurred_at": "2026-01-01T00:00:00+00:00",
                "classes": {"landslide": 1},
                "detections": [],
            }
        )
        assert client.get("/live-alerts").json()[0]["camera_id"] == "highway-1"
        assert client.post("/cameras/highway-1/enable").json()["enabled"] is True
        assert client.post("/cameras/highway-1/disable").json()["enabled"] is False
