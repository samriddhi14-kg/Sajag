from pathlib import Path

from fastapi.testclient import TestClient

from backend.hardware_alerts.app import create_app
from backend.hardware_alerts.config import AlertSettings


def test_email_page_and_shared_assets_are_served(tmp_path):
    app = create_app(AlertSettings(project_root=tmp_path, recipients_file=Path("recipients.json")))

    with TestClient(app) as client:
        page = client.get("/alerts/email")
        stylesheet = client.get("/alerts/assets/alerts.css")
        script = client.get("/alerts/assets/email.js")

    assert page.status_code == 200
    assert "Alert email recipients" in page.text
    assert stylesheet.status_code == 200
    assert "recipient-form" in stylesheet.text
    assert script.status_code == 200
    assert "createRecipientRow" in script.text
