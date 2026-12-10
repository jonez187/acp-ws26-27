"""Wochen für die Seite "Fortschritt" (US-14).

Wochen gehen von Montag bis Sonntag in Ortszeit. Zeiten sind immer ohne Pausen.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo
from typing import Generic, Protocol, TypeVar

# So viele Wochen zeigt der Verlauf mindestens, auch wenn die ersten Läufe jünger sind.
CHART_WEEKS = 12


class StoredRun(Protocol):
    start_time: datetime
    distance_m: float
    moving_time_s: float
    elevation_gain_m: float | None


RunT = TypeVar("RunT", bound=StoredRun)


@dataclass(frozen=True)
class Week(Generic[RunT]):
    start: date
    distance_m: float
    moving_time_s: float
    # Summe der bekannten Werte. None, wenn kein Lauf der Woche Höhenmeter hat.
    elevation_gain_m: float | None
    # Mit dem Tag in Ortszeit, der Reihe nach.
    runs: list[tuple[date, RunT]]


def build_weeks(runs: Iterable[RunT], now: datetime, timezone: tzinfo | None = None) -> list[Week[RunT]]:
    """Alle Wochen vom ersten Lauf bis heute, mindestens CHART_WEEKS. Die älteste zuerst.

    Ohne Zeitzone gilt die des Rechners.
    """
    local = sorted(
        ((run.start_time.astimezone(timezone).date(), run) for run in runs),
        key=lambda item: item[1].start_time,
    )
    current = week_start(now.astimezone(timezone).date())
    first = current - timedelta(weeks=CHART_WEEKS - 1)
    if local:
        first = min(first, week_start(local[0][0]))
    starts = [first + timedelta(weeks=index) for index in range((current - first).days // 7 + 1)]
    by_week: dict[date, list[tuple[date, RunT]]] = {start: [] for start in starts}
    for day, run in local:
        # Läufe nach heute gibt es nur bei falsch gestellter Uhr. Sie zählen nicht.
        by_week.get(week_start(day), []).append((day, run))
    return [_week(start, in_week) for start, in_week in by_week.items()]


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _week(start: date, runs: list[tuple[date, RunT]]) -> Week[RunT]:
    elevations = [run.elevation_gain_m for _, run in runs if run.elevation_gain_m is not None]
    return Week(
        start=start,
        distance_m=sum(run.distance_m for _, run in runs),
        moving_time_s=sum(run.moving_time_s for _, run in runs),
        elevation_gain_m=sum(elevations) if elevations else None,
        runs=runs,
    )
