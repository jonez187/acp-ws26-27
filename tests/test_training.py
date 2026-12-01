"""Einordnung der Läufe als hart, lang, locker oder unklar (US-09)."""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any

import pytest

from app.activity_import.details import ActivityDetails, SamplePoint
from app.activity_import.effort import effort_from_details
from app.coach.training import History, Run, classify_runs, measured_max_hr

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
        [SamplePoint(time_s=t) for t in range(300)],  # keine Distanz
        steady(300, speed=0),  # kein Weg zurückgelegt
        steady(300, speed=8),  # schneller als möglich: Messfehler
        steady(600, step=200),  # Lücken länger als das Zeitfenster
        [],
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


def is_hard(run: FakeRun, max_hr: int | None = 200) -> bool | None:
    return classify_runs([run], max_hr, timezone.utc)[-1].is_hard


@pytest.mark.parametrize(
    ("high_seconds", "expected"), [(0, False), (149, False), (150, True), (600, True)]
)
def test_hard_from_15_percent_above_the_limit(high_seconds: float, expected: bool) -> None:
    assert is_hard(FakeRun(effort=effort({181: high_seconds, 140: 1000 - high_seconds}))) is expected


def test_exactly_90_percent_of_max_is_not_above_the_limit() -> None:
    assert is_hard(FakeRun(effort=effort({180: 1000}))) is False
    assert is_hard(FakeRun(effort=effort({181: 1000}))) is True


@pytest.mark.parametrize(("measured", "expected"), [(1000, True), (1001, None)])
def test_heart_rate_is_needed_for_half_of_the_run(measured: float, expected: bool | None) -> None:
    assert is_hard(FakeRun(effort=effort({190: 500}, measured=measured))) is expected


def test_without_max_hr_the_highest_measured_value_counts() -> None:
    hard = FakeRun(START, effort=effort({190: 20, 175: 980}), id=1)
    easy = FakeRun(START + timedelta(days=1), effort=effort({165: 1000}), id=2)

    runs = classify_runs([easy, hard], None, timezone.utc)

    # 90 % von 190 sind 171.
    assert [(run.id, run.is_hard) for run in runs] == [(1, True), (2, False)]


def test_max_hr_from_profile_has_priority() -> None:
    run = FakeRun(effort=effort({175: 1000}))

    assert is_hard(run, max_hr=None) is True
    assert is_hard(run, max_hr=200) is False


@pytest.mark.parametrize(
    ("hr_seconds", "expected"),
    [
        ({220: 9, 185: 1, 150: 900}, 185),  # kurzer Ausreißer des Sensors
        ({220: 10, 150: 900}, 220),
        ({190: 5, 189: 5, 150: 900}, 189),
        ({150: 5}, None),
        ({}, None),
    ],
)
def test_measured_max_hr_must_be_held(hr_seconds: dict[int, float], expected: int | None) -> None:
    assert measured_max_hr([FakeRun(effort=effort(hr_seconds))]) == expected


def test_measured_max_hr_over_all_runs_not_summed_up() -> None:
    runs = [
        FakeRun(effort=effort({200: 5, 180: 20})),
        FakeRun(effort=effort({200: 5, 170: 20})),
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


@pytest.mark.parametrize(("best_pace", "expected"), [(360, True), (360.1, False), (400, False)])
def test_without_heart_rate_the_fastest_two_minutes_count(
    best_pace: float, expected: bool
) -> None:
    # Der Median ist 400, 10 % schneller sind 360.
    assert last_is_hard(pace_runs(420, 380, 400, best_pace=best_pace)) is expected


def test_two_runs_are_not_enough_to_compare() -> None:
    assert last_is_hard(pace_runs(400, 400, best_pace=300)) is None


def test_without_fastest_two_minutes_it_stays_unknown() -> None:
    assert last_is_hard(pace_runs(400, 400, 400, best_pace=None)) is None


@pytest.mark.parametrize(("days_apart", "expected"), [(13, True), (14, None)])
def test_only_the_28_days_up_to_the_run_are_compared(
    days_apart: int, expected: bool | None
) -> None:
    runs = pace_runs(400, 400, 400, best_pace=300, days_apart=days_apart)

    assert last_is_hard(runs) is expected


def test_later_runs_do_not_change_the_comparison() -> None:
    runs = pace_runs(400, 400, 400, best_pace=350)
    later = [FakeRun(START + timedelta(days=10 + day), 300, effort(), id=9) for day in range(9)]

    assert classify_runs(runs + later, None, timezone.utc)[2].is_hard is True


def test_heart_rate_has_priority_over_pace() -> None:
    runs = pace_runs(400, 400, 400, best_pace=300)
    runs[-1].effort = effort({140: 1000}, best_pace=300)

    assert classify_runs(runs, 200, timezone.utc)[-1].is_hard is False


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


def test_only_28_days_count_for_the_reference() -> None:
    history = Builder().add(29, 120).add(28, 60).add(5, 40).add(2, 50).history

    assert history.median_minutes == 50
    assert history.longest.minutes == 60


@pytest.mark.parametrize(
    ("minutes", "usual"), [(10, 20), (20, 20), (45, 45), (75, 75), (110, 75)]
)
def test_usual_duration_is_limited(minutes: float, usual: float) -> None:
    assert Builder().add(3, minutes).history.usual_minutes == usual


@pytest.mark.parametrize(
    ("minutes", "reference"),
    [
        ([50, 50, 100], 100),  # der längste Lauf
        ([50, 50, 55], 60),  # mindestens 1,2 x Median
        ([10, 10, 10], 24),  # kurze Läufe: mit der Untergrenze von 20 Minuten
        ([100, 100, 240], 150),  # höchstens 150 Minuten
    ],
)
def test_reference_for_long_runs(minutes: list[float], reference: float) -> None:
    builder = Builder()
    for index, value in enumerate(minutes):
        builder.add(index + 1, value)

    assert builder.history.long_reference == pytest.approx(reference)


@pytest.mark.parametrize(("minutes", "expected"), [(89.9, False), (90, True), (100, True)])
def test_long_from_90_percent_of_the_reference(minutes: float, expected: bool) -> None:
    history = Builder().add(20, 100).add(15, 40).add(10, 40).add(2, minutes).history

    assert history.is_long(history.runs[-1]) is expected


def test_without_recent_runs_hardly_anything_is_long() -> None:
    history = Builder().add(40, 60).history

    assert history.is_long(history.runs[0]) is False


@pytest.mark.parametrize(
    ("minutes", "hard", "kind"),
    [
        (100, True, "hard"),
        (100, False, "long"),
        (100, None, "long"),
        (40, True, "hard"),
        (40, False, "easy"),
        (40, None, "unknown"),
    ],
)
def test_kind(minutes: float, hard: bool | None, kind: str) -> None:
    history = Builder().add(20, 100).add(15, 40).add(10, 40).add(2, minutes, hard).history

    assert history.kind(history.runs[-1]) == kind


def test_last_hard_run() -> None:
    assert Builder().add(5, 40).add(3, 40, None).history.last_hard is None
    assert Builder().add(29, 40, True).add(3, 40).history.last_hard is None

    history = Builder().add(20, 40, True).add(9, 40, True).add(3, 40).history
    assert history.last_hard and history.last_hard.day == DAY - timedelta(days=9)
