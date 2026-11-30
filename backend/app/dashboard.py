"""Kennzahlen und Wochenumfang für das Dashboard (US-04, US-05).

Wochen sind Kalenderwochen von Montag bis Sonntag in Ortszeit. Laufzeiten sind
immer Zeiten ohne Pausen.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo
from typing import Protocol

WEEKS_IN_CHART = 8
COMPARISON_WEEKS = 4


class Run(Protocol):
    """Die Angaben, die für die Kennzahlen gebraucht werden."""

    start_time: datetime
    distance_m: float
    moving_time_s: float


@dataclass(frozen=True)
class Week:
    start: date
    iso_week: int
    distance_m: float
    moving_time_s: float
    run_count: int
    # Verschiedene Tage, an denen gelaufen wurde.
    run_days: int
    is_current: bool


@dataclass(frozen=True)
class Comparison:
    """Durchschnitt pro Woche über die letzten abgeschlossenen Wochen."""

    # Weniger als vier, wenn der erste Lauf noch nicht so lange her ist.
    week_count: int
    distance_m: float
    moving_time_s: float
    run_count: float
    # None, wenn in diesen Wochen kein Lauf war.
    pace_s_per_km: float | None


@dataclass(frozen=True)
class Dashboard:
    run_count: int
    weeks: list[Week]
    # None, solange es noch keine abgeschlossene Woche gibt.
    comparison: Comparison | None


def build_dashboard(
    runs: Iterable[Run], now: datetime, timezone: tzinfo | None = None
) -> Dashboard:
    """Berechnet alle Angaben. Ohne Zeitzone gilt die des Rechners."""
    local_runs = [(run.start_time.astimezone(timezone).date(), run) for run in runs]
    current_start = _week_start(now.astimezone(timezone).date())
    starts = [
        current_start - timedelta(weeks=offset) for offset in reversed(range(WEEKS_IN_CHART))
    ]
    weeks = [_summarize(start, local_runs, start == current_start) for start in starts]
    return Dashboard(
        run_count=len(local_runs),
        weeks=weeks,
        comparison=_compare(weeks, local_runs, current_start),
    )


def _week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _summarize(start: date, local_runs: list[tuple[date, Run]], is_current: bool) -> Week:
    in_week = [(day, run) for day, run in local_runs if _week_start(day) == start]
    return Week(
        start=start,
        iso_week=start.isocalendar().week,
        distance_m=sum(run.distance_m for _, run in in_week),
        moving_time_s=sum(run.moving_time_s for _, run in in_week),
        run_count=len(in_week),
        run_days=len({day for day, _ in in_week}),
        is_current=is_current,
    )


def _compare(
    weeks: list[Week], local_runs: list[tuple[date, Run]], current_start: date
) -> Comparison | None:
    if not local_runs:
        return None
    # Wochen vor dem allerersten Lauf zählen nicht mit, sonst wäre der Schnitt zu
    # niedrig. Wochen ohne Lauf danach zählen dagegen als 0.
    first_start = _week_start(min(day for day, _ in local_runs))
    completed = [week for week in weeks if first_start <= week.start < current_start]
    completed = completed[-COMPARISON_WEEKS:]
    if not completed:
        return None

    distance = sum(week.distance_m for week in completed)
    moving_time = sum(week.moving_time_s for week in completed)
    return Comparison(
        week_count=len(completed),
        distance_m=distance / len(completed),
        moving_time_s=moving_time / len(completed),
        run_count=sum(week.run_count for week in completed) / len(completed),
        # Gesamtzeit durch Gesamtdistanz, nicht der Mittelwert der einzelnen Paces.
        pace_s_per_km=moving_time / (distance / 1000) if distance else None,
    )
