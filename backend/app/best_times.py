"""Bestzeiten über feste Distanzen (US-23).

Pro Lauf wird der schnellste Abschnitt jeder Distanz einmal aus den Messpunkten berechnet und
beim Lauf gespeichert. Die Rangliste entsteht daraus bei jedem Aufruf neu und stimmt deshalb
auch nach dem Import oder Löschen von Läufen.

Pausen zählen mit, wie bei einem Wettkampf. Der Coach und die KI kennen die Bestzeiten nicht.
"""

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, Protocol, get_args

# Erhöhen, wenn sich die Berechnung ändert. Dann werden alle Läufe neu berechnet.
BEST_TIMES_VERSION = 2

BestDistance = Literal[
    "400m", "half_mi", "1k", "1mi", "2mi", "5k", "10k", "half", "30k", "marathon", "50k"
]

METERS: dict[BestDistance, float] = {
    "400m": 400,
    "half_mi": 804.672,
    "1k": 1000,
    "1mi": 1609.344,
    "2mi": 3218.688,
    "5k": 5000,
    "10k": 10_000,
    "half": 21_097.5,
    "30k": 30_000,
    "marathon": 42_195,
    "50k": 50_000,
}
# Knapp unter den Weltrekorden. Schneller ist ein Messfehler.
_FASTEST_S: dict[BestDistance, float] = {
    "400m": 43,
    "half_mi": 101,
    "1k": 131,
    "1mi": 223,
    "2mi": 474,
    "5k": 755,
    "10k": 1571,
    "half": 3400,
    "30k": 5100,
    "marathon": 7100,
    "50k": 9400,
}
# Springt die Distanz zwischen zwei Messpunkten so weit und so schnell, war das GPS gestört.
# Schneller als 12 m/s läuft niemand. Kleine Sprünge gibt es auch bei guter Aufzeichnung.
_JUMP_M = 30
_JUMP_M_PER_S = 12

TOP = 3


class StoredRun(Protocol):
    id: int
    start_time: datetime
    distance_estimated: bool
    best_times: dict[str, Any] | None


@dataclass(frozen=True)
class Entry:
    """Schnellster Abschnitt eines Laufs über eine Distanz."""

    activity_id: int
    start_time: datetime
    # Ganze Sekunden, genauer ist GPS nicht.
    seconds: int
    # Wo der Abschnitt im Lauf beginnt.
    start_m: float
    # Aus GPS-Punkten geschätzt, z. B. bei GPX. Zählt, wird aber dazugesagt.
    distance_estimated: bool


@dataclass(frozen=True)
class DistanceBests:
    distance: BestDistance
    distance_m: float
    # Die schnellsten Läufe, höchstens TOP.
    best: list[Entry]
    # Jede Verbesserung der Bestzeit, die älteste zuerst. Der erste Lauf gehört dazu.
    history: list[Entry]
    # Die Zeiten aller Läufe, der älteste zuerst.
    runs: list[Entry]


@dataclass(frozen=True)
class RunBest:
    """Schnellster Abschnitt eines Laufs, mit Platz, wenn er zu den besten gehört."""

    distance: BestDistance
    seconds: int
    start_m: float
    distance_m: float
    rank: int | None
    # Bei einer Bestzeit: wie viel schneller als die davor. None bei der ersten.
    improvement_s: int | None


@dataclass(frozen=True)
class NewBest:
    """Verbesserte Bestzeit im letzten Lauf, bei mehreren die über die längste Distanz."""

    activity_id: int
    distance: BestDistance
    seconds: int
    improvement_s: int
    # Wie viele Bestzeiten der Lauf außerdem verbessert hat.
    others: int


def best_times_from_details(data: dict[str, Any]) -> dict[str, Any]:
    """Pro Distanz [Sekunden, Beginn in Metern], nur für Distanzen, die der Lauf erreicht."""
    times: list[float] = []
    distances: list[float] = []
    for time, distance in zip(data["time_s"], data["distance_m"]):
        if time is None or distance is None:
            continue
        times.append(time)
        # Die Distanz kann durch Rundung minimal zurückspringen.
        distances.append(max(distance, distances[-1]) if distances else distance)
    found: dict[str, list[float]] = {}
    if distances:
        start = distances[0]
        distances = [distance - start for distance in distances]
        for key in get_args(BestDistance):
            fastest = _fastest(times, distances, METERS[key], _FASTEST_S[key])
            if fastest is not None:
                found[key] = [round(fastest[0]), round(fastest[1], 1)]
    return {"version": BEST_TIMES_VERSION, "times": found}


def _fastest(
    times: list[float], distances: list[float], meters: float, limit_s: float
) -> tuple[float, float] | None:
    """Dauer und Beginn des schnellsten Abschnitts.

    Er beginnt oder endet immer an einem Messpunkt. Den zweiten Fall findet dieselbe Suche in
    umgekehrter Richtung.
    """
    total_s, total_m = times[-1], distances[-1]
    if total_m < meters:
        return None
    candidates = _from_points(times, distances, meters, limit_s)
    backwards = _from_points(
        [total_s - time for time in reversed(times)],
        [total_m - distance for distance in reversed(distances)],
        meters,
        limit_s,
    )
    if backwards is not None:
        backwards = (backwards[0], total_m - backwards[1] - meters)
    return min((item for item in (candidates, backwards) if item is not None), default=None)


def _from_points(
    times: list[float], distances: list[float], meters: float, limit_s: float
) -> tuple[float, float] | None:
    """Schnellster Abschnitt, der an einem Messpunkt beginnt."""
    best: tuple[float, float] | None = None
    end = 0
    last_jump = 0
    for start, begin_m in enumerate(distances):
        while end < len(distances) and distances[end] - begin_m < meters:
            end += 1
            if end < len(distances) and _is_jump(times, distances, end):
                last_jump = end
        if end == len(distances):
            break
        if last_jump > start:
            continue
        before_m, after_m = distances[end - 1], distances[end]
        share = (begin_m + meters - before_m) / (after_m - before_m)
        finish = times[end - 1] + (times[end] - times[end - 1]) * share
        seconds = finish - times[start]
        if seconds >= limit_s and (best is None or seconds < best[0]):
            best = (seconds, begin_m)
    return best


def _is_jump(times: list[float], distances: list[float], index: int) -> bool:
    meters = distances[index] - distances[index - 1]
    return meters >= _JUMP_M and meters > _JUMP_M_PER_S * (times[index] - times[index - 1])


def rank(runs: Iterable[StoredRun]) -> list[DistanceBests]:
    """Bestzeiten aller Distanzen, die schon gelaufen wurden, die kürzeste zuerst.

    Bei gleicher Zeit gilt der frühere Lauf.
    """
    ordered = sorted(runs, key=lambda run: run.start_time)
    result = []
    for distance in get_args(BestDistance):
        entries = [entry for run in ordered if (entry := _entry(run, distance)) is not None]
        if not entries:
            continue
        history: list[Entry] = []
        for entry in entries:
            if not history or entry.seconds < history[-1].seconds:
                history.append(entry)
        result.append(
            DistanceBests(
                distance=distance,
                distance_m=METERS[distance],
                # Sortieren behält bei gleicher Zeit die Reihenfolge.
                best=sorted(entries, key=lambda entry: entry.seconds)[:TOP],
                history=history,
                runs=entries,
            )
        )
    return result


def _entry(run: StoredRun, distance: BestDistance) -> Entry | None:
    found = (run.best_times or {}).get("times", {}).get(distance)
    if found is None:
        return None
    return Entry(run.id, run.start_time, found[0], found[1], run.distance_estimated)


def bests_in_run(ranked: list[DistanceBests], activity_id: int) -> list[RunBest]:
    """Die Zeiten eines Laufs, die kürzeste Distanz zuerst."""
    return [
        RunBest(
            item.distance,
            entry.seconds,
            entry.start_m,
            item.distance_m,
            item.best.index(entry) + 1 if entry in item.best else None,
            _improvement(item) if entry == item.best[0] else None,
        )
        for item in ranked
        for entry in item.runs
        if entry.activity_id == activity_id
    ]


def _improvement(item: DistanceBests) -> int | None:
    if len(item.history) < 2:
        return None
    return item.history[-2].seconds - item.history[-1].seconds


def new_best(ranked: list[DistanceBests], activity_ids: Collection[int]) -> NewBest | None:
    """Ob die letzte Einheit eine frühere Bestzeit verbessert hat.

    Die erste Zeit über eine Distanz ist keine Verbesserung. activity_ids sind die
    Aufzeichnungen der Einheit.
    """
    improved = []
    for item in ranked:
        earlier = [entry for entry in item.history if entry.activity_id not in activity_ids]
        latest = item.history[-1]
        if earlier and latest.activity_id in activity_ids:
            improved.append((item.distance, latest, earlier[-1].seconds - latest.seconds))
    if not improved:
        return None
    distance, entry, gain = improved[-1]
    return NewBest(entry.activity_id, distance, entry.seconds, gain, len(improved) - 1)
