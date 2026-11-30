"""Endpunkte für Laufaktivitäten (US-02, US-03)."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.activity_import.service import import_upload
from app.database import SessionDep
from app.models import Activity
from app.schemas import ActivityData, ImportResult

router = APIRouter(prefix="/api/activities", tags=["activities"])

MAX_UPLOAD_BYTES = 200 * 1024 * 1024


@router.post("/import")
async def import_activity_file(
    request: Request, filename: Annotated[str, Query(min_length=1, max_length=255)]
) -> list[ImportResult]:
    """Importiert eine Datei, die als Rohdaten im Body gesendet wird.

    Die Datei wird nur im Arbeitsspeicher verarbeitet und nicht gespeichert, die
    ausgelesenen Werte und Messpunkte schon.
    """
    # Diesen Typ dürfen fremde Webseiten nicht ohne Erlaubnis senden. Dadurch
    # kann keine andere Seite im Browser unbemerkt Dateien importieren.
    if request.headers.get("content-type") != "application/octet-stream":
        raise HTTPException(415, "Erwartet wird application/octet-stream.")

    content = bytearray()
    async for chunk in request.stream():
        content += chunk
        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "Die Datei ist zu groß.")

    def run_import() -> list[ImportResult]:
        with Session(request.app.state.engine) as session:
            return import_upload(session, filename, bytes(content))

    # Das Auslesen dauert, andere Anfragen sollen währenddessen weiterlaufen.
    return await run_in_threadpool(run_import)


@router.get("")
def read_activities(session: SessionDep) -> list[ActivityData]:
    """Alle gespeicherten Läufe, die neuesten zuerst."""
    activities = session.scalars(select(Activity).order_by(Activity.start_time.desc()))
    return [ActivityData.model_validate(activity) for activity in activities]
