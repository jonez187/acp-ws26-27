"""Wie anstrengend ein Lauf war, als kompakte Werte aus den Messpunkten.

Ob ein Lauf als hart gilt, hängt von der maximalen Herzfrequenz und den übrigen Läufen
ab und wird deshalb erst für die Empfehlung bestimmt (siehe app/coach/training.py).
Hier entsteht nur, was dafür gebraucht wird, damit die großen Messpunkte nicht bei
jedem Aufruf gelesen werden müssen.
"""

from collections import defaultdict
from typing import Any

from app.activity_import.intervals import find_intervals, group_laps

# Erhöhen, wenn sich die Werte ändern. Dann werden sie für alle Läufe neu berechnet.
EFFORT_VERSION = 3

# Dauer des schnellsten Abschnitts. Durch Lücken in der Aufzeichnung kann er etwas
# länger werden, aber nicht beliebig.
WINDOW_S = 120
MAX_WINDOW_S = 150
# Schneller als der Weltrekord über 1000 m, das ist ein Messfehler.
MIN_PACE_S_PER_KM = 130
# Ein Messpunkt steht höchstens für so viele Sekunden, damit Lücken nicht zählen.
MAX_GAP_S = 10


def effort_from_details(data: dict[str, Any]) -> dict[str, Any]:
    """Sekunden pro Herzfrequenz, Pace der schnellsten 2 Minuten und Intervalle."""
    times, heart_rates, pauses = data["time_s"], data["hr"], data["pauses"]
    hr_seconds: dict[int, float] = defaultdict(float)
    measured = 0.0
    for index in range(1, len(times)):
        if any(begin <= times[index - 1] < end for begin, end in pauses):
            continue
        seconds = min(times[index] - times[index - 1], MAX_GAP_S)
        measured += seconds
        if heart_rates[index]:
            hr_seconds[heart_rates[index]] += seconds
    return {
        "version": EFFORT_VERSION,
        "measured_s": round(measured, 1),
        # JSON kennt nur Texte als Schlüssel.
        "hr_seconds": {str(hr): round(hr_seconds[hr], 1) for hr in sorted(hr_seconds)},
        "best_pace_s_per_km": _best_pace(times, data["distance_m"]),
        "intervals": find_intervals(data["laps"]),
        "work_hr": _work_hr(data),
    }


def _work_hr(data: dict[str, Any]) -> int | None:
    """Mittlerer Puls in der zweiten Hälfte der letzten beiden schnellen Abschnitte (US-34).

    Davor steigt er noch: Er folgt der Belastung mit Verzögerung und bei den ersten
    Abschnitten langsamer. Deshalb sagt erst das Ende, ob es Schwelle oder VO2max war.
    """
    work = [laps for is_fast, laps in group_laps(data["laps"]) or [] if is_fast]
    found: list[float] = []
    for laps in work[-2:]:
        begin, end = laps[0]["start_s"], laps[-1]["start_s"] + laps[-1]["moving_time_s"]
        found += [
            hr
            for time, hr in zip(data["time_s"], data["hr"])
            if hr and (begin + end) / 2 <= time <= end
        ]
    return round(sum(found) / len(found)) if found else None


def _best_pace(times: list[float], distances: list[float | None]) -> float | None:
    points = [
        (time, distance) for time, distance in zip(times, distances) if distance is not None
    ]
    best: float | None = None
    end = 0
    for start_time, start_distance in points:
        while end < len(points) and points[end][0] - start_time < WINDOW_S:
            end += 1
        if end == len(points):
            break
        seconds, meters = points[end][0] - start_time, points[end][1] - start_distance
        if seconds > MAX_WINDOW_S or meters <= 0:
            continue
        pace = seconds / meters * 1000
        if pace >= MIN_PACE_S_PER_KM and (best is None or pace < best):
            best = pace
    return None if best is None else round(best, 1)
