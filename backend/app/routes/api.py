from __future__ import annotations

from contextlib import closing

from fastapi import APIRouter, Request

router = APIRouter(prefix="/api")


@router.get("/health")
def health(request: Request) -> dict[str, object]:
    services = request.app.state.services
    with closing(services.database.connect()) as connection:
        connection.execute("SELECT 1")
    return {
        "status": "ok",
        "database": "connected",
        "supabase": bool(services.settings.supabase_url and services.settings.supabase_key),
    }
