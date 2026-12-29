"""Import von Aktivitätsdateien: auslesen, prüfen, speichern, Status bestimmen."""

import logging
import threading
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.activity_import.archive import ActivityFile, unpack
from app.activity_detail import elevation_gain
from app.activity_import.effort import effort_from_details
from app.activity_import.fit import parse_fit
from app.activity_import.route import route_from_details
from app.activity_import.types import ImportFileError, ParsedActivity
from app.activity_import.xml_formats import parse_gpx, parse_tcx
from app.best_times import best_times_from_details
from app.models import Activity, ActivityDetailsRecord
from app.schemas import ImportResult

logger = logging.getLogger(__name__)

# Derselbe Lauf kann in FIT, GPX und TCX um einige Sekunden versetzt beginnen.
DUPLICATE_TOLERANCE = timedelta(seconds=60)

_PARSERS: dict[str, Callable[[bytes], list[ParsedActivity]]] = {
    ".fit": parse_fit,
    ".gpx": parse_gpx,
    ".tcx": parse_tcx,
}

# Zwischen Duplikatprüfung und Speichern darf kein zweiter Import dazwischenkommen.
_save_lock = threading.Lock()


def import_upload(session: Session, filename: str, content: bytes) -> list[ImportResult]:
    """Importiert eine Datei. Archive ergeben ein Ergebnis pro enthaltener Datei."""
    return [_import_file(session, file) for file in unpack(filename, content)]


def _import_file(session: Session, file: ActivityFile) -> ImportResult:
    try:
        if file.error:
            raise ImportFileError(file.error)
        activities = _parse(file)
        with _save_lock:
            return _save(session, file.name, activities)
    except ImportFileError as error:
        session.rollback()
        return ImportResult(filename=file.name, status="error", message=str(error))
    except Exception:
        # Eine unerwartet fehlerhafte Datei darf die übrigen nicht verhindern.
        session.rollback()
        logger.exception("Unerwarteter Fehler beim Import einer Datei")
        return ImportResult(
            filename=file.name,
            status="error",
            message="Die Datei konnte nicht verarbeitet werden.",
        )


def _parse(file: ActivityFile) -> list[ParsedActivity]:
    for suffix, parse in _PARSERS.items():
        if file.name.lower().endswith(suffix):
            return parse(file.content)
    raise ImportFileError(
        "Dieses Dateiformat wird nicht unterstützt. Möglich sind FIT, GPX und TCX "
        "(auch als ZIP oder GZ)."
    )


def _save(session: Session, filename: str, parsed: list[ParsedActivity]) -> ImportResult:
    runs = [activity for activity in parsed if activity.sport != "other"]
    if not runs:
        return ImportResult(
            filename=filename,
            status="skipped",
            message=f"Keine Laufaktivität ({parsed[0].sport_label})",
            start_time=parsed[0].start_time,
        )

    saved: list[ParsedActivity] = []
    activity_ids: list[int] = []
    details_added = False
    for run in runs:
        activity = _find_duplicate(session, run.start_time)
        if activity is None:
            activity = _to_model(run)
            session.add(activity)
            session.flush()
            saved.append(run)
        activity_ids.append(activity.id)
        # Gilt für neue Läufe und für solche, bei denen diese Angaben noch fehlen, weil
        # sie früher importiert wurden: Sie werden beim erneuten Import ergänzt.
        if activity.source_filename is None:
            activity.source_filename = filename
        if activity.name is None:
            activity.name = run.name
        record = session.get(ActivityDetailsRecord, activity.id)
        data = run.details.to_json() if run.details else None
        # Auch Läufe, deren Messpunkte schon da sind, aber noch ohne später eingeführte
        # Werte wie die Kadenz.
        if data and (record is None or _adds_values(data, record.data)):
            if record is None:
                session.add(ActivityDetailsRecord(activity_id=activity.id, data=data))
            else:
                record.data = data
            activity.route = route_from_details(data)
            activity.effort = effort_from_details(data)
            activity.elevation_gain_m = elevation_gain(data)
            activity.best_times = best_times_from_details(data)
            session.flush()
            details_added = True
    session.commit()

    if not saved:
        return ImportResult(
            filename=filename,
            status="skipped",
            message="Bereits importiert" + (" · Messpunkte ergänzt" if details_added else ""),
            start_time=runs[0].start_time,
            distance_m=runs[0].distance_m,
            moving_time_s=runs[0].moving_time_s,
            activity_ids=activity_ids,
        )

    notes = _notes(saved, total=len(parsed))
    return ImportResult(
        filename=filename,
        status="imported_with_note" if notes else "imported",
        message=" · ".join(notes) if notes else "Lauf erkannt",
        start_time=saved[0].start_time,
        distance_m=saved[0].distance_m,
        moving_time_s=saved[0].moving_time_s,
        activity_ids=activity_ids,
    )


def _adds_values(new: dict[str, Any], old: dict[str, Any]) -> bool:
    """Ob die neuen Messpunkte Angaben enthalten, die beim früheren Import fehlten."""
    return any(key not in old and _has_value(value) for key, value in new.items())


def _has_value(value: Any) -> bool:
    if isinstance(value, list):
        return any(item is not None for item in value)
    return value is not None


def has_run_at(session: Session, start_time: datetime) -> bool:
    """Gibt es schon einen Lauf mit dieser Startzeit (mit derselben Toleranz wie beim Import)?"""
    return _find_duplicate(session, start_time) is not None


def _find_duplicate(session: Session, start_time: datetime) -> Activity | None:
    return session.scalars(
        select(Activity).where(
            Activity.start_time.between(
                start_time - DUPLICATE_TOLERANCE, start_time + DUPLICATE_TOLERANCE
            )
        )
    ).first()


def _to_model(run: ParsedActivity) -> Activity:
    assert run.distance_m and run.moving_time_s and run.elapsed_time_s
    return Activity(
        start_time=run.start_time,
        distance_m=run.distance_m,
        moving_time_s=run.moving_time_s,
        elapsed_time_s=run.elapsed_time_s,
        avg_pace_s_per_km=run.moving_time_s / (run.distance_m / 1000),
        avg_hr=run.avg_hr,
        distance_estimated=run.distance_estimated,
    )


def _notes(saved: list[ParsedActivity], total: int) -> list[str]:
    notes = []
    if any(run.avg_hr is None for run in saved):
        notes.append("Keine Herzfrequenz")
    if any(run.distance_estimated for run in saved):
        notes.append("Distanz aus GPS-Punkten geschätzt")
    if any(run.sport == "unknown" for run in saved):
        notes.append("Sportart nicht angegeben, als Lauf übernommen")
    if total > 1:
        notes.append(f"{len(saved)} von {total} Aktivitäten der Datei übernommen")
    return notes
