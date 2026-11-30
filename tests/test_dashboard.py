"""Kennzahlen und Wochenumfang (US-04, US-05)."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone, tzinfo
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from activity_files import make_fit
from app.dashboard import Dashboard, build_dashboard
from app.main import create_app
from app.routers.dashboard import get_now

# Mittwoch in KW 49. Die Woche beginnt am Montag, 30.11.2026.
NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
MONDAY = datetime(2026, 11, 30, 8, 0, tzinfo=timezone.utc)
BERLIN_WINTER = timezone(timedelta(hours=1))


@dataclass
class FakeRun:
    start_time: datetime
    distance_m: float = 10_000
    moving_time_s: float = 3_000


def run(weeks_ago: int = 0, day: int = 0, km: float = 10, minutes: float = 50) -> FakeRun:
    start = MONDAY - timedelta(weeks=weeks_ago) + timedelta(days=day)
    return FakeRun(start, km * 1000, minutes * 60)


def build(*runs: FakeRun, now: datetime = NOW, tz: tzinfo = timezone.utc) -> Dashboard:
    return build_dashboard(runs, now, tz)


# --- Wochen ---


def test_eight_weeks_oldest_first_current_last() -> None:
    weeks = build().weeks

    assert [week.iso_week for week in weeks] == [42, 43, 44, 45, 46, 47, 48, 49]
    assert [week.is_current for week in weeks] == [False] * 7 + [True]
    assert weeks[-1].start == date(2026, 11, 30)


def test_weeks_without_run_are_zero_instead_of_missing() -> None:
    weeks = build(run(weeks_ago=3, km=12), run(weeks_ago=1, km=8)).weeks

    assert [week.distance_m for week in weeks] == [0, 0, 0, 0, 12_000, 0, 8_000, 0]


def test_week_sums_runs_and_counts_days() -> None:
    week = build(run(day=0, km=5, minutes=30), run(day=0, km=3, minutes=15), run(day=2)).weeks[-1]

    assert (week.distance_m, week.moving_time_s) == (18_000, 95 * 60)
    # Zwei Läufe am selben Tag sind ein Lauftag.
    assert (week.run_count, week.run_days) == (3, 2)


@pytest.mark.parametrize(
    ("start", "expected"),
    [
        (datetime(2026, 11, 29, 23, 59, 59), [1, 0]),
        (datetime(2026, 11, 30, 0, 0, 0), [0, 1]),
        (datetime(2026, 12, 6, 23, 59, 59), [0, 1]),
        (datetime(2026, 12, 7, 0, 0, 0), [0, 0]),
    ],
)
def test_week_boundaries(start: datetime, expected: list[int]) -> None:
    weeks = build(FakeRun(start.replace(tzinfo=timezone.utc))).weeks

    assert [week.run_count for week in weeks[-2:]] == expected


def test_weeks_are_counted_in_local_time() -> None:
    """Montag 0:30 Uhr in Deutschland ist in UTC noch Sonntag."""
    night_run = FakeRun(datetime(2026, 11, 29, 23, 30, tzinfo=timezone.utc))

    assert build(night_run, tz=BERLIN_WINTER).weeks[-1].run_count == 1
    assert build(night_run, tz=timezone.utc).weeks[-1].run_count == 0


def test_current_week_is_determined_in_local_time() -> None:
    sunday_night_utc = datetime(2026, 11, 29, 23, 30, tzinfo=timezone.utc)

    assert build(now=sunday_night_utc, tz=BERLIN_WINTER).weeks[-1].iso_week == 49
    assert build(now=sunday_night_utc, tz=timezone.utc).weeks[-1].iso_week == 48


def test_turn_of_the_year() -> None:
    """2026 hat 53 Kalenderwochen. Der 1.1.2027 gehört noch zur KW 53."""
    now = datetime(2027, 1, 13, 12, 0, tzinfo=timezone.utc)
    new_year = FakeRun(datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc))

    weeks = build(new_year, now=now).weeks

    assert [week.iso_week for week in weeks] == [48, 49, 50, 51, 52, 53, 1, 2]
    assert [week.run_count for week in weeks] == [0, 0, 0, 0, 0, 1, 0, 0]


# --- Vergleich mit den letzten Wochen ---


def test_comparison_is_average_of_last_four_completed_weeks() -> None:
    comparison = build(
        run(weeks_ago=5, km=100),  # zu lange her
        run(weeks_ago=4, km=10, minutes=60),
        run(weeks_ago=3, km=20, minutes=100),
        run(weeks_ago=3, day=2, km=10, minutes=50),
        run(weeks_ago=1, km=8, minutes=40),
        run(weeks_ago=0, km=50),  # laufende Woche zählt nicht mit
    ).comparison

    assert comparison is not None
    assert comparison.week_count == 4
    assert comparison.distance_m == 12_000
    assert comparison.moving_time_s == 250 * 60 / 4
    assert comparison.run_count == 1


def test_pace_is_total_time_by_total_distance() -> None:
    """5 km in 4:00 /km und 20 km in 6:00 /km: 5:36 /km, der Mittelwert wäre 5:00."""
    comparison = build(
        run(weeks_ago=1, km=5, minutes=20), run(weeks_ago=2, km=20, minutes=120)
    ).comparison

    assert comparison is not None
    assert comparison.pace_s_per_km == 336


def test_weeks_before_the_first_run_do_not_lower_the_average() -> None:
    comparison = build(run(weeks_ago=2, km=20), run(weeks_ago=1, km=10)).comparison

    assert comparison is not None
    assert (comparison.week_count, comparison.distance_m) == (2, 15_000)


def test_weeks_without_run_after_the_first_lower_the_average() -> None:
    comparison = build(run(weeks_ago=3, km=30)).comparison

    assert comparison is not None
    assert (comparison.week_count, comparison.distance_m) == (3, 10_000)


def test_long_break_gives_zero_and_no_pace() -> None:
    comparison = build(run(weeks_ago=20)).comparison

    assert comparison is not None
    assert (comparison.week_count, comparison.distance_m) == (4, 0)
    assert comparison.pace_s_per_km is None


@pytest.mark.parametrize("runs", [[], [run(weeks_ago=0)], [run(weeks_ago=0), run(day=1)]])
def test_no_comparison_without_completed_week(runs: list[FakeRun]) -> None:
    dashboard = build(*runs)

    assert dashboard.comparison is None
    assert dashboard.run_count == len(runs)


def test_run_with_date_in_the_future_is_not_part_of_any_week() -> None:
    dashboard = build(run(weeks_ago=-2))

    assert sum(week.run_count for week in dashboard.weeks) == 0
    assert dashboard.comparison is None


# --- API ---


def make_client(tmp_path: Path) -> TestClient:
    app = create_app(tmp_path / "test.db")
    app.dependency_overrides[get_now] = lambda: NOW
    return TestClient(app)


def upload(client: TestClient, content: bytes) -> None:
    client.post(
        "/api/activities/import?filename=a.fit",
        content=content,
        headers={"Content-Type": "application/octet-stream"},
    )


def test_api_without_runs_and_profile(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        data = client.get("/api/dashboard").json()

    assert (data["run_count"], data["planned_days"], data["comparison"]) == (0, None, None)
    assert len(data["weeks"]) == 8


def test_api_with_runs_and_profile(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        upload(client, make_fit(start=MONDAY, distance_m=10_000, timer_s=3000, elapsed_s=3600))
        week_ago = MONDAY - timedelta(weeks=1)
        upload(client, make_fit(start=week_ago, distance_m=8_000, timer_s=2800, elapsed_s=2900))
        client.put(
            "/api/profile",
            json={"goal": "10k", "experience_level": "beginner", "running_days": 3},
        )
        data = client.get("/api/dashboard").json()

    assert (data["run_count"], data["planned_days"]) == (2, 3)
    assert data["weeks"][-1] == {
        "start": "2026-11-30",
        "iso_week": 49,
        "distance_m": 10_000,
        # Zeit ohne Pausen, nicht die Gesamtzeit.
        "moving_time_s": 3000,
        "run_count": 1,
        "run_days": 1,
        "is_current": True,
    }
    assert data["comparison"] == {
        "week_count": 1,
        "distance_m": 8_000,
        "moving_time_s": 2800,
        "run_count": 1,
        "pace_s_per_km": 350,
    }
