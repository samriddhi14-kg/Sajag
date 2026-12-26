from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.config.settings import Settings
from backend.app.main import create_app


def test_health_checks_sqlite_and_allows_frontend_origin(tmp_path):
    settings = Settings(
        project_root=tmp_path,
        database_path=Path("data/sajag.sqlite3"),
        static_dir=Path("static"),
        supabase_url="",
        supabase_key="",
        frontend_origin="http://localhost:3000",
        log_level="WARNING",
    )
    app = create_app(settings)

    with TestClient(app) as client:
        response = client.get("/api/health", headers={"Origin": "http://localhost:3000"})

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "database": "connected",
        "supabase": False,
    }
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
