"""Erkennt Intervalle an den aufgezeichneten Runden, z. B. 4 × 4 Minuten.

Funktioniert nur, wenn die Uhr die Abschnitte als Runden speichert, wie bei geplanten
Trainings. Die Schwellenwerte sind Heuristiken und an eigenen Läufen erprobt.
"""

from dataclasses import dataclass
from statistics import median
from typing import Any

# Kürzere Runden entstehen durch doppeltes Drücken und sagen nichts über das Tempo.
MIN_LAP_S, MIN_LAP_M = 5, 10
# Um so viel langsamer müssen die Pausen im Mittel sein. Hügel ergeben weniger.
MIN_PACE_RATIO = 1.2
MIN_BLOCKS, MAX_BLOCKS = 2, 20
MIN_WORK_S, MIN_REST_S = 30, 20
# So stark dürfen sich die Abschnitte in der Länge unterscheiden.
MAX_WORK_SPREAD, MAX_REST_SPREAD = 1.25, 1.5


@dataclass(frozen=True)
class _Block:
    is_fast: bool
    seconds: float


def find_intervals(laps: list[dict[str, Any]]) -> dict[str, int] | None:
    """Anzahl und Dauer der schnellen Abschnitte und der Pausen, sonst None."""
    used = [lap for lap in laps if _is_used(lap)]
    limit = _pace_limit(used)
    if limit is None:
        return None

    blocks = _merge(used, limit)
    # Davor wird eingelaufen. Danach kann das Auslaufen fehlen.
    if blocks[0].is_fast:
        return None
    work = [block.seconds for block in blocks if block.is_fast]
    last_fast = max(index for index, block in enumerate(blocks) if block.is_fast)
    rest = [block.seconds for block in blocks[1:last_fast] if not block.is_fast]
    if not MIN_BLOCKS <= len(work) <= MAX_BLOCKS:
        return None
    if min(work) < MIN_WORK_S or min(rest) < MIN_REST_S:
        return None
    if max(work) > MAX_WORK_SPREAD * min(work) or max(rest) > MAX_REST_SPREAD * min(rest):
        return None
    return {
        "count": len(work),
        "work_s": _rounded(median(work)),
        "rest_s": _rounded(median(rest)),
    }


def group_laps(laps: list[dict[str, Any]]) -> list[tuple[bool, list[dict[str, Any]]]] | None:
    """Runden als schnelle Abschnitte und Pausen dazwischen, für die Anzeige (US-07).

    Je Abschnitt: ob er schnell war und seine Runden. None, wenn keine Intervalle zu
    erkennen sind. Sehr kurze Runden zählen zum Abschnitt davor, damit keine Zeit fehlt.
    """
    if find_intervals(laps) is None:
        return None
    limit = _pace_limit([lap for lap in laps if _is_used(lap)])
    assert limit is not None
    groups: list[tuple[bool, list[dict[str, Any]]]] = []
    for lap in laps:
        if _is_used(lap):
            is_fast = lap["moving_time_s"] / lap["distance_m"] < limit
        else:
            # Ganz am Anfang wird noch eingelaufen.
            is_fast = groups[-1][0] if groups else False
        if groups and groups[-1][0] == is_fast:
            groups[-1][1].append(lap)
        else:
            groups.append((is_fast, [lap]))
    return groups


def _is_used(lap: dict[str, Any]) -> bool:
    return lap["moving_time_s"] >= MIN_LAP_S and lap["distance_m"] >= MIN_LAP_M


def _pace(laps: list[dict[str, Any]]) -> float:
    """Sekunden pro Meter über alle Runden zusammen."""
    return sum(lap["moving_time_s"] for lap in laps) / sum(lap["distance_m"] for lap in laps)


def _pace_limit(laps: list[dict[str, Any]]) -> float | None:
    """Pace zwischen schnellen und langsamen Runden, None ohne deutlichen Unterschied."""
    ordered = sorted(laps, key=lambda lap: lap["moving_time_s"] / lap["distance_m"])
    limit, best_gap = None, 0.0
    for index in range(1, len(ordered)):
        fast, slow = ordered[:index], ordered[index:]
        gap = _pace(slow[:1]) - _pace(fast[-1:])
        # Getrennt wird an der größten Lücke, nicht irgendwo in einer Gruppe.
        if gap > best_gap:
            best_gap = gap
            is_clear = _pace(slow) / _pace(fast) >= MIN_PACE_RATIO
            limit = (_pace(slow[:1]) + _pace(fast[-1:])) / 2 if is_clear else None
    return limit


def _merge(laps: list[dict[str, Any]], limit: float) -> list[_Block]:
    """Fasst aufeinanderfolgende gleich schnelle Runden zusammen."""
    blocks: list[_Block] = []
    for lap in laps:
        is_fast = lap["moving_time_s"] / lap["distance_m"] < limit
        seconds = lap["moving_time_s"]
        if blocks and blocks[-1].is_fast == is_fast:
            seconds += blocks.pop().seconds
        blocks.append(_Block(is_fast, seconds))
    return blocks


def _rounded(seconds: float) -> int:
    """Ab 2 Minuten auf halbe Minuten, darunter auf 10 Sekunden."""
    step = 30 if seconds >= 120 else 10
    return step * round(seconds / step)
