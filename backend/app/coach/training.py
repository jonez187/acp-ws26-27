"""Einordnung der Läufe und Rückblick auf das bisherige Training.

Alle Schwellenwerte sind Heuristiken und nicht wissenschaftlich validiert. Sie stehen
im Wiki auf der Seite "Trainingslogik".
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo
from functools import cached_property
from statistics import median
from typing import Any, Literal, Protocol

RunKind = Literal["hard", "long", "easy", "unknown"]

# Hart mit Puls: Mindestens dieser Anteil der Zeit liegt über diesem Anteil der
# maximalen Herzfrequenz. Dafür muss der Puls für genug Zeit vorliegen.
HARD_HR_LIMIT = 0.9
HARD_HR_SHARE = 0.15
MIN_HR_COVERAGE = 0.5
# Einzelne Ausreißer des Sensors sollen nicht als maximale Herzfrequenz gelten.
MAX_HR_MIN_SECONDS = 10

# Hart ohne Puls: Die schnellsten 2 Minuten sind so viel schneller als die mittlere
# Pace der letzten Wochen. Dafür braucht es genug Läufe.
HARD_PACE_FACTOR = 0.9
MIN_RUNS_FOR_PACE = 3

# So viele Tage fließen in übliche Dauer und Richtwert ein.
LOOKBACK_DAYS = 28
USUAL_MIN_MINUTES, USUAL_MAX_MINUTES = 20, 75

LONG_MEDIAN_FACTOR = 1.2
LONG_MAX_MINUTES = 150
LONG_SHARE = 0.9


class StoredRun(Protocol):
    """Die Angaben eines gespeicherten Laufs, die für die Empfehlung gebraucht werden."""

    id: int
    start_time: datetime
    distance_m: float
    moving_time_s: float
    avg_pace_s_per_km: float
    effort: dict[str, Any] | None


@dataclass(frozen=True)
class Run:
    id: int
    # Tag in Ortszeit.
    day: date
    distance_m: float
    minutes: float
    # None: Die Daten reichen für die Einordnung nicht aus.
    is_hard: bool | None


def measured_max_hr(runs: Iterable[StoredRun]) -> int | None:
    """Höchste Herzfrequenz, die in einem Lauf lange genug gehalten wurde."""
    highest: int | None = None
    for run in runs:
        seconds = 0.0
        for hr, duration in sorted(_hr_seconds(run).items(), reverse=True):
            seconds += duration
            if seconds >= MAX_HR_MIN_SECONDS:
                highest = max(highest or 0, hr)
                break
    return highest


def classify_runs(
    stored: Iterable[StoredRun], max_hr: int | None, timezone: tzinfo | None = None
) -> list[Run]:
    """Ordnet alle Läufe ein, die ältesten zuerst. Ohne Zeitzone gilt die des Rechners."""
    ordered = sorted(stored, key=lambda run: run.start_time)
    days = [run.start_time.astimezone(timezone).date() for run in ordered]
    max_hr = max_hr or measured_max_hr(ordered)
    runs = []
    for index, run in enumerate(ordered):
        is_hard = _is_hard_by_hr(run, max_hr)
        if is_hard is None:
            # Verglichen wird mit den Läufen davor und dem Lauf selbst.
            paces = [
                other.avg_pace_s_per_km
                for other, day in zip(ordered[: index + 1], days)
                if days[index] - day < timedelta(days=LOOKBACK_DAYS)
            ]
            is_hard = _is_hard_by_pace(run, paces)
        runs.append(Run(run.id, days[index], run.distance_m, run.moving_time_s / 60, is_hard))
    return runs


def _hr_seconds(run: StoredRun) -> dict[int, float]:
    return {int(hr): seconds for hr, seconds in (run.effort or {}).get("hr_seconds", {}).items()}


def _is_hard_by_hr(run: StoredRun, max_hr: int | None) -> bool | None:
    hr_seconds = _hr_seconds(run)
    total = sum(hr_seconds.values())
    if not run.effort or not max_hr or not total:
        return None
    if total < MIN_HR_COVERAGE * run.effort["measured_s"]:
        return None
    high = sum(seconds for hr, seconds in hr_seconds.items() if hr > HARD_HR_LIMIT * max_hr)
    return high >= HARD_HR_SHARE * total


def _is_hard_by_pace(run: StoredRun, paces: list[float]) -> bool | None:
    best = (run.effort or {}).get("best_pace_s_per_km")
    if best is None or len(paces) < MIN_RUNS_FOR_PACE:
        return None
    return best <= HARD_PACE_FACTOR * median(paces)


@dataclass(frozen=True)
class History:
    """Rückblick vom Tag der Empfehlung aus. Alle Läufe liegen davor, älteste zuerst."""

    day: date
    runs: list[Run]

    def between(self, first: int, last: int) -> list[Run]:
        """Läufe von `first` bis `last` Tage vor der Empfehlung, 1 ist der Vortag."""
        return [run for run in self.runs if first <= (self.day - run.day).days <= last]

    def minutes(self, first: int, last: int) -> float:
        return sum(run.minutes for run in self.between(first, last))

    @cached_property
    def recent(self) -> list[Run]:
        return self.between(1, LOOKBACK_DAYS)

    @cached_property
    def median_minutes(self) -> float:
        return median(run.minutes for run in self.recent)

    @property
    def usual_minutes(self) -> float:
        return min(max(self.median_minutes, USUAL_MIN_MINUTES), USUAL_MAX_MINUTES)

    @cached_property
    def longest(self) -> Run:
        return max(self.recent, key=lambda run: run.minutes)

    @cached_property
    def long_reference(self) -> float:
        """Richtwert für den langen Lauf in Minuten."""
        if not self.recent:
            return LONG_MAX_MINUTES
        # Mit der gleichen Untergrenze, sonst wäre der lange Lauf kürzer als der lockere.
        usual = max(self.median_minutes, USUAL_MIN_MINUTES)
        reference = max(self.longest.minutes, LONG_MEDIAN_FACTOR * usual)
        return min(reference, LONG_MAX_MINUTES)

    @property
    def last_hard(self) -> Run | None:
        return next((run for run in reversed(self.recent) if run.is_hard), None)

    def is_long(self, run: Run) -> bool:
        return run.minutes >= LONG_SHARE * self.long_reference

    def kind(self, run: Run) -> RunKind:
        if run.is_hard:
            return "hard"
        if self.is_long(run):
            return "long"
        return "unknown" if run.is_hard is None else "easy"
