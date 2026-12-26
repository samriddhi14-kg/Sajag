# Sajag backend

FastAPI and SQLite foundation for Sajag. Supabase settings are optional, and the
backend starts without connected cameras or hardware.

## Start

```powershell
python -m pip install -r backend\requirements.txt
node start-backend.js
```

The API listens on `http://localhost:8000`. API routes use the `/api` prefix,
and static files are served from `/static`. Copy `backend\.env.example` to the
repository root as `.env` to customize settings.

## Health check

`GET /api/health` checks the local SQLite connection and reports whether
Supabase credentials are configured.

## Camera detections

- `POST /api/detect` stores an event and its JPEG, PNG, or WebP image in SQLite
  and local storage before attempting background Supabase synchronization.
- `GET /api/detections?limit=50` merges available local and Supabase records,
  removes duplicate IDs and sorts newest first. The limit is 1 to 200.
- `GET /api/detections/{id}/image` serves the saved image.

Supabase is optional. If it is unavailable, detections remain available from
local SQLite.
