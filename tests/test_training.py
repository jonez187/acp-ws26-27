"""Einordnung der Läufe als hart, lang, locker oder unklar (US-09)."""

from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any

import pytest

from app.activity_import.details import ActivityDetails, Lap, SamplePoint
from app.activity_import.effort import effort_from_details
from app.coach.training import (
    History,
    Intervals,
    Run,
    as_sessions,
    classify_runs,
    measured_max_hr,
)
from app.coach.zones import Zones, current_zones

START = datetime(2026, 11, 2, 8, 0, tzinfo=timezone.utc)
DAY = date(2026, 12, 1)


def details(
    points: list[SamplePoint], pauses: list[tuple[float, float]] | None = None
) -> dict[str, Any]:
    return ActivityDetails(points=points, pauses=pauses or []).to_json()


def steady(seconds: int, speed: float = 3, hr: float | None = 150, step: int = 1) -> list[SamplePoint]:
    return [
        SamplePoint(time_s=t, hr=hr, distance_m=t * speed) for t in range(0, seconds + 1, step)
    ]


# --- Werte aus den Messpunkten ---


def test_seconds_per_heart_rate() -> None:
    points = [SamplePoint(time_s=t, hr=140 if t <= 60 else 170) for t in range(101)]

    effort = effort_from_details(details(points))

    assert effort["hr_seconds"] == {"140": 60, "170": 40}
    assert effort["measured_s"] == 100


def test_points_without_heart_rate_count_as_measured_time_only() -> None:
    points = [SamplePoint(time_s=t, hr=140 if t <= 30 else None) for t in range(101)]

    effort = effort_from_details(details(points))

    assert effort["hr_seconds"] == {"140": 30}
    assert effort["measured_s"] == 100


def test_pauses_do_not_count() -> None:
    effort = effort_from_details(details(steady(100), pauses=[(20, 50)]))

    assert effort["hr_seconds"] == {"150": 70}
    assert effort["measured_s"] == 70


def test_pause_begins_and_ends_exactly() -> None:
    points = [
        SamplePoint(time_s=t, hr=140 if t <= 20 else 190 if t <= 50 else 150) for t in range(101)
    ]

    effort = effort_from_details(details(points, pauses=[(20, 50)]))

    assert effort["hr_seconds"] == {"140": 20, "150": 50}


def test_gap_in_recording_counts_ten_seconds_at_most() -> None:
    points = [SamplePoint(time_s=t, hr=150) for t in (0, 1, 2, 502, 503)]

    assert effort_from_details(details(points))["hr_seconds"] == {"150": 13}


def test_best_pace_is_taken_from_the_fastest_two_minutes() -> None:
    # 10 Minuten mit 3 m/s, dann genau 2 Minuten mit 5 m/s, danach wieder langsam.
    meters, points = 0.0, []
    for t in range(1201):
        points.append(SamplePoint(time_s=t, distance_m=meters))
        meters += 5 if 600 <= t < 720 else 3

    assert effort_from_details(details(points))["best_pace_s_per_km"] == 200


def test_one_fast_minute_is_diluted_to_two_minutes() -> None:
    meters, points = 0.0, []
    for t in range(1201):
        points.append(SamplePoint(time_s=t, distance_m=meters))
        meters += 5 if 600 <= t < 660 else 3

    assert effort_from_details(details(points))["best_pace_s_per_km"] == 250


def test_best_pace_with_sparse_points() -> None:
    assert effort_from_details(details(steady(600, 4, step=40)))["best_pace_s_per_km"] == 250


@pytest.mark.parametrize(
    "points",
    [
        steady(119),  # zu kurz
        steady(300, speed=0),  # kein Weg zurückgelegt
        steady(300, speed=8),  # schneller als möglich: Messfehler
        steady(600, step=200),  # Lücken länger als das Zeitfenster
    ],
)
def test_no_best_pace(points: list[SamplePoint]) -> None:
    assert effort_from_details(details(points))["best_pace_s_per_km"] is None


def test_points_without_distance_are_skipped() -> None:
    points = steady(600, speed=4)
    points[100] = SamplePoint(time_s=100, hr=150)

    assert effort_from_details(details(points))["best_pace_s_per_km"] == 250


# --- Hart oder nicht ---


@dataclass
class FakeRun:
    start_time: datetime = START
    avg_pace_s_per_km: float = 360
    effort: dict[str, Any] | None = None
    id: int = 1
    distance_m: float = 10_000
    moving_time_s: float = 3_000


def effort(
    hr_seconds: dict[int, float] | None = None,
    measured: float | None = None,
    best_pace: float | None = None,
) -> dict[str, Any]:
    seconds = hr_seconds or {}
    return {
        "hr_seconds": {str(hr): value for hr, value in seconds.items()},
        "measured_s": sum(seconds.values()) if measured is None else measured,
        "best_pace_s_per_km": best_pace,
    }


# Maximaler Puls 200 aus dem Profil: Zone 4 von 165 bis 180, hart über 172.
ZONES = current_zones(None, None, 200)


def is_hard(run: FakeRun) -> bool | None:
    return classify_runs([run], ZONES, timezone.utc)[-1].is_hard


def estimated_zones(runs: list[FakeRun]) -> Zones | None:
    return current_zones(None, None, measured_max_hr(runs), is_uncertain=True)


@pytest.mark.parametrize(
    ("high_seconds", "expected"), [(149, False), (150, True)]
)
def test_hard_from_15_percent_above_the_limit(high_seconds: float, expected: bool) -> None:
    assert is_hard(FakeRun(effort=effort({173: high_seconds, 140: 1000 - high_seconds}))) is expected


def test_only_the_upper_half_of_zone_4_and_zone_5_count_as_hard() -> None:
    assert is_hard(FakeRun(effort=effort({172: 1000}))) is False
    assert is_hard(FakeRun(effort=effort({173: 1000}))) is True

    # Eigene Zonen gelten statt der Prozente, hier hart über 165.
    own = current_zones([110, 140, 160, 170], "custom", 200)
    run = FakeRun(effort=effort({166: 1000}))
    assert classify_runs([run], own, timezone.utc)[0].is_hard is True


def test_with_estimated_zones_the_own_usual_heart_rate_counts_too() -> None:
    """US-34: Die Formel ergibt 200, wirklich sind es 180. Ein Tempolauf mit 160 ist dann hart."""
    easy = [
        FakeRun(START + timedelta(days=day), effort=effort({130: 2400}), id=day) for day in range(4)
    ]
    tempo = FakeRun(START + timedelta(days=5), effort=effort({130: 1200, 160: 1200}), id=5)
    too_high = current_zones(None, None, 200, is_uncertain=True)

    def hard(zones: Zones | None) -> list[int]:
        return [run.id for run in classify_runs([*easy, tempo], zones, timezone.utc) if run.is_hard]

    # Mittel aus 172 und 1,12 × 130.
    assert hard(too_high) == [5]
    # Einem eingetragenen Wert vertraut der Coach. Ganz ohne Zonen zählt nur der übliche Puls.
    assert hard(ZONES) == []
    assert hard(None) == [5]


def test_only_runs_harder_than_the_own_others_are_hard_training() -> None:
    """US-34: Wer immer mit hohem Puls läuft, strengt sich an, trainiert aber nicht gezielt hart."""

    def judged(easy_hr: int, thursday_hr: int) -> list[tuple[bool | None, bool]]:
        runs = [
            FakeRun(
                START + timedelta(days=7 * week + day),
                effort=effort({hr: 1800}),
                id=10 * week + day,
            )
            for week in range(3)
            for day, hr in ((1, easy_hr), (3, thursday_hr), (5, easy_hr))
        ]
        found = classify_runs(runs, ZONES, timezone.utc)
        return [(run.is_hard, run.is_hard_training) for run in found if run.id % 10 == 3]

    # Ein harter Dauerlauf zählt auch ohne Intervalle, schon beim ersten Mal.
    assert judged(140, 175) == [(True, True)] * 3
    assert judged(174, 176) == [(True, False)] * 3


@pytest.mark.parametrize(
    ("work_s", "work_hr", "uncertain", "focus"),
    [
        (240, 175, False, "threshold"),  # Schwelle trotz kurzer Abschnitte
        (360, 185, False, "vo2max"),
        (120, 175, False, None),  # Der Puls hinkt hinterher.
        (240, 160, False, None),  # Unter Zone 4 sagt er nichts.
        (240, 175, True, None),
    ],
)
def test_heart_rate_shows_the_kind_of_intervals(
    work_s: int, work_hr: int, uncertain: bool, focus: str | None
) -> None:
    found = {"count": 4, "work_s": work_s, "rest_s": 120}
    run = FakeRun(effort={**effort({150: 1000}), "intervals": found, "work_hr": work_hr})
    zones = current_zones(None, None, 200, uncertain)

    assert classify_runs([run], zones, timezone.utc)[0].focus == focus


@pytest.mark.parametrize(("measured", "expected"), [(1000, True), (1001, None)])
def test_heart_rate_is_needed_for_half_of_the_run(measured: float, expected: bool | None) -> None:
    assert is_hard(FakeRun(effort=effort({190: 500}, measured=measured))) is expected


def test_without_max_hr_the_highest_measured_value_counts() -> None:
    hard = FakeRun(START, effort=effort({190: 20, 165: 980}), id=1)
    easy = [
        FakeRun(START + timedelta(days=day), effort=effort({140: 1000}), id=1 + day)
        for day in (1, 2)
    ]

    runs = classify_runs([*easy, hard], estimated_zones([*easy, hard]), timezone.utc)

    # Mitte von Zone 4 bei 190 sind 163,5.
    assert [(run.id, run.is_hard) for run in runs] == [(1, True), (2, False), (3, False)]


def test_runner_who_never_runs_hard_is_not_classified_by_own_maximum() -> None:
    """Immer locker: Der höchste Wert 158 sagt nichts über das wahre Maximum."""
    runs = [
        FakeRun(START + timedelta(days=day), effort=effort({158: 20, 143: 980})) for day in range(3)
    ]

    assert [run.is_hard for run in classify_runs(runs, estimated_zones(runs), timezone.utc)] == [
        None
    ] * 3


@pytest.mark.parametrize(("highest", "expected"), [(167, None), (168, 168)])
def test_measured_max_hr_must_be_20_percent_above_usual(
    highest: int, expected: int | None
) -> None:
    runs = [FakeRun(effort=effort({140: 1000})) for _ in range(2)]
    runs.append(FakeRun(effort=effort({highest: 10, 135: 1000})))

    assert measured_max_hr(runs) == expected


def test_max_hr_from_profile_has_priority() -> None:
    hard = FakeRun(START, effort=effort({190: 20, 165: 980}))
    easy = [FakeRun(START - timedelta(days=day), effort=effort({140: 1000})) for day in (1, 2)]

    runs = [*easy, hard]
    assert classify_runs(runs, estimated_zones(runs), timezone.utc)[-1].is_hard is True
    assert classify_runs([*easy, hard], ZONES, timezone.utc)[-1].is_hard is False


def test_intervals_are_hard_whatever_the_heart_rate_says() -> None:
    run = FakeRun(effort={**effort({120: 1000}), "intervals": {"count": 4, "work_s": 240, "rest_s": 180}})

    classified = classify_runs([run], ZONES, timezone.utc)[0]

    assert classified.is_hard is True
    assert classified.intervals == Intervals(4, 240, 180)


def test_effort_contains_the_intervals_of_the_laps() -> None:
    laps = [Lap(0, 600, 1700), Lap(600, 240, 1000), Lap(840, 180, 450), Lap(1020, 240, 1000)]

    found = effort_from_details(ActivityDetails(points=steady(10), laps=laps).to_json())

    assert found["intervals"] == {"count": 2, "work_s": 240, "rest_s": 180}
    assert effort_from_details(details(steady(10)))["intervals"] is None


def test_effort_contains_the_heart_rate_at_the_end_of_the_fast_laps() -> None:
    laps = [Lap(0, 600, 1700), Lap(600, 240, 1000), Lap(840, 180, 450), Lap(1020, 240, 1000)]
    # In der ersten Hälfte der schnellen Runden steigt der Puls noch.
    points = [
        replace(point, hr=180 if 720 <= point.time_s <= 840 or point.time_s >= 1140 else 150)
        for point in steady(1260)
    ]

    assert effort_from_details(ActivityDetails(points=points, laps=laps).to_json())["work_hr"] == 180


@pytest.mark.parametrize(
    ("hr_seconds", "expected"),
    [
        ({220: 9, 185: 1, 140: 900}, 185),  # kurzer Ausreißer des Sensors
    ],
)
def test_measured_max_hr_must_be_held(hr_seconds: dict[int, float], expected: int | None) -> None:
    assert measured_max_hr([FakeRun(effort=effort(hr_seconds))]) == expected


def test_measured_max_hr_over_all_runs_not_summed_up() -> None:
    runs = [
        FakeRun(effort=effort({200: 5, 180: 20, 130: 900})),
        FakeRun(effort=effort({200: 5, 170: 20, 130: 900})),
        FakeRun(effort=None),
    ]

    assert measured_max_hr(runs) == 180


def pace_runs(*paces: float, best_pace: float | None, days_apart: int = 2) -> list[FakeRun]:
    """Läufe ohne Puls. Nur der letzte hat eine Angabe zu den schnellsten 2 Minuten."""
    runs = [
        FakeRun(START + timedelta(days=index * days_apart), pace, effort(), id=index)
        for index, pace in enumerate(paces)
    ]
    runs[-1].effort = effort(best_pace=best_pace)
    return runs


def last_is_hard(runs: list[FakeRun]) -> bool | None:
    return classify_runs(runs, None, timezone.utc)[-1].is_hard


@pytest.mark.parametrize(("best_pace", "expected"), [(328, True), (330, False)])
def test_without_heart_rate_the_fastest_two_minutes_count(
    best_pace: float, expected: bool
) -> None:
    # Der Median ist 400, 18 % schneller sind 328.
    assert last_is_hard(pace_runs(420, 380, 400, best_pace=best_pace)) is expected


def test_two_runs_are_not_enough_to_compare() -> None:
    assert last_is_hard(pace_runs(400, 400, best_pace=300)) is None


def test_without_fastest_two_minutes_it_stays_unknown() -> None:
    assert last_is_hard(pace_runs(400, 400, 400, best_pace=None)) is None


@pytest.mark.parametrize(("days_apart", "expected"), [(14, None)])
def test_only_the_28_days_up_to_the_run_are_compared(
    days_apart: int, expected: bool | None
) -> None:
    runs = pace_runs(400, 400, 400, best_pace=300, days_apart=days_apart)

    assert last_is_hard(runs) is expected


def test_later_runs_do_not_change_the_comparison() -> None:
    runs = pace_runs(400, 400, 400, best_pace=320)
    later = [FakeRun(START + timedelta(days=10 + day), 300, effort(), id=9) for day in range(9)]

    assert classify_runs(runs + later, None, timezone.utc)[2].is_hard is True


def test_heart_rate_has_priority_over_pace() -> None:
    runs = pace_runs(400, 400, 400, best_pace=300)
    runs[-1].effort = effort({140: 1000}, best_pace=300)

    assert classify_runs(runs, ZONES, timezone.utc)[-1].is_hard is False


def test_run_without_measuring_points_is_unknown() -> None:
    assert is_hard(FakeRun(effort=None)) is None


def test_runs_are_sorted_and_use_the_local_day() -> None:
    late = FakeRun(datetime(2026, 11, 2, 23, 30, tzinfo=timezone.utc), id=2)
    early = FakeRun(datetime(2026, 11, 2, 22, 30, tzinfo=timezone.utc), id=1)

    runs = classify_runs([late, early], None, timezone(timedelta(hours=1)))

    assert [(run.id, run.day) for run in runs] == [
        (1, date(2026, 11, 2)),
        (2, date(2026, 11, 3)),
    ]
    assert runs[0].minutes == 50


# --- Rückblick ---


@dataclass
class Builder:
    runs: list[Run] = field(default_factory=list)

    def add(self, days_before: int, minutes: float, is_hard: bool | None = False) -> "Builder":
        day = DAY - timedelta(days=days_before)
        self.runs.append(Run(len(self.runs), day, 5000, minutes, is_hard))
        return self

    @property
    def history(self) -> History:
        return History(DAY, sorted(self.runs, key=lambda run: run.day))


def test_between_counts_from_the_day_before() -> None:
    builder = Builder()
    for days in range(1, 9):
        builder.add(days, 30)

    runs = builder.history.between(2, 6)

    assert [(DAY - run.day).days for run in runs] == [6, 5, 4, 3, 2]
    assert builder.history.minutes(2, 6) == 150


def test_weeks_are_counted_from_the_day_before() -> None:
    history = Builder().add(29, 10).add(28, 20).add(22, 30).add(14, 45).add(8, 40).add(7, 50).add(1, 60).history

    assert [[run.minutes for run in week] for week in history.weeks] == [
        [50, 60],
        [45, 40],
        [],
        [20, 30],
    ]


def build(*specs: tuple[int, float] | tuple[int, float, bool | None]) -> History:
    builder = Builder()
    for spec in specs:
        builder.add(*spec)
    return builder.history


@pytest.mark.parametrize(
    ("specs", "typical"),
    [
        # Der längste fällt nur heraus, wenn er lang ist: ab 15 Minuten mehr als die übrigen.
        ([(1, 50), (2, 60)], 55),
        ([(1, 50), (2, 65)], 50),
    ],
)
def test_typical_duration(specs: list[tuple[int, float]], typical: float) -> None:
    assert build(*specs).typical_minutes == typical


@pytest.mark.parametrize(
    ("minutes", "usual"), [(10, 20)]
)
def test_usual_duration_is_limited(minutes: float, usual: float) -> None:
    assert build((3, minutes)).usual_minutes == usual


@pytest.mark.parametrize(
    ("specs", "days"),
    [
        ([(1, 30)], 2),  # mindestens zwei
        ([(1, 30), (1, 30), (2, 30), (2, 30)], 2),  # zwei Läufe an einem Tag
        ([(days, 30) for days in range(8, 15)], 6),  # höchstens sechs
    ],
)
def test_usual_days(specs: list[tuple[int, float]], days: int) -> None:
    assert build(*specs).usual_days == days


@pytest.mark.parametrize(
    ("minutes", "threshold"), [(130, 140)]
)
def test_long_from_120_percent_of_typical(minutes: float, threshold: float) -> None:
    history = build((1, minutes), (8, minutes))

    assert history.long_threshold == pytest.approx(threshold)


def long_run(minutes: float, is_hard: bool | None = False) -> Run:
    return Run(9, DAY, 1, minutes, is_hard)


def test_long_runs() -> None:
    history = build((1, 50), (8, 50))

    # Lang ist es ab 15 Minuten mehr als üblich, wenn das mehr ist als das 1,2-Fache.
    assert history.is_long(long_run(65)) and not history.is_long(long_run(64.9))
    assert history.is_long(long_run(65, None))
    # Harte Läufe dauern mit Einlaufen länger, sie sind erst ab dem 1,25-Fachen auch lang.
    assert history.is_long(long_run(81.25, True)) and not history.is_long(long_run(81, True))



def test_a_longer_weekday_run_is_not_long() -> None:
    # Jede Woche 58, 45 und 40 Minuten, dazu meist ein langer Lauf. In der jüngsten Woche
    # fehlt er, dort sind die 58 Minuten der längste Lauf, aber nicht lang.
    week = [(0, 58), (2, 45), (3, 40)]
    history = build(
        *((days + 7 * index + 1, minutes) for index in range(3) for days, minutes in week),
        (12, 85),
        (19, 80),
    )

    assert not history.is_long(long_run(58))
    assert history.is_long(long_run(75))
def test_without_recent_runs_hardly_anything_is_long() -> None:
    history = build((40, 60))

    assert history.is_long(history.runs[0]) is False


def test_last_three_long_runs() -> None:
    history = build((1, 40), (2, 80), (8, 40), (9, 81), (15, 40), (16, 82), (22, 40), (23, 83))

    assert [run.minutes for run in history.last_long_runs] == [82, 81, 80]


@pytest.mark.parametrize(
    ("minutes", "hard", "kind"),
    [
        (40, None, "unknown"),
    ],
)
def test_kind(minutes: float, hard: bool | None, kind: str) -> None:
    assert build((1, 40), (8, 40)).kind(long_run(minutes, hard)) == kind


@pytest.mark.parametrize(
    ("minutes", "hard", "expected"),
    [(55, False, True)],
)
def test_demanding(minutes: float, hard: bool | None, expected: bool) -> None:
    assert build((1, 40), (8, 40)).is_demanding(long_run(minutes, hard)) is expected


def test_planned_intervals_count_for_hard_runs_without_laps() -> None:
    planned = {date(2026, 11, 2): Intervals(3, 480, 120)}
    hard = FakeRun(START, effort=effort({190: 1000}))
    easy = FakeRun(START, effort=effort({120: 1000}))
    detected = FakeRun(
        START, effort={**effort({190: 1000}), "intervals": {"count": 4, "work_s": 240, "rest_s": 180}}
    )

    assert classify_runs([hard], ZONES, timezone.utc, planned)[0].intervals == Intervals(3, 480, 120)
    assert classify_runs([easy], ZONES, timezone.utc, planned)[0].intervals is None
    assert classify_runs([detected], ZONES, timezone.utc, planned)[0].intervals == Intervals(4, 240, 180)
    assert classify_runs([hard], ZONES, timezone.utc)[0].intervals is None



def test_last_hard_run() -> None:
    assert Builder().add(5, 40).add(3, 40, None).history.last_hard is None
    assert Builder().add(29, 40, True).add(3, 40).history.last_hard is None

    history = Builder().add(20, 40, True).add(9, 40, True).add(3, 40).history
    assert history.last_hard and history.last_hard.day == DAY - timedelta(days=9)


def test_warm_up_and_cool_down_do_not_lower_the_usual_duration() -> None:
    """Ein- und Auslaufen getrennt aufgezeichnet, bei jeder harten Einheit (US-32)."""
    runs: list[Run] = []
    stored: list[SimpleNamespace] = []

    def add(start: datetime, minutes: float, hard: bool) -> None:
        number = len(runs) + 1
        runs.append(Run(number, start.date(), minutes * 150, minutes, hard))
        stored.append(SimpleNamespace(id=number, start_time=start, elapsed_time_s=minutes * 60))

    for week in range(4, 0, -1):
        monday = datetime(2026, 12, 7, 8, tzinfo=timezone.utc) - timedelta(days=7 * week)
        add(monday, 50, False)
        wednesday = monday + timedelta(days=2)
        add(wednesday, 15, False)
        add(wednesday + timedelta(minutes=20), 25, True)
        add(wednesday + timedelta(minutes=50), 10, False)
        # Am Abend ein eigener Lauf.
        add(wednesday + timedelta(hours=10), 50, False)
        add(monday + timedelta(days=4), 50, False)

    sessions = as_sessions(runs, stored)

    assert [(run.minutes, run.parts) for run in sessions if run.is_hard] == [(50, 3)] * 4
    assert len(sessions) == len(runs) - 8
    # Jeder Lauf für sich drückt die übliche Dauer.
    assert History(date(2026, 12, 7), runs).usual_minutes < 35
    assert History(date(2026, 12, 7), sessions).usual_minutes == 50
