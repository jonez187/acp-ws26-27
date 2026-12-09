"""Distanz, Laufzeit und Pausen aus aufgezeichneten GPS-Punkten berechnen.

GPX speichert weder Distanz noch Pausen. Beides lässt sich aber aus Positionen
und Zeitstempeln bestimmen. Die Schwellenwerte sind Heuristiken. Sie wurden an
eigenen Aufzeichnungen mit der Uhr verglichen, sind aber nicht wissenschaftlich
validiert.
"""

import math
from dataclasses import dataclass, replace
from datetime import datetime
from statistics import fmean, median

EARTH_RADIUS_M = 6_371_008.8

# Größere zeitliche Lücken zwischen zwei Punkten gelten als Pause. Bei Geräten,
# die seltener aufzeichnen, zählt stattdessen das Dreifache des üblichen Abstands.
PAUSE_MIN_GAP_S = 10
PAUSE_GAP_FACTOR = 3

# Läuft die Aufzeichnung im Stehen weiter, erkennt man das daran, dass sich die
# Position innerhalb eines Zeitfensters kaum verändert. Einzelne Punkte reichen
# dafür nicht, weil GPS auch im Stand um einige Meter springt.
STANDING_SPEED_M_S = 0.5
STANDING_WINDOW_S = 10
STANDING_MIN_WINDOW_S = 8


@dataclass(frozen=True)
class TrackPoint:
    time: datetime
    lat: float
    lon: float
    hr: float | None = None
    altitude_m: float | None = None
    cadence_spm: float | None = None
    # Erster Punkt eines neuen Abschnitts: Der Weg dorthin zählt als Pause.
    starts_segment: bool = False


@dataclass(frozen=True)
class TrackSummary:
    distance_m: float
    moving_time_s: float
    elapsed_time_s: float
    avg_hr: float | None
    # Die verwendeten Punkte, jeweils mit Zeit und Distanz seit dem Start.
    points: list[TrackPoint]
    seconds: list[float]
    distances_m: list[float]
    pauses: list[tuple[float, float]]


def haversine_m(a: TrackPoint, b: TrackPoint) -> float:
    lat_a, lat_b = math.radians(a.lat), math.radians(b.lat)
    half_dlat = (lat_b - lat_a) / 2
    half_dlon = math.radians(b.lon - a.lon) / 2
    h = math.sin(half_dlat) ** 2 + math.cos(lat_a) * math.cos(lat_b) * math.sin(half_dlon) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(min(1.0, h)))


def pause_gap_s(seconds: list[float]) -> float:
    """Zeitlicher Abstand zweier Punkte, ab dem dazwischen eine Pause angenommen wird."""
    intervals = [b - a for a, b in zip(seconds, seconds[1:])]
    return max(PAUSE_MIN_GAP_S, PAUSE_GAP_FACTOR * median(intervals)) if intervals else math.inf


def pauses_from_gaps(seconds: list[float]) -> list[tuple[float, float]]:
    """Pausen als Zeitspannen (Sekunden seit dem Start), nur anhand der Zeitstempel."""
    gap = pause_gap_s(seconds)
    return [(a, b) for a, b in zip(seconds, seconds[1:]) if b - a > gap]


def summarize_track(points: list[TrackPoint]) -> TrackSummary | None:
    """Fasst einen Track zusammen. None, wenn er weniger als zwei Zeitpunkte enthält."""
    ordered = _in_time_order(points)
    if len(ordered) < 2:
        return None

    start = ordered[0].time
    seconds = [(point.time - start).total_seconds() for point in ordered]
    moving = _moving_steps(ordered, seconds)

    distances = [0.0]
    pauses: list[tuple[float, float]] = []
    moving_time = 0.0
    for index, is_moving in enumerate(moving):
        begin, end = seconds[index], seconds[index + 1]
        if is_moving:
            moving_time += end - begin
            distances.append(distances[-1] + haversine_m(ordered[index], ordered[index + 1]))
            continue
        distances.append(distances[-1])
        if pauses and pauses[-1][1] == begin:
            pauses[-1] = (pauses[-1][0], end)
        else:
            pauses.append((begin, end))

    heart_rates = [point.hr for point in ordered if point.hr]
    return TrackSummary(
        distance_m=distances[-1],
        moving_time_s=moving_time,
        elapsed_time_s=seconds[-1],
        avg_hr=fmean(heart_rates) if heart_rates else None,
        points=ordered,
        seconds=seconds,
        distances_m=distances,
        pauses=pauses,
    )


def _in_time_order(points: list[TrackPoint]) -> list[TrackPoint]:
    """Verwirft Punkte mit doppeltem oder rückwärts laufendem Zeitstempel."""
    ordered: list[TrackPoint] = []
    pending_segment = False
    for point in points:
        pending_segment = pending_segment or point.starts_segment
        if ordered and point.time <= ordered[-1].time:
            continue
        ordered.append(replace(point, starts_segment=pending_segment))
        pending_segment = False
    return ordered


def _moving_steps(points: list[TrackPoint], seconds: list[float]) -> list[bool]:
    """Für jeden Schritt von einem Punkt zum nächsten: in Bewegung oder Pause?"""
    moving = [False] * (len(points) - 1)
    gap = pause_gap_s(seconds)
    first = 0
    for index in range(1, len(points) + 1):
        is_end = index == len(points)
        if (
            is_end
            or seconds[index] - seconds[index - 1] > gap
            or points[index].starts_segment
        ):
            _mark_moving(points, seconds, range(first, index), moving)
            first = index
    return moving


def _mark_moving(
    points: list[TrackPoint], seconds: list[float], part: range, moving: list[bool]
) -> None:
    """Markiert in einem lückenlosen Abschnitt alle Schritte außer denen im Stehen."""
    low = high = part.start
    for index in part[:-1]:
        middle = (seconds[index] + seconds[index + 1]) / 2
        while low < index and seconds[low] < middle - STANDING_WINDOW_S / 2:
            low += 1
        high = max(high, index + 1)
        while high < part[-1] and seconds[high + 1] <= middle + STANDING_WINDOW_S / 2:
            high += 1

        # Am Rand des Abschnitts wird das Fenster zur anderen Seite verlängert. Sonst
        # würden die letzten Sekunden im Stehen vor dem Stoppen als Laufen zählen.
        first, last = low, high
        while last == part[-1] and first > part.start and (
            seconds[last] - seconds[first] < STANDING_MIN_WINDOW_S
        ):
            first -= 1
        while first == part.start and last < part[-1] and (
            seconds[last] - seconds[first] < STANDING_MIN_WINDOW_S
        ):
            last += 1

        window = seconds[last] - seconds[first]
        is_standing = (
            window >= STANDING_MIN_WINDOW_S
            and haversine_m(points[first], points[last]) / window < STANDING_SPEED_M_S
        )
        moving[index] = not is_standing
