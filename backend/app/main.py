"""Einstiegspunkt der FastAPI-Anwendung.

Start (aus dem Ordner backend/, virtuelle Umgebung aktiv):
    uvicorn app.main:app --reload --env-file .env

Ohne die Datei .env läuft die App ohne KI.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request

from app.activity_import.backfill import fill_missing_values
from app.ai_client import ChatClient, client_from_env
from app.config import get_db_path
from app.database import check_db, create_db_engine, init_db
from app.garmin_client import GarminClient, PersonalApiClient
from app.routers import activities, ai, data, garmin, plan, profile, progress, today


def create_app(
    db_path: Path | None = None,
    ai_client: ChatClient | None = None,
    garmin_client: GarminClient | None = None,
) -> FastAPI:
    """ai_client: ohne Angabe aus den Umgebungsvariablen, siehe app/ai_client.py.

    garmin_client: ohne Angabe die echte Personal API von Garmin, in Tests ein Nachbau.
    """
    resolved_db_path = db_path or get_db_path()
    resolved_ai_client = ai_client or client_from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_db_engine(resolved_db_path)
        init_db(engine, resolved_db_path)
        fill_missing_values(engine)
        app.state.engine = engine
        app.state.ai_client = resolved_ai_client
        app.state.garmin_client = garmin_client or PersonalApiClient()
        # Der Schlüssel für Geheimnisse entsteht erst, wenn Garmin verbunden wird.
        app.state.db_path = resolved_db_path
        yield
        engine.dispose()

    app = FastAPI(title="AI Running Coach API", lifespan=lifespan)
    app.include_router(profile.router)
    app.include_router(activities.router)
    app.include_router(progress.router)
    app.include_router(today.router)
    app.include_router(plan.router)
    app.include_router(ai.router)
    app.include_router(data.router)
    app.include_router(garmin.router)

    @app.get("/api/health")
    def health(request: Request) -> dict[str, str]:
        """Test-Endpunkt: prüft, ob Backend und Datenbank erreichbar sind."""
        db_ok = check_db(request.app.state.engine)
        return {"status": "ok", "database": "ok" if db_ok else "error"}

    return app


app = create_app()
