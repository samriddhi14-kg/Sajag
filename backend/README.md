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
