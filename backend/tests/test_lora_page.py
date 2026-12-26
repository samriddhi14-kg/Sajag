from pathlib import Path

from fastapi.testclient import TestClient

from backend.hardware_alerts.app import create_app
from backend.hardware_alerts.config import AlertSettings


def test_lora_page_and_browser_serial_script_are_served(tmp_path):
    app = create_app(AlertSettings(project_root=tmp_path, recipients_file=Path("recipients.json")))

    with TestClient(app) as client:
        page = client.get("/alerts/lora")
        script = client.get("/alerts/assets/lora.js")

    assert page.status_code == 200
    assert "LoRa alert console" in page.text
    assert "Connect receiver with Web Serial" in page.text
    assert script.status_code == 200
    assert "navigator.serial" in script.text
