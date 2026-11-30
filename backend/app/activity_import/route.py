"""Vereinfachte Streckenform für die Anzeige in Listen.

Die Form wird beim Import einmal berechnet und gespeichert, damit Listen nicht
alle Messpunkte laden müssen. Sie enthält keine Koordinaten, sondern nur die
Lage der Punkte zueinander in einem Quadrat.
"""

import math
from typing import Any

from app.activity_import.track import EARTH_RADIUS_M

RoutePoint = tuple[float, float]

# Kantenlänge des Quadrats, in dem die Form liegt. y zeigt wie in SVG nach unten.
SIZE = 100.0
# Darunter ist es keine Strecke, sondern GPS-Rauschen (z. B. auf dem Laufband).
MIN_EXTENT_M = 50
# Abweichung, bis zu der Punkte weggelassen werden, in Einheiten des Quadrats.
TOLERANCE = 0.7
MAX_INPUT_POINTS = 800


def route_from_details(data: dict[str, Any]) -> list[RoutePoint]:
    """Streckenform aus gespeicherten Messpunkten, leer bei Läufen ohne GPS."""
    return simplify_route(
        [
            (lat, lon)
            for lat, lon in zip(data["lat"], data["lon"])
            if lat is not None and lon is not None
        ]
    )


def simplify_route(coordinates: list[tuple[float, float]]) -> list[RoutePoint]:
    """Vereinfacht eine Strecke aus (Breite, Länge) und legt sie ins Quadrat."""
    if len(coordinates) < 2:
        return []

    step = max(1, math.ceil(len(coordinates) / MAX_INPUT_POINTS))
    sampled = coordinates[::step]
    if sampled[-1] != coordinates[-1]:
        sampled.append(coordinates[-1])

    # Längengrade liegen je nach Breite unterschiedlich weit auseinander. Ohne
    # diese Korrektur wären die Strecken in die Breite gezogen.
    middle = math.radians(sum(lat for lat, _ in sampled) / len(sampled))
    meters_per_degree = math.pi * EARTH_RADIUS_M / 180
    flat = [
        (lon * meters_per_degree * math.cos(middle), -lat * meters_per_degree)
        for lat, lon in sampled
    ]
    left, top = min(x for x, _ in flat), min(y for _, y in flat)
    width, height = max(x for x, _ in flat) - left, max(y for _, y in flat) - top
    extent = max(width, height)
    if extent < MIN_EXTENT_M:
        return []

    scale = SIZE / extent
    margin_x, margin_y = (SIZE - width * scale) / 2, (SIZE - height * scale) / 2
    points = [((x - left) * scale + margin_x, (y - top) * scale + margin_y) for x, y in flat]
    return [(round(x, 1), round(y, 1)) for x, y in _without_redundant(points)]


def _without_redundant(points: list[RoutePoint]) -> list[RoutePoint]:
    """Lässt Punkte weg, die kaum von der Verbindungslinie abweichen (Douglas-Peucker)."""
    keep = {0, len(points) - 1}
    open_sections = [(0, len(points) - 1)]
    while open_sections:
        first, last = open_sections.pop()
        farthest, distance = first, TOLERANCE
        for index in range(first + 1, last):
            candidate = _distance_to_line(points[index], points[first], points[last])
            if candidate > distance:
                farthest, distance = index, candidate
        if farthest != first:
            keep.add(farthest)
            open_sections += [(first, farthest), (farthest, last)]
    return [points[index] for index in sorted(keep)]


def _distance_to_line(point: RoutePoint, start: RoutePoint, end: RoutePoint) -> float:
    dx, dy = end[0] - start[0], end[1] - start[1]
    length_squared = dx * dx + dy * dy
    if length_squared == 0:
        return math.dist(point, start)
    share = ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy) / length_squared
    share = min(1.0, max(0.0, share))
    return math.dist(point, (start[0] + share * dx, start[1] + share * dy))
