"""Messpunkte, Runden und Pausen eines Laufs.

Sie werden gespeichert, damit sich Karte, Splits und Pulskurve später anzeigen
lassen, ohne die Dateien erneut zu importieren. Übernommen wird nur, was dafür
nötig ist. Die Daten bleiben lokal und dürfen nie an die KI gesendet werden.
"""

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class SamplePoint:
    """Ein Messpunkt. Werte, die das Gerät nicht aufgezeichnet hat, sind None."""

    time_s: float
    lat: float | None = None
    lon: float | None = None
    hr: float | None = None
    altitude_m: float | None = None
    distance_m: float | None = None
    # Schritte pro Minute mit beiden Füßen. Uhren speichern meist nur einen Fuß.
    cadence_spm: float | None = None


@dataclass(frozen=True)
class Lap:
    """Eine am Gerät aufgezeichnete Runde, z. B. ein Kilometer oder ein Intervall."""

    start_s: float
    moving_time_s: float
    distance_m: float
    avg_hr: float | None = None


@dataclass(frozen=True)
class ActivityDetails:
    points: list[SamplePoint]
    laps: list[Lap] = field(default_factory=list)
    # Beginn und Ende in Sekunden seit dem Start.
    pauses: list[tuple[float, float]] = field(default_factory=list)
    # Höhenmeter bergauf und bergab, wie die Uhr sie gemessen hat (meist barometrisch).
    ascent_m: float | None = None
    descent_m: float | None = None
    # Ø Kadenz, wie die Uhr sie anzeigt.
    avg_cadence_spm: float | None = None

    def to_json(self) -> dict[str, Any]:
        """Spaltenweise, weil sich gleichartige Werte deutlich besser komprimieren lassen."""
        return {
            "time_s": [_rounded(point.time_s, 1) for point in self.points],
            # 6 Nachkommastellen entsprechen etwa 10 cm.
            "lat": [_rounded(point.lat, 6) for point in self.points],
            "lon": [_rounded(point.lon, 6) for point in self.points],
            "hr": [_rounded(point.hr, 0) for point in self.points],
            "altitude_m": [_rounded(point.altitude_m, 1) for point in self.points],
            "distance_m": [_rounded(point.distance_m, 1) for point in self.points],
            "cadence_spm": [_rounded(point.cadence_spm, 0) for point in self.points],
            "laps": [
                {
                    "start_s": _rounded(lap.start_s, 1),
                    "moving_time_s": _rounded(lap.moving_time_s, 1),
                    "distance_m": _rounded(lap.distance_m, 1),
                    "avg_hr": _rounded(lap.avg_hr, 0),
                }
                for lap in self.laps
            ],
            "pauses": [[_rounded(begin, 1), _rounded(end, 1)] for begin, end in self.pauses],
            "ascent_m": _rounded(self.ascent_m, 0),
            "descent_m": _rounded(self.descent_m, 0),
            "avg_cadence_spm": _rounded(self.avg_cadence_spm, 0),
        }


def _rounded(value: float | None, digits: int) -> float | int | None:
    if value is None:
        return None
    return round(value) if digits == 0 else round(value, digits)
