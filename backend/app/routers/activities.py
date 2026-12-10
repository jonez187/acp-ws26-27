"""Endpunkte für Laufaktivitäten (US-02, US-03, US-07)."""

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.activity_detail import build_detail
from app.activity_import.service import import_upload
from app.activity_import.types import clean_name
from app.coach.training import History, Intervals, classify_runs
from app.database import SessionDep
from app.models import (
    PROFILE_ID,
    Activity,
    ActivityDetailsRecord,
    AiExplanation,
    PlannedWorkout,
    Profile,
)
from app.schemas import (
    ActivityData,
    ActivityDetailData,
    ActivityUpdate,
    ImportResult,
    IntervalsData,
)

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


@router.get("/{activity_id}")
def read_activity(activity_id: int, session: SessionDep) -> ActivityDetailData:
    """Ein Lauf mit Verläufen, Splits und Abschnitten (US-07)."""
    activity = session.get(Activity, activity_id)
    if activity is None:
        raise HTTPException(404, "Diesen Lauf gibt es nicht.")
    record = session.get(ActivityDetailsRecord, activity_id)
    detail = build_detail(record.data if record else None)

    # Eingeordnet wie auf "Heute", vom Tag danach aus gesehen.
    profile = session.get(Profile, PROFILE_ID)
    planned = {
        stored.day: Intervals(stored.count, stored.work_s, stored.rest_s)
        for stored in session.scalars(select(PlannedWorkout))
    }
    runs = classify_runs(
        session.scalars(select(Activity)).all(), profile.max_hr if profile else None, None, planned
    )
    run = next(run for run in runs if run.id == activity_id)
    earlier = [other for other in runs if other.day <= run.day]
    history = History(run.day + timedelta(days=1), earlier)
    return ActivityDetailData(
        activity=ActivityData.model_validate(activity),
        kind=history.kind(run),
        intervals=IntervalsData.model_validate(run.intervals) if run.intervals else None,
        samples=detail.samples,
        route_size=detail.route_size,
        splits=detail.splits,
        segments=detail.segments,
        pauses=detail.pauses,
        max_hr=detail.max_hr,
        avg_cadence_spm=detail.avg_cadence_spm,
        elevation_gain_m=detail.elevation_gain_m,
        elevation_loss_m=detail.elevation_loss_m,
    )


@router.delete("/{activity_id}", status_code=204)
def delete_activity(activity_id: int, session: SessionDep) -> Response:
    """Löscht einen Lauf samt Messpunkten (US-12). Danach lässt er sich wieder importieren.

    Gespeicherte Erklärungen der KI werden mit gelöscht, sie können Angaben zu dem Lauf
    enthalten. Gebraucht werden sie nur als Zwischenspeicher.
    """
    activity = session.get(Activity, activity_id)
    if activity is None:
        raise HTTPException(404, "Diesen Lauf gibt es nicht.")
    session.execute(
        delete(ActivityDetailsRecord).where(ActivityDetailsRecord.activity_id == activity_id)
    )
    session.execute(delete(AiExplanation))
    session.delete(activity)
    session.commit()
    return Response(status_code=204)


@router.patch("/{activity_id}")
def rename_activity(
    activity_id: int, data: ActivityUpdate, session: SessionDep
) -> ActivityData:
    """Ändert den Namen. Der Name aus der Datei bleibt dabei erhalten."""
    activity = session.get(Activity, activity_id)
    if activity is None:
        raise HTTPException(404, "Diesen Lauf gibt es nicht.")
    activity.custom_name = clean_name(data.title)
    session.commit()
    return ActivityData.model_validate(activity)
