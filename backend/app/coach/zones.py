"""Pulszonen (US-22): fünf Zonen, festgelegt durch die Obergrenzen der ersten vier.

Woher sie kommen, in dieser Reihenfolge: selbst eingetragen oder von Garmin übernommen (beides
im Profil gespeichert), sonst geschätzt aus dem maximalen Puls.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import floor
from typing import Literal

from app.coach.training import StoredRun, hr_seconds

ZoneSource = Literal["custom", "garmin", "estimate"]
ZONE_COUNT = 5
# Geschätzt: Obergrenzen der Zonen 1 bis 4 in Prozent des maximalen Pulses. Zone 2 reicht bis
# 75 %, sonst landen lockere Läufe meist in Zone 3. Die Werte liegen nah an den Zonen, die
# Garmin aus dem Schwellenpuls berechnet.
ESTIMATE_SHARES = (0.60, 0.75, 0.82, 0.90)
MIN_HR, MAX_HR = 60, 230


@dataclass(frozen=True)
class Zones:
    # Obergrenzen der Zonen 1 bis 4, aufsteigend. Darüber ist Zone 5.
    upper: tuple[int, int, int, int]
    # Obergrenze von Zone 5, nur für die Anzeige.
    max_hr: int
    source: ZoneSource
    # Der maximale Puls dahinter ist selbst nur geschätzt, aus Alter oder Läufen.
    is_uncertain: bool = False

    @property
    def hard_from(self) -> float:
        """Mitte von Zone 4, etwa 85 % des maximalen Pulses. Darüber ist ein Lauf hart (US-34).

        Der Anfang von Zone 4 wäre zu niedrig: Bei vielen kommen auch lockere Läufe dorthin.
        """
        return (self.upper[2] + self.upper[3]) / 2

    def zone_of(self, hr: float) -> int:
        """0 bis 4 für Zone 1 bis 5. Alles unter Zone 1, etwa beim Gehen, zählt zu Zone 1."""
        return next((index for index, upper in enumerate(self.upper) if hr <= upper), 4)

    def seconds(self, per_hr: Mapping[int, float]) -> list[float]:
        """Sekunden pro Zone, aus den Sekunden pro Schlagzahl eines oder mehrerer Läufe."""
        found = [0.0] * ZONE_COUNT
        for hr, seconds in per_hr.items():
            found[self.zone_of(hr)] += seconds
        return found


def estimate(max_hr: int) -> tuple[int, int, int, int]:
    # Aufgerundet ab ,5 wie in der Oberfläche.
    low, easy, moderate, hard = (floor(share * max_hr + 0.5) for share in ESTIMATE_SHARES)
    return low, easy, moderate, hard


def is_valid(upper: Sequence[int], max_hr: int | None) -> bool:
    """Vier aufsteigende Grenzen im möglichen Bereich, die letzte unter dem maximalen Puls."""
    values = list(upper)
    if len(values) != ZONE_COUNT - 1 or not all(MIN_HR <= value <= MAX_HR for value in values):
        return False
    if any(low >= high for low, high in zip(values, values[1:])):
        return False
    return max_hr is None or values[-1] < max_hr


def current_zones(
    stored: Sequence[int] | None,
    source: str | None,
    max_hr: int | None,
    is_uncertain: bool = False,
) -> Zones | None:
    """Die geltenden Zonen. None, wenn es weder eigene Zonen noch einen maximalen Puls gibt.

    max_hr: aus dem Profil oder geschätzt, siehe training.estimated_max_hr.
    is_uncertain: ob max_hr geschätzt ist.
    """
    if stored and source in ("custom", "garmin") and is_valid(stored, None):
        upper = (stored[0], stored[1], stored[2], stored[3])
        kind: ZoneSource = "garmin" if source == "garmin" else "custom"
        return Zones(upper, max(max_hr or 0, upper[-1] + 1), kind)
    if max_hr is None:
        return None
    return Zones(estimate(max_hr), max_hr, "estimate", is_uncertain)


def run_zone_seconds(zones: Zones | None, run: StoredRun) -> list[float] | None:
    """Sekunden pro Zone eines Laufs. None ohne Zonen oder ohne Puls."""
    per_hr = hr_seconds(run)
    if zones is None or not per_hr:
        return None
    return zones.seconds(per_hr)
