"""Parser für FIT-Dateien."""

import io
import warnings
from datetime import datetime
from statistics import fmean
from typing import Any

import fitdecode

from app.activity_import.details import ActivityDetails, Lap, SamplePoint
from app.activity_import.types import (
    ImportFileError,
    ParsedActivity,
    build_run,
    classify_sport,
    clean_name,
    finite,
    positive,
    to_utc,
)

_DAMAGED = "Die Datei ist beschädigt oder keine gültige FIT-Datei."
_SEMICIRCLES_TO_DEGREES = 180 / 2**31
_NEEDED_MESSAGES = ("session", "lap", "record", "event", "workout")

_Messages = dict[str, list[fitdecode.FitDataMessage]]


def parse_fit(content: bytes) -> list[ParsedActivity]:
    if not content:
        raise ImportFileError(_DAMAGED)
    messages: _Messages = {name: [] for name in _NEEDED_MESSAGES}
    try:
        with warnings.catch_warnings():
            # Herstellerspezifische Felder sind normal und kein Grund für Warnungen.
            warnings.simplefilter("ignore")
            with fitdecode.FitReader(
                io.BytesIO(content), check_crc=fitdecode.CrcCheck.RAISE
            ) as reader:
                for frame in reader:
                    if isinstance(frame, fitdecode.FitDataMessage) and frame.name in messages:
                        messages[frame.name].append(frame)
    except Exception as error:
        # Beschädigte Dateien lösen je nach Stelle sehr unterschiedliche Fehler aus.
        raise ImportFileError(_DAMAGED) from error

    if not messages["session"]:
        raise ImportFileError(
            "Die FIT-Datei enthält keine Aktivität (z. B. Trainingsplan oder Strecke)."
        )
    return [_parse_session(session, messages) for session in messages["session"]]


def _parse_session(session: fitdecode.FitDataMessage, messages: _Messages) -> ParsedActivity:
    start_time = _value(session, "start_time")
    if not isinstance(start_time, datetime):
        raise ImportFileError("Die FIT-Datei enthält keine Startzeit.")
    start_time = to_utc(start_time)

    sport, label = classify_sport(_value(session, "sport"))
    if sport == "other":
        return ParsedActivity(sport=sport, start_time=start_time, sport_label=label)

    # timer = Zeit mit laufender Uhr, elapsed = Gesamtzeit inklusive Pausen.
    elapsed = positive(_value(session, "total_elapsed_time"))
    moving = positive(_value(session, "total_timer_time")) or elapsed
    # Eine Datei kann mehrere Aktivitäten enthalten, daher der Zeitraum.
    duration = max(elapsed or 0, moving or 0)
    details = ActivityDetails(
        points=_points(messages["record"], start_time, duration),
        laps=_laps(messages["lap"], start_time, duration),
        pauses=_pauses(messages["event"], start_time, duration),
        ascent_m=_meters(_value(session, "total_ascent")),
        descent_m=_meters(_value(session, "total_descent")),
        avg_cadence_spm=_cadence(session, "avg_running_cadence", "avg_fractional_cadence"),
    )
    heart_rates = [point.hr for point in details.points if point.hr]
    return build_run(
        sport=sport,
        start_time=start_time,
        distance_m=_value(session, "total_distance"),
        moving_time_s=moving,
        elapsed_time_s=elapsed,
        # Einzelwerte, falls das Gerät keinen Durchschnitt gespeichert hat.
        avg_hr=positive(_value(session, "avg_heart_rate"))
        or (fmean(heart_rates) if heart_rates else None),
        details=details,
        name=_workout_name(messages),
    )


def _workout_name(messages: _Messages) -> str | None:
    """Name des auf der Uhr gestarteten Trainings, z. B. "4x4 vo2Max"."""
    # Bei mehreren Aktivitäten in einer Datei ist unklar, zu welcher er gehört.
    if len(messages["workout"]) != 1 or len(messages["session"]) != 1:
        return None
    return clean_name(_value(messages["workout"][0], "wkt_name"))


def _value(message: fitdecode.FitDataMessage, field: str) -> Any:
    return message.get_value(field, fallback=None)


def _meters(value: Any) -> float | None:
    """Höhenmeter. 0 ist ein gültiger Wert, etwa auf dem Laufband."""
    meters = finite(value)
    return meters if meters is not None and meters >= 0 else None


def _cadence(
    message: fitdecode.FitDataMessage,
    field: str = "cadence",
    fraction: str = "fractional_cadence",
) -> float | None:
    """Schritte pro Minute. FIT speichert Doppelschritte, also die Schritte eines Fußes."""
    # Ohne Sportart heißt das Feld der Session nur "avg_cadence".
    strides = positive(_value(message, field))
    if strides is None and field == "avg_running_cadence":
        strides = positive(_value(message, "avg_cadence"))
    if strides is None:
        return None
    return (strides + (finite(_value(message, fraction)) or 0)) * 2


def _offset_s(
    message: fitdecode.FitDataMessage, field: str, start_time: datetime, duration: float
) -> float | None:
    """Sekunden seit dem Start oder None, wenn es außerhalb der Aktivität liegt."""
    time = _value(message, field)
    if not isinstance(time, datetime):
        return None
    seconds = (to_utc(time) - start_time).total_seconds()
    # Zeitstempel sind auf ganze Sekunden gerundet, deshalb eine Sekunde Spielraum.
    return seconds if 0 <= seconds <= duration + 1 else None


def _points(
    records: list[fitdecode.FitDataMessage], start_time: datetime, duration: float
) -> list[SamplePoint]:
    points: list[SamplePoint] = []
    for record in records:
        seconds = _offset_s(record, "timestamp", start_time, duration)
        if seconds is None or (points and seconds <= points[-1].time_s):
            continue
        lat, lon = finite(_value(record, "position_lat")), finite(_value(record, "position_long"))
        has_position = lat is not None and lon is not None
        altitude = finite(_value(record, "enhanced_altitude"))
        points.append(
            SamplePoint(
                time_s=seconds,
                lat=lat * _SEMICIRCLES_TO_DEGREES if has_position else None,
                lon=lon * _SEMICIRCLES_TO_DEGREES if has_position else None,
                hr=positive(_value(record, "heart_rate")),
                altitude_m=finite(_value(record, "altitude")) if altitude is None else altitude,
                distance_m=finite(_value(record, "distance")),
                cadence_spm=_cadence(record),
            )
        )
    return points


def _laps(
    messages: list[fitdecode.FitDataMessage], start_time: datetime, duration: float
) -> list[Lap]:
    laps: list[Lap] = []
    for message in messages:
        seconds = _offset_s(message, "start_time", start_time, duration)
        moving = positive(_value(message, "total_timer_time"))
        if seconds is not None and moving is not None:
            laps.append(
                Lap(
                    start_s=seconds,
                    moving_time_s=moving,
                    distance_m=positive(_value(message, "total_distance")) or 0,
                    avg_hr=positive(_value(message, "avg_heart_rate")),
                )
            )
    return laps


def _pauses(
    events: list[fitdecode.FitDataMessage], start_time: datetime, duration: float
) -> list[tuple[float, float]]:
    """Zeiträume, in denen die Uhr angehalten war (oder die automatische Pause aktiv)."""
    pauses: list[tuple[float, float]] = []
    stopped_at: float | None = None
    for event in events:
        seconds = _offset_s(event, "timestamp", start_time, duration)
        if _value(event, "event") != "timer" or seconds is None:
            continue
        kind = str(_value(event, "event_type"))
        if kind.startswith("stop"):
            stopped_at = seconds if stopped_at is None else stopped_at
        elif kind == "start" and stopped_at is not None:
            if seconds > stopped_at:
                pauses.append((stopped_at, seconds))
            stopped_at = None
    return pauses


def read_watch_zones(content: bytes) -> tuple[list[int], int] | None:
    """Pulszonen, die auf der Uhr eingestellt sind (US-22): Obergrenzen der Zonen 1 bis 4 und
    der maximale Puls. None, wenn die Datei keine enthält oder nicht lesbar ist.

    Garmin schreibt sie in time_in_zone und zones_target. hr_zone_high_boundary hat sechs Werte:
    die Obergrenze unter Zone 1, die Obergrenzen der Zonen 1 bis 4 und das Maximum.
    """
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with fitdecode.FitReader(io.BytesIO(content)) as reader:
                for frame in reader:
                    if not isinstance(frame, fitdecode.FitDataMessage):
                        continue
                    if frame.name not in ("time_in_zone", "zones_target"):
                        continue
                    found = _watch_zones(frame)
                    if found is not None:
                        return found
    except Exception:
        return None
    return None


def _watch_zones(message: fitdecode.FitDataMessage) -> tuple[list[int], int] | None:
    bounds = _value(message, "hr_zone_high_boundary")
    if not isinstance(bounds, (list, tuple)) or len(bounds) < 6:
        return None
    if not all(isinstance(value, int) for value in bounds[:6]):
        return None
    upper = list(bounds[1:5])
    top = _value(message, "max_heart_rate")
    max_hr = top if isinstance(top, int) and top > upper[-1] else bounds[5]
    return upper, max_hr
