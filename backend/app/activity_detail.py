"""Ein Lauf im Detail (US-07): Verläufe, Splits, Abschnitte, Höhenmeter, Kadenz und Pausen.

Alles wird aus den gespeicherten Messpunkten berechnet, siehe
app/activity_import/details.py. Die Strecke enthält wie in den Listen keine Koordinaten,
nur die Lage der Punkte zueinander. Nichts davon geht an die KI.

Die Schwellenwerte sind Heuristiken, an eigenen Läufen mit der Anzeige der Uhr verglichen.
"""

import bisect
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from app.activity_import.intervals import MIN_LAP_M, MIN_LAP_S, group_laps
from app.activity_import.track import EARTH_RADIUS_M

# Etwa so viele Punkte bekommen Diagramme und Strecke. Mehr ist auf keinem Bildschirm zu sehen.
SAMPLE_COUNT = 400
MIN_STEP_M = 10
# Die Pace wird über so viele Meter davor und danach gemittelt, sonst zittert die Kurve.
PACE_HALF_WINDOW_M = 100
# Langsamer ist es Gehen oder Stehen. Dort zeigt die Kurve eine Lücke.
MAX_PACE_S_PER_KM = 15 * 60
# Kleinere Änderungen der Höhe sind Messrauschen und zählen nicht als Höhenmeter.
ELEVATION_THRESHOLD_M = 3
SPLIT_M = 1000
# Ein Rest unter dieser Länge ist kein eigener Split.
MIN_LAST_SPLIT_M = 10
# Runden der Uhr, die so nah an einem Kilometer liegen, sind automatische Kilometerrunden
# und zeigen nichts anderes als die Splits.
AUTO_LAP_TOLERANCE_M = 5
# Längere Seite der Strecke in Einheiten, wie bei der Streckenform in Listen.
ROUTE_SIZE = 100.0

SegmentKind = Literal["warmup", "work", "rest", "cooldown", "lap"]


@dataclass(frozen=True)
class Sample:
    """Ein Punkt der Verläufe. Fehlt ein Wert in den Messpunkten, ist er None."""

    distance_m: float
    # Zeit seit dem Start ohne Pausen.
    moving_time_s: float
    hr: float | None
    pace_s_per_km: float | None
    altitude_m: float | None
    cadence_spm: float | None
    # Lage in der Strecke, siehe Detail.route_size.
    x: float | None
    y: float | None
    # Nur für die Karte im Browser (US-19), None ohne Strecke.
    lat: float | None = None
    lon: float | None = None


@dataclass(frozen=True)
class Segment:
    """Ein Kilometer oder ein Abschnitt aus den Runden der Uhr."""

    distance_m: float
    moving_time_s: float
    avg_hr: float | None
    # Höhe am Ende minus Höhe am Anfang.
    elevation_m: float | None
    avg_cadence_spm: float | None = None
    kind: SegmentKind | None = None

    @property
    def pace_s_per_km(self) -> float:
        return self.moving_time_s / self.distance_m * 1000


@dataclass(frozen=True)
class Pause:
    distance_m: float
    duration_s: float


@dataclass(frozen=True)
class Detail:
    samples: list[Sample]
    # Breite und Höhe der Strecke. None ohne GPS.
    route_size: tuple[float, float] | None
    splits: list[Segment]
    # None, wenn die Runden nichts zeigen, was die Splits nicht schon zeigen.
    segments: list[Segment] | None
    pauses: list[Pause]
    max_hr: int | None
    # Von der Uhr, wenn sie es gespeichert hat, sonst aus den Messpunkten.
    avg_cadence_spm: int | None
    # Von der Uhr, wenn sie es gemessen hat, sonst aus der Höhe der Messpunkte.
    elevation_gain_m: float | None
    elevation_loss_m: float | None


EMPTY = Detail([], None, [], None, [], None, None, None, None)


@dataclass(frozen=True)
class _Track:
    """Messpunkte mit Distanz, nach der Zeit geordnet."""

    times: list[float]
    moving: list[float]
    distances: list[float]
    hr: list[float | None]
    altitude: list[float | None]
    cadence: list[float | None]
    lat: list[float | None]
    lon: list[float | None]
    pauses: list[tuple[float, float]]
    # Messpunkte mit Wert je Reihe, siehe value_at.
    _known: dict[int, tuple[list[float], list[float]]] = field(default_factory=dict)

    @property
    def total_m(self) -> float:
        return self.distances[-1]

    def moving_at(self, distance: float) -> float:
        return _interpolate(self.distances, self.moving, distance)

    def distance_at_time(self, time: float) -> float:
        return _interpolate(self.times, self.distances, time)

    def mean_in(self, values: Sequence[float | None], low: float, high: float) -> float | None:
        """Mittelwert der Messpunkte zwischen zwei Distanzen."""
        first = bisect.bisect_left(self.distances, low)
        last = bisect.bisect_right(self.distances, high)
        found = [value for value in values[first:last] if value is not None]
        return sum(found) / len(found) if found else None

    def value_at(self, values: Sequence[float | None], distance: float) -> float | None:
        """Zwischen den nächsten Messpunkten mit Wert."""
        key = id(values)
        if key not in self._known:
            pairs = [(d, v) for d, v in zip(self.distances, values) if v is not None]
            self._known[key] = ([d for d, _ in pairs], [v for _, v in pairs])
        known_distances, known_values = self._known[key]
        if not known_distances:
            return None
        return _interpolate(known_distances, known_values, distance)


def build_detail(data: dict[str, Any] | None) -> Detail:
    """Detail aus den gespeicherten Messpunkten. Ohne Messpunkte mit Distanz bleibt es leer."""
    track = _track(data) if data else None
    if track is None:
        return EMPTY
    samples, route_size = _samples(track)
    heart_rates = [value for value in track.hr if value is not None]
    cadences = [value for value in track.cadence if value is not None]
    gain, loss = _watch_elevation(data or {}) or _elevation(track.altitude)
    return Detail(
        samples=samples,
        route_size=route_size,
        splits=_splits(track),
        segments=_segments(track, (data or {}).get("laps", [])),
        pauses=[
            Pause(round(track.distance_at_time(begin), 1), round(end - begin, 1))
            for begin, end in track.pauses
        ],
        max_hr=round(max(heart_rates)) if heart_rates else None,
        avg_cadence_spm=_average_cadence(data or {}, cadences),
        elevation_gain_m=gain,
        elevation_loss_m=loss,
    )


def _track(data: dict[str, Any]) -> _Track | None:
    pauses = [(begin, end) for begin, end in data.get("pauses", [])]
    rows = [
        row
        for row in zip(
            data["time_s"],
            data["distance_m"],
            data["hr"],
            data["altitude_m"],
            data["lat"],
            data["lon"],
            # Fehlt bei Läufen, die vor der Kadenz importiert wurden.
            data.get("cadence_spm") or [None] * len(data["time_s"]),
        )
        if row[0] is not None and row[1] is not None
    ]
    if len(rows) < 2:
        return None
    distances: list[float] = []
    for _, distance, *_ in rows:
        # Die Distanz kann durch Rundung minimal zurückspringen.
        distances.append(max(distance, distances[-1]) if distances else distance)
    # Gezählt wird ab dem ersten Punkt.
    start = distances[0]
    distances = [distance - start for distance in distances]
    if distances[-1] < MIN_STEP_M:
        return None
    times = [row[0] for row in rows]
    return _Track(
        times=times,
        moving=[time - _paused_before(time, pauses) for time in times],
        distances=distances,
        hr=[row[2] or None for row in rows],
        altitude=[row[3] for row in rows],
        lat=[row[4] for row in rows],
        lon=[row[5] for row in rows],
        cadence=[row[6] or None for row in rows],
        pauses=pauses,
    )


def _paused_before(time: float, pauses: list[tuple[float, float]]) -> float:
    return sum(max(0.0, min(end, time) - begin) for begin, end in pauses if begin < time)


def _samples(track: _Track) -> tuple[list[Sample], tuple[float, float] | None]:
    step = max(MIN_STEP_M, track.total_m / SAMPLE_COUNT)
    count = math.floor(track.total_m / step)
    distances = [index * step for index in range(count + 1)]
    if track.total_m - distances[-1] > step / 2:
        distances.append(track.total_m)
    positions = _positions(track, distances)
    samples = []
    for index, distance in enumerate(distances):
        low, high = distance - step / 2, distance + step / 2
        hr = track.mean_in(track.hr, low, high) or track.value_at(track.hr, distance)
        altitude = track.mean_in(track.altitude, low, high)
        if altitude is None:
            altitude = track.value_at(track.altitude, distance)
        cadence = track.mean_in(track.cadence, low, high)
        x, y = positions[index] if positions else (None, None)
        lat = track.value_at(track.lat, distance) if positions else None
        lon = track.value_at(track.lon, distance) if positions else None
        samples.append(
            Sample(
                distance_m=round(distance, 1),
                moving_time_s=round(track.moving_at(distance), 1),
                hr=_rounded(hr, 0),
                pace_s_per_km=_rounded(_pace_at(track, distance), 0),
                altitude_m=_rounded(altitude, 1),
                cadence_spm=_rounded(cadence, 0),
                x=x,
                y=y,
                # Fünf Stellen sind etwa ein Meter.
                lat=_rounded(lat, 5),
                lon=_rounded(lon, 5),
            )
        )
    size = _route_size(positions) if positions else None
    return samples, size


def _pace_at(track: _Track, distance: float) -> float | None:
    low = max(0.0, distance - PACE_HALF_WINDOW_M)
    high = min(track.total_m, distance + PACE_HALF_WINDOW_M)
    if high - low < MIN_STEP_M:
        return None
    pace = (track.moving_at(high) - track.moving_at(low)) / (high - low) * 1000
    return pace if 0 < pace <= MAX_PACE_S_PER_KM else None


def _positions(track: _Track, distances: list[float]) -> list[tuple[float, float]] | None:
    """Lage der Punkte in einem Rechteck, dessen längere Seite ROUTE_SIZE lang ist."""
    known = [
        (distance, lat, lon)
        for distance, lat, lon in zip(track.distances, track.lat, track.lon)
        if lat is not None and lon is not None
    ]
    if len(known) < 2:
        return None
    middle = math.radians(sum(lat for _, lat, _ in known) / len(known))
    meters_per_degree = math.pi * EARTH_RADIUS_M / 180
    known_distances = [distance for distance, _, _ in known]
    xs = [lon * meters_per_degree * math.cos(middle) for _, _, lon in known]
    # y zeigt wie in SVG nach unten.
    ys = [-lat * meters_per_degree for _, lat, _ in known]
    points = [
        (_interpolate(known_distances, xs, distance), _interpolate(known_distances, ys, distance))
        for distance in distances
    ]
    left, top = min(x for x, _ in points), min(y for _, y in points)
    extent = max(max(x for x, _ in points) - left, max(y for _, y in points) - top)
    # Darunter ist es keine Strecke, sondern GPS-Rauschen, z. B. auf dem Laufband.
    if extent < 50:
        return None
    scale = ROUTE_SIZE / extent
    return [(round((x - left) * scale, 1), round((y - top) * scale, 1)) for x, y in points]


def _route_size(positions: list[tuple[float, float]]) -> tuple[float, float]:
    return max(x for x, _ in positions), max(y for _, y in positions)


def _splits(track: _Track) -> list[Segment]:
    bounds = [float(distance) for distance in range(0, int(track.total_m) + 1, SPLIT_M)]
    if track.total_m - bounds[-1] >= MIN_LAST_SPLIT_M:
        bounds.append(track.total_m)
    return [_segment(track, low, high) for low, high in zip(bounds, bounds[1:])]


def _segment(track: _Track, low: float, high: float, kind: SegmentKind | None = None) -> Segment:
    start, end = track.value_at(track.altitude, low), track.value_at(track.altitude, high)
    return Segment(
        distance_m=round(high - low, 1),
        moving_time_s=round(track.moving_at(high) - track.moving_at(low), 1),
        avg_hr=_rounded(track.mean_in(track.hr, low, high), 0),
        elevation_m=_rounded(end - start, 0) if start is not None and end is not None else None,
        avg_cadence_spm=_rounded(track.mean_in(track.cadence, low, high), 0),
        kind=kind,
    )


def _segments(track: _Track, laps: list[dict[str, Any]]) -> list[Segment] | None:
    """Abschnitte nach den Runden der Uhr: Intervalle oder selbst gedrückte Runden."""
    groups = group_laps(laps)
    if groups is not None:
        return _interval_segments(track, groups)
    used = [
        lap for lap in laps if lap["moving_time_s"] >= MIN_LAP_S and lap["distance_m"] >= MIN_LAP_M
    ]
    if len(used) < 2 or all(
        abs(lap["distance_m"] - SPLIT_M) <= AUTO_LAP_TOLERANCE_M for lap in used[:-1]
    ):
        return None
    return [_lap_segment(track, [lap], "lap") for lap in used]


def _interval_segments(
    track: _Track, groups: list[tuple[bool, list[dict[str, Any]]]]
) -> list[Segment]:
    last_fast = max(index for index, (is_fast, _) in enumerate(groups) if is_fast)
    segments = []
    for index, (is_fast, laps) in enumerate(groups):
        kind: SegmentKind
        if is_fast:
            kind = "work"
        elif index == 0:
            kind = "warmup"
        elif index > last_fast:
            kind = "cooldown"
        else:
            kind = "rest"
        segments.append(_lap_segment(track, laps, kind))
    return segments


def _lap_segment(track: _Track, laps: list[dict[str, Any]], kind: SegmentKind) -> Segment:
    """Zeit und Distanz wie von der Uhr, Puls und Höhe aus den Messpunkten."""
    first, last = laps[0], laps[-1]
    low = track.distance_at_time(first["start_s"])
    high = track.distance_at_time(last["start_s"] + _elapsed(last, track))
    measured = _segment(track, low, high, kind)
    hr_laps = [lap for lap in laps if lap.get("avg_hr")]
    avg_hr = (
        sum(lap["avg_hr"] * lap["moving_time_s"] for lap in hr_laps)
        / sum(lap["moving_time_s"] for lap in hr_laps)
        if hr_laps
        else measured.avg_hr
    )
    return Segment(
        distance_m=round(sum(lap["distance_m"] for lap in laps), 1),
        moving_time_s=round(sum(lap["moving_time_s"] for lap in laps), 1),
        avg_hr=_rounded(avg_hr, 0),
        elevation_m=measured.elevation_m,
        avg_cadence_spm=measured.avg_cadence_spm,
        kind=kind,
    )


def _elapsed(lap: dict[str, Any], track: _Track) -> float:
    """Dauer einer Runde einschließlich Pausen, damit ihr Ende stimmt."""
    start = lap["start_s"]
    end = start + lap["moving_time_s"]
    # Pausen in der Runde verschieben ihr Ende nach hinten.
    for begin, finish in track.pauses:
        if start <= begin < end:
            end += finish - begin
    return end - start


def _average_cadence(data: dict[str, Any], cadences: list[float]) -> int | None:
    """Ø Kadenz wie auf der Uhr. Aus den Messpunkten liegt sie etwas höher, weil dort
    Stehen ohne Kadenz nicht mitzählt."""
    watch = data.get("avg_cadence_spm")
    if watch is not None:
        return round(watch)
    return round(sum(cadences) / len(cadences)) if cadences else None


def elevation_gain(data: dict[str, Any]) -> float | None:
    """Höhenmeter bergauf eines Laufs, wie auf seiner Seite im Detail (US-14)."""
    gain, _ = _watch_elevation(data) or _elevation(data.get("altitude_m") or [])
    return gain


def _watch_elevation(data: dict[str, Any]) -> tuple[float, float] | None:
    """Höhenmeter, wie die Uhr sie gemessen hat. Mit Barometer genauer als aus der Höhe."""
    gain, loss = data.get("ascent_m"), data.get("descent_m")
    return (gain, loss) if gain is not None and loss is not None else None


def _elevation(altitudes: list[float | None]) -> tuple[float | None, float | None]:
    """Höhenmeter bergauf und bergab, von Wendepunkt zu Wendepunkt.

    Gewendet hat die Strecke erst, wenn es ELEVATION_THRESHOLD_M zurückgeht. Kleineres
    Auf und Ab ist Messrauschen.
    """
    known = [altitude for altitude in altitudes if altitude is not None]
    if len(known) < 2:
        return None, None
    gain = loss = 0.0
    turn = extreme = known[0]
    rising: bool | None = None
    for altitude in known[1:]:
        if rising is None:
            if abs(altitude - turn) >= ELEVATION_THRESHOLD_M:
                rising, extreme = altitude > turn, altitude
        elif (altitude > extreme) == rising and altitude != extreme:
            extreme = altitude
        elif abs(altitude - extreme) >= ELEVATION_THRESHOLD_M:
            if rising:
                gain += extreme - turn
            else:
                loss += turn - extreme
            turn, extreme, rising = extreme, altitude, not rising
    if rising:
        gain += extreme - turn
    elif rising is False:
        loss += turn - extreme
    return round(gain), round(loss)


def _interpolate(xs: Sequence[float], ys: Sequence[float], x: float) -> float:
    """Linear zwischen den Nachbarn. xs ist aufsteigend, gleiche Werte sind erlaubt."""
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    index = bisect.bisect_left(xs, x)
    x0, x1 = xs[index - 1], xs[index]
    if x1 == x0:
        return ys[index]
    return ys[index - 1] + (ys[index] - ys[index - 1]) * (x - x0) / (x1 - x0)


def _rounded(value: float | None, digits: int) -> float | None:
    if value is None:
        return None
    return float(round(value)) if digits == 0 else round(value, digits)
