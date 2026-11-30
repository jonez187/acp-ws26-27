"""Gemeinsame Datentypen der Parser."""

import math
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

from app.activity_import.details import ActivityDetails

# unknown: Die Datei enthält keine Angabe zur Sportart.
Sport = Literal["running", "other", "unknown"]


class ImportFileError(Exception):
    """Datei kann nicht importiert werden. Der Text ist für Nutzer*innen bestimmt."""


@dataclass(frozen=True)
class ParsedActivity:
    sport: Sport
    start_time: datetime
    # Nur bei Läufen werden die Werte ausgelesen, sonst sind sie None.
    distance_m: float | None = None
    moving_time_s: float | None = None
    elapsed_time_s: float | None = None
    avg_hr: int | None = None
    # True, wenn die Distanz aus GPS-Punkten berechnet wurde.
    distance_estimated: bool = False
    # Anzeigename, wenn es kein Lauf ist (z. B. "Radfahren").
    sport_label: str = ""
    details: ActivityDetails | None = None
    # Name aus der Datei, z. B. des Trainings.
    name: str | None = None


# Sportarten in den Schreibweisen der verschiedenen Formate und Apps.
_RUNNING = {"9", "laufen", "jogging"}  # "9" steht in manchen GPX-Dateien für Laufen
_UNSPECIFIED = {"", "generic", "unknown", "none"}
_SPORT_LABELS = {
    "cycling": "Radfahren",
    "biking": "Radfahren",
    "ride": "Radfahren",
    "walking": "Gehen",
    "walk": "Gehen",
    "hiking": "Wandern",
    "hike": "Wandern",
    "swimming": "Schwimmen",
    "swim": "Schwimmen",
    "training": "Training",
    "other": "andere Sportart",
}


def classify_sport(raw: object) -> tuple[Sport, str]:
    """Ordnet eine Sportangabe ein und liefert dazu einen Anzeigenamen."""
    name = "" if raw is None else str(raw).strip().lower()
    if name in _UNSPECIFIED:
        return "unknown", ""
    if name in _RUNNING or "running" in name or name in {"run", "trailrun", "virtualrun"}:
        return "running", "Laufen"
    return "other", _SPORT_LABELS.get(name, "andere Sportart")


def to_utc(value: datetime) -> datetime:
    """Zeitpunkte ohne Zeitzone gelten als UTC (so schreiben es alle drei Formate vor)."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


MAX_NAME_LENGTH = 100


def clean_name(value: object) -> str | None:
    """Einzeiliger Name in begrenzter Länge oder None, wenn nichts übrig bleibt."""
    text = "".join(char if char.isprintable() else " " for char in str(value or ""))
    return " ".join(text.split())[:MAX_NAME_LENGTH].rstrip() or None


def finite(value: object) -> float | None:
    """Zahl oder None. Fängt auch fehlende Werte, NaN und Unendlich ab."""
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def positive(value: object) -> float | None:
    """Wie finite(), aber nur Zahlen größer 0."""
    number = finite(value)
    return number if number is not None and number > 0 else None


def build_run(
    *,
    sport: Sport,
    start_time: datetime,
    distance_m: float | None,
    moving_time_s: float | None,
    elapsed_time_s: float | None,
    avg_hr: float | None,
    distance_estimated: bool = False,
    details: ActivityDetails | None = None,
    name: str | None = None,
) -> ParsedActivity:
    """Baut einen Lauf zusammen und lehnt unbrauchbare Werte ab."""
    distance_m = positive(distance_m)
    moving_time_s = positive(moving_time_s)
    if distance_m is None:
        raise ImportFileError("Die Datei enthält keine Distanz.")
    if moving_time_s is None:
        raise ImportFileError("Die Datei enthält keine Laufzeit.")
    if moving_time_s > 24 * 3600 or (elapsed_time_s or 0) > 24 * 3600:
        raise ImportFileError("Die Aktivität dauert länger als 24 Stunden.")
    return ParsedActivity(
        sport=sport,
        start_time=to_utc(start_time),
        distance_m=distance_m,
        moving_time_s=moving_time_s,
        # Gesamtzeit kann durch Rundung minimal kleiner sein als die Laufzeit.
        elapsed_time_s=max(elapsed_time_s or 0, moving_time_s),
        avg_hr=round(avg_hr) if positive(avg_hr) else None,
        distance_estimated=distance_estimated,
        # Dateien ohne Messpunkte und Runden enthalten keine Details.
        details=details if details and (details.points or details.laps) else None,
        name=name,
    )
