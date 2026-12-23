"""Verbindung zu Garmin Connect und Abruf der Läufe (US-20).

Der Schlüssel wird nur verschlüsselt gespeichert und nie zurückgegeben, siehe app/secret_box.py.
"""

import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Annotated, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.activity_import.archive import unpack
from app.activity_import.fit import read_watch_zones
from app.activity_import.service import has_run_at, import_upload
from app.coach.zones import is_valid
from app.clock import get_now
from app.database import SessionDep
from app.garmin_client import GarminClient, GarminError, KeyRejected
from app.models import PROFILE_ID, Activity, GarminConnection, GarminFetched, Profile
from app.routers.profile import profile_view
from app.schemas import (
    GarminData,
    GarminKeyUpdate,
    GarminPlan,
    GarminPlannedRun,
    GarminRunData,
    ImportResult,
    ProfileView,
)
from app.secret_box import SecretBox, load_secret_box

router = APIRouter(prefix="/api/garmin", tags=["garmin"])
T = TypeVar("T")
logger = logging.getLogger(__name__)

SOURCE_NAME = "Garmin Connect"

CONNECTION_ID = 1
# Garmins Schlüssel sind deutlich kürzer. Längeres ist sicher kein Schlüssel.
MAX_KEY_LENGTH = 500
# Beim ersten Abruf: Läufe dieser Zeit.
WINDOW = timedelta(days=90)
# Uhren laden Läufe manchmal erst später hoch. Deshalb wird etwas weiter zurückgeschaut.
# Läufe, die schon da sind, erkennt die App an der Startzeit, sie kommen nicht doppelt.
OVERLAP = timedelta(days=7)
# Garmins Token gilt 24 Stunden. Für einen Abruf wird er kurz im Speicher behalten.
TOKEN_REUSE = timedelta(hours=1)
# Pulszonen: Gesucht wird in den neuesten Läufen dieser Zeit, höchstens in so vielen.
ZONES_WINDOW = timedelta(days=60)
ZONES_TRIES = 3


def get_garmin_client(request: Request) -> GarminClient:
    return request.app.state.garmin_client


def get_secret_box(request: Request) -> SecretBox:
    return load_secret_box(request.app.state.db_path)


GarminClientDep = Annotated[GarminClient, Depends(get_garmin_client)]
SecretBoxDep = Annotated[SecretBox, Depends(get_secret_box)]
NowDep = Annotated[datetime, Depends(get_now)]


@router.get("")
def read_garmin(session: SessionDep) -> GarminData:
    return _data(session)


@router.put("")
def connect_garmin(
    update: GarminKeyUpdate,
    session: SessionDep,
    client: GarminClientDep,
    box: SecretBoxDep,
    now: NowDep,
) -> GarminData:
    """Prüft den Schlüssel bei Garmin und speichert ihn verschlüsselt.

    Fehler nennen nur den Grund, nie den Schlüssel. Deshalb wird er hier geprüft und nicht
    über das Schema, dessen Fehlermeldungen die Eingabe enthalten würden.
    """
    api_key = update.api_key.get_secret_value().strip()
    if not api_key or len(api_key) > MAX_KEY_LENGTH or any(c.isspace() for c in api_key):
        raise HTTPException(status_code=400, detail="invalid")
    try:
        client.get_token(api_key)
    except KeyRejected as error:
        # Nur der Grund, z. B. "HTTP 401". Der Schlüssel steht nie in der Meldung.
        logger.warning("Garmin lehnt den Schlüssel ab: %s", error)
        raise HTTPException(status_code=400, detail="rejected") from None
    except GarminError as error:
        logger.warning("Garmin nicht erreichbar: %s", error)
        raise HTTPException(status_code=502, detail="unavailable") from None

    connection = session.get(GarminConnection, CONNECTION_ID)
    if connection is None:
        connection = GarminConnection(id=CONNECTION_ID)
        session.add(connection)
    connection.sealed_key = box.seal(api_key)
    connection.connected_at = now
    # Die Laufzeit kennt nur Garmin. Gewählt wurde sie beim Erstellen des Schlüssels.
    connection.key_expires_at = now + timedelta(days=update.valid_days)
    session.commit()
    return _data(session)


@router.delete("", status_code=204)
def disconnect_garmin(session: SessionDep) -> Response:
    """Löscht den Schlüssel. Abgerufene Läufe bleiben."""
    connection = session.get(GarminConnection, CONNECTION_ID)
    if connection is not None:
        session.delete(connection)
        session.commit()
    return Response(status_code=204)


def _require_json(request: Request) -> None:
    """POST mit JSON dürfen fremde Webseiten nicht ohne Erlaubnis senden. Die Seite schickt
    deshalb einen leeren JSON-Body."""
    if request.headers.get("content-type") != "application/json":
        raise HTTPException(415, "Erwartet wird application/json.")


async def _in_thread(request: Request, work: Callable[[Session], T]) -> T:
    """Abruf und Import dauern, andere Anfragen sollen währenddessen weiterlaufen."""

    def run() -> T:
        with Session(request.app.state.engine) as session:
            return work(session)

    return await run_in_threadpool(run)


@router.post("/fetch")
async def plan_fetch(request: Request, client: GarminClientDep, now: NowDep) -> GarminPlan:
    """Sucht neue Läufe bei Garmin. Geholt werden sie danach einzeln, damit die Seite den
    Fortschritt zeigen kann."""
    _require_json(request)
    box = load_secret_box(request.app.state.db_path)
    return await _in_thread(request, lambda session: _plan(request, session, client, box, now))


@router.post("/fetch/done")
def finish_fetch(request: Request, session: SessionDep, now: NowDep) -> GarminData:
    """Alle Läufe sind geholt. Erst dann zählt der Abruf als vollständig."""
    _require_json(request)
    connection = session.get(GarminConnection, CONNECTION_ID)
    if connection is None:
        raise HTTPException(status_code=409, detail="not_connected")
    connection.last_fetch_at = now
    session.commit()
    return _data(session)


@router.post("/fetch/{activity_id}")
async def fetch_run(
    activity_id: int, request: Request, client: GarminClientDep
) -> GarminRunData:
    """Holt einen Lauf von Garmin und importiert ihn wie eine hochgeladene Datei."""
    _require_json(request)
    if activity_id <= 0:
        raise HTTPException(status_code=404)
    box = load_secret_box(request.app.state.db_path)
    return await _in_thread(
        request, lambda session: _fetch_run(request, session, client, box, activity_id)
    )


@router.post("/zones")
async def take_zones(request: Request, client: GarminClientDep, now: NowDep) -> ProfileView:
    """Übernimmt die Pulszonen und den maximalen Puls von der Uhr (US-22).

    Nur auf Knopfdruck, damit selbst eingetragene Zonen beim Abruf nicht überschrieben werden.
    Garmin liefert die Zonen nicht direkt, sie stehen aber in jeder FIT-Datei eines Laufs.
    """
    _require_json(request)
    box = load_secret_box(request.app.state.db_path)
    return await _in_thread(request, lambda session: _take_zones(request, session, client, box, now))


def _take_zones(
    request: Request, session: Session, client: GarminClient, box: SecretBox, now: datetime
) -> ProfileView:
    profile = session.get(Profile, PROFILE_ID)
    if profile is None:
        raise HTTPException(status_code=409, detail="no_profile")
    token = _token(request, session, client, box)
    with _garmin_errors(request):
        found = client.list_activities(
            token, (now - ZONES_WINDOW).date(), now.date() + timedelta(days=1)
        )
        runs = sorted(
            (activity for activity in found if activity.is_run),
            key=lambda activity: activity.start_time,
            reverse=True,
        )
        for activity in runs[:ZONES_TRIES]:
            zones = _zones_in(activity.activity_id, client.download(token, activity.activity_id))
            if zones is not None:
                break
        else:
            raise HTTPException(status_code=404, detail="no_zones")
    upper, max_hr = zones
    profile.hr_zones = upper
    profile.hr_zones_source = "garmin"
    profile.hr_zones_synced_at = now
    if 120 <= max_hr <= 230:
        profile.max_hr = max_hr
    session.commit()
    return profile_view(session, profile, now)


def _zones_in(activity_id: int, content: bytes) -> tuple[list[int], int] | None:
    suffix = ".zip" if content.startswith(b"PK") else ".fit"
    for file in unpack(f"garmin-{activity_id}{suffix}", content):
        if file.error is None and file.name.lower().endswith(".fit"):
            zones = read_watch_zones(file.content)
            if zones is not None and is_valid(zones[0], zones[1]):
                return zones
    return None


def _token(request: Request, session: Session, client: GarminClient, box: SecretBox) -> str:
    """Token für Garmin, für kurze Zeit wiederverwendet. Wirft HTTPException."""
    connection = session.get(GarminConnection, CONNECTION_ID)
    if connection is None:
        raise HTTPException(status_code=409, detail="not_connected")
    cached = getattr(request.app.state, "garmin_token", None)
    now = datetime.now(timezone.utc)
    if cached and cached[0] == connection.sealed_key and now - cached[2] < TOKEN_REUSE:
        return cached[1]
    api_key = box.open(connection.sealed_key)
    if api_key is None:
        # Z. B. wenn secret.key gelöscht wurde. Dann hilft nur neu verbinden.
        raise HTTPException(status_code=409, detail="key_unreadable")
    with _garmin_errors():
        token = client.get_token(api_key)
    request.app.state.garmin_token = (connection.sealed_key, token, now)
    return token


@contextmanager
def _garmin_errors(request: Request | None = None) -> Iterator[None]:
    """Übersetzt Fehler von Garmin in Antworten. Ins Log kommt nur der Grund."""
    try:
        yield
    except KeyRejected as error:
        logger.warning("Garmin lehnt den Schlüssel ab: %s", error)
        if request is not None:
            # Der gemerkte Token gilt nicht mehr.
            request.app.state.garmin_token = None
        raise HTTPException(status_code=400, detail="rejected") from None
    except GarminError as error:
        logger.warning("Garmin nicht erreichbar: %s", error)
        raise HTTPException(status_code=502, detail="unavailable") from None


def _plan(
    request: Request, session: Session, client: GarminClient, box: SecretBox, now: datetime
) -> GarminPlan:
    token = _token(request, session, client, box)
    connection = session.get(GarminConnection, CONNECTION_ID)
    assert connection is not None
    # Immer die letzten 90 Tage, damit gelöschte Läufe wiederkommen. Lag der letzte Abruf
    # länger zurück, ab dort.
    since = now - WINDOW
    if connection.last_fetch_at is not None:
        since = min(since, connection.last_fetch_at - OVERLAP)
    with _garmin_errors(request):
        # Ein Tag mehr: Garmin rechnet in Ortszeit, die schon einen Tag weiter sein kann.
        found = client.list_activities(token, since.date(), now.date() + timedelta(days=1))

    # Nicht noch einmal laden: Läufe, die schon da sind (auch per Datei importiert), und
    # Aktivitäten, aus denen beim letzten Mal kein Lauf wurde.
    no_run = set(session.scalars(select(GarminFetched.activity_id)))
    new_runs = sorted(
        (
            activity
            for activity in found
            if activity.is_run
            and activity.activity_id not in no_run
            and not has_run_at(session, activity.start_time)
        ),
        key=lambda activity: activity.start_time,
    )
    return GarminPlan(
        runs=[
            GarminPlannedRun(activity_id=activity.activity_id, start_time=activity.start_time)
            for activity in new_runs
        ]
    )


def _fetch_run(
    request: Request, session: Session, client: GarminClient, box: SecretBox, activity_id: int
) -> GarminRunData:
    token = _token(request, session, client, box)
    with _garmin_errors(request):
        content = client.download(token, activity_id)
    # Meist ein ZIP mit der FIT-Datei, manchmal die FIT-Datei selbst.
    suffix = ".zip" if content.startswith(b"PK") else ".fit"
    results = import_upload(session, f"garmin-{activity_id}{suffix}", content)
    for result in results:
        _name_after_garmin(session, result)
    if not any(result.activity_ids for result in results) and not session.get(
        GarminFetched, activity_id
    ):
        session.add(GarminFetched(activity_id=activity_id))
    session.commit()
    return GarminRunData(results=results)


def _name_after_garmin(session: Session, result: ImportResult) -> None:
    """Zeigt „Garmin Connect“ statt eines technischen Dateinamens."""
    for activity_id in result.activity_ids:
        activity = session.get(Activity, activity_id)
        if activity is not None and activity.source_filename == result.filename:
            activity.source_filename = SOURCE_NAME
    result.filename = SOURCE_NAME


def _data(session: Session) -> GarminData:
    connection = session.get(GarminConnection, CONNECTION_ID)
    if connection is None:
        return GarminData(
            connected=False, connected_at=None, key_expires_at=None, last_fetch_at=None
        )
    return GarminData(
        connected=True,
        connected_at=connection.connected_at,
        key_expires_at=connection.key_expires_at,
        last_fetch_at=connection.last_fetch_at,
    )
