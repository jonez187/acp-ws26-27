"""Erkennung von Intervallen an den Runden (US-16)."""

from typing import Any

import pytest

from app.activity_import.intervals import find_intervals

Lap = tuple[float, float]

# Sekunden und Pace in Sekunden pro Kilometer.
EASY_KM: Lap = (350, 350)
WARM_UP, COOL_DOWN = [EASY_KM, (100, 350)], [EASY_KM, (40, 340)]


def laps(*specs: Lap) -> list[dict[str, Any]]:
    return [
        {"moving_time_s": seconds, "distance_m": seconds / pace * 1000}
        for seconds, pace in specs
    ]


def session(
    count: int, work: float, rest: float, fast: float = 240, slow: float = 400
) -> list[Lap]:
    specs: list[Lap] = []
    for index in range(count):
        specs += [(work, fast)] + ([(rest, slow)] if index < count - 1 else [])
    return specs


@pytest.mark.parametrize(
    ("count", "work", "rest"),
    [(4, 240, 180), (3, 480, 180), (5, 180, 120), (2, 1200, 300), (10, 60, 60), (20, 30, 20)],
)
def test_structure_is_found(count: int, work: int, rest: int) -> None:
    found = find_intervals(laps(*WARM_UP, *session(count, work, rest), *COOL_DOWN))

    assert found == {"count": count, "work_s": work, "rest_s": rest}


def test_blocks_split_by_automatic_kilometer_laps_are_merged() -> None:
    """8 Minuten bestehen aus einem schnellen Kilometer und dem Rest."""
    block: list[Lap] = [(262, 262), (218, 262)]
    specs = [*WARM_UP, *block, (170, 380), *block, (170, 380), *block, *COOL_DOWN]

    assert find_intervals(laps(*specs)) == {"count": 3, "work_s": 480, "rest_s": 180}


def test_rest_split_into_laps_is_merged() -> None:
    specs = [*WARM_UP, (240, 240), (90, 400), (90, 420), (240, 240), *COOL_DOWN]

    assert find_intervals(laps(*specs)) == {"count": 2, "work_s": 240, "rest_s": 180}


def test_tiny_laps_are_ignored() -> None:
    """Entstehen, wenn die Runde doppelt gedrückt wird."""
    specs = [*WARM_UP, (240, 240), (3, 100), (180, 400), (240, 240), (4.9, 900), *COOL_DOWN]

    assert find_intervals(laps(*specs)) == {"count": 2, "work_s": 240, "rest_s": 180}


def test_laps_without_distance_are_ignored() -> None:
    found = find_intervals(
        laps(*WARM_UP, (240, 240), (180, 400), (240, 240))
        + [{"moving_time_s": 60, "distance_m": 0}]
    )

    assert found == {"count": 2, "work_s": 240, "rest_s": 180}


def test_cool_down_may_be_missing() -> None:
    assert find_intervals(laps(*WARM_UP, *session(4, 240, 180)))


@pytest.mark.parametrize(
    "specs",
    [
        [],
        [EASY_KM],
        [(350 + index, 350 + index) for index in range(10)],  # gleichmäßiger Dauerlauf
        [(330, 330), (390, 390), (330, 330), (385, 385), (330, 330)],  # hügelig
        [EASY_KM, EASY_KM, (290, 290), (290, 290)],  # schnelles Ende, nur ein Abschnitt
        session(4, 240, 180),  # ohne Einlaufen
        [*WARM_UP, (240, 240), (180, 400), (320, 240), *COOL_DOWN],  # ungleich lang
        [*WARM_UP, *session(3, 25, 60), *COOL_DOWN],  # zu kurz
        [*WARM_UP, *session(3, 60, 15), *COOL_DOWN],  # Pausen zu kurz
        [*WARM_UP, *session(21, 60, 60), *COOL_DOWN],  # zu viele
        [*WARM_UP, (240, 240), (60, 400), (240, 240), (120, 400), (240, 240)],  # Pausen ungleich
    ],
)
def test_no_intervals(specs: list[Lap]) -> None:
    assert find_intervals(laps(*specs)) is None


@pytest.mark.parametrize(("slow", "expected"), [(288.1, True), (287.9, False)])
def test_breaks_must_be_clearly_slower(slow: float, expected: bool) -> None:
    specs = [(300, slow), *session(3, 240, 180, fast=240, slow=slow), (300, slow)]

    assert bool(find_intervals(laps(*specs))) is expected


@pytest.mark.parametrize(
    ("work", "rest", "expected"),
    [
        (238, 178, (240, 180)),
        (250, 165, (240, 180)),
        (256, 164, (270, 150)),
        (94, 86, (90, 90)),
        (119, 121, (120, 120)),
    ],
)
def test_durations_are_rounded(work: float, rest: float, expected: tuple[int, int]) -> None:
    found = find_intervals(laps(*WARM_UP, *session(4, work, rest), *COOL_DOWN))

    assert found and (found["work_s"], found["rest_s"]) == expected


def test_one_longer_block_does_not_change_the_structure() -> None:
    work, long_work, rest, long_rest = (200, 240), (250, 240), (100, 400), (150, 400)
    specs = [*WARM_UP, work, rest, work, long_rest, long_work, rest, work, *COOL_DOWN]

    assert find_intervals(laps(*specs)) == {"count": 4, "work_s": 210, "rest_s": 100}


def test_spread_of_work_is_allowed_up_to_a_quarter() -> None:
    def found(longest: float) -> bool:
        specs = [*WARM_UP, (200, 240), (180, 400), (longest, 240), *COOL_DOWN]
        return find_intervals(laps(*specs)) is not None

    assert found(250)
    assert not found(251)


def test_spread_of_breaks_is_allowed_up_to_a_half() -> None:
    def found(longest: float) -> bool:
        work: Lap = (240, 240)
        specs = [*WARM_UP, work, (100, 400), work, (longest, 400), work, *COOL_DOWN]
        return find_intervals(laps(*specs)) is not None

    assert found(150)
    assert not found(151)
