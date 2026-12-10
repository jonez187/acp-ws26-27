"""Wochen und Verlauf auf der Seite "Fortschritt" (US-14)."""

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone, tzinfo
from pathlib import Path

from fastapi.testclient import TestClient

from activity_files import make_fit
from app.clock import get_now
from app.main import create_app
from app.progress import CHART_WEEKS, Week, build_weeks

# Mittwoch in KW 49. Die Woche beginnt am Montag, 30.11.2026.
NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
MONDAY = datetime(2026, 11, 30, 8, 0, tzinfo=timezone.utc)
BERLIN_WINTER = timezone(timedelta(hours=1))


@dataclass
class FakeRun:
    start_time: datetime
    distance_m: float = 10_000
    moving_time_s: float = 3_000
    elevation_gain_m: float | None = None


def run(weeks_ago: int = 0, day: int = 0, km: float = 10, minutes: float = 50, up: float | None = None) -> FakeRun:
    start = MONDAY - timedelta(weeks=weeks_ago) + timedelta(days=day)
    return FakeRun(start, km * 1000, minutes * 60, up)


def build(*runs: FakeRun, now: datetime = NOW, tz: tzinfo = timezone.utc) -> list[Week[FakeRun]]:
    return build_weeks(runs, now, tz)


# --- Wochen ---


def test_at_least_twelve_weeks_oldest_first() -> None:
    weeks = build()

    assert len(weeks) == CHART_WEEKS == 12
    assert weeks[0].start == date(2026, 9, 14)
    assert weeks[-1].start == date(2026, 11, 30)


def test_older_runs_add_weeks_back_to_the_first_run() -> None:
    weeks = build(run(weeks_ago=20))

    assert len(weeks) == 21
    assert weeks[0].start == date(2026, 11, 30) - timedelta(weeks=20)
    assert weeks[0].distance_m == 10_000


def test_week_sums_distance_time_and_keeps_runs_in_order() -> None:
    late, early = run(day=2, km=8, minutes=40), run(day=0, km=5, minutes=30)
    week = build(late, early, run(weeks_ago=1))[-1]

    assert (week.distance_m, week.moving_time_s) == (13_000, 70 * 60)
    assert week.runs == [(date(2026, 11, 30), early), (date(2026, 12, 2), late)]


def test_weeks_without_run_are_empty_instead_of_missing() -> None:
    weeks = build(run(weeks_ago=2))

    assert [week.distance_m for week in weeks[-3:]] == [10_000, 0, 0]
    assert weeks[-1].runs == []


def test_elevation_sums_known_values_and_is_none_without_any() -> None:
    weeks = build(run(up=120), run(day=1, up=None), run(day=2, up=35.5), run(weeks_ago=1))

    assert weeks[-1].elevation_gain_m == 155.5
    assert weeks[-2].elevation_gain_m is None


def test_weeks_and_days_are_counted_in_local_time() -> None:
    """Montag 0:30 Uhr in Deutschland ist in UTC noch Sonntag."""
    night_run = FakeRun(datetime(2026, 11, 29, 23, 30, tzinfo=timezone.utc))

    assert build(night_run, tz=BERLIN_WINTER)[-1].runs == [(date(2026, 11, 30), night_run)]
    assert build(night_run, tz=timezone.utc)[-1].runs == []


def test_run_in_the_future_is_not_part_of_any_week() -> None:
    weeks = build(run(weeks_ago=-1))

    assert sum(len(week.runs) for week in weeks) == 0
    assert weeks[-1].start == date(2026, 11, 30)


# --- API ---


def make_client(db: Path) -> TestClient:
    app = create_app(db)
    app.dependency_overrides[get_now] = lambda: NOW
    return TestClient(app)


def upload(client: TestClient, content: bytes) -> None:
    response = client.post(
        "/api/activities/import?filename=a.fit",
        content=content,
        headers={"Content-Type": "application/octet-stream"},
    )
    assert response.json()[0]["status"] == "imported", response.text


def test_api_without_runs(tmp_path: Path) -> None:
    with make_client(tmp_path / "test.db") as client:
        data = client.get("/api/progress").json()

    assert data["today"] == "2026-12-02"
    assert len(data["weeks"]) == 12
    assert all(week["runs"] == [] and week["elevation_gain_m"] is None for week in data["weeks"])


def test_api_with_runs(tmp_path: Path) -> None:
    with make_client(tmp_path / "test.db") as client:
        upload(client, make_fit(start=MONDAY, distance_m=10_000, timer_s=3000, elapsed_s=3600, ascent_m=(84, 80), record_hrs=(140, 150)))
        week_ago = MONDAY - timedelta(weeks=1)
        upload(client, make_fit(start=week_ago, distance_m=8_000, timer_s=2800, elapsed_s=2900))
        data = client.get("/api/progress").json()

    current, last = data["weeks"][-1], data["weeks"][-2]
    assert {key: current[key] for key in ("start", "distance_m", "moving_time_s", "elevation_gain_m")} == {
        "start": "2026-11-30",
        "distance_m": 10_000,
        # Zeit ohne Pausen, nicht die Gesamtzeit.
        "moving_time_s": 3000,
        "elevation_gain_m": 84,
    }
    [entry] = current["runs"]
    assert entry["day"] == "2026-11-30"
    # Ohne Profil fehlt der maximale Puls.
    assert entry["kind"] == "unknown"
    assert entry["activity"]["distance_m"] == 10_000
    assert entry["activity"]["elevation_gain_m"] == 84
    assert (last["distance_m"], len(last["runs"])) == (8_000, 1)


def test_long_run_is_marked_as_long(tmp_path: Path) -> None:
    """Die Art kommt aus derselben Einteilung wie auf der Detailseite."""
    with make_client(tmp_path / "test.db") as client:
        for weeks_ago in range(1, 5):
            upload(client, make_fit(start=MONDAY - timedelta(weeks=weeks_ago), distance_m=8_000, timer_s=2800, avg_hr=135))
        upload(client, make_fit(start=MONDAY, distance_m=20_000, timer_s=7200, avg_hr=135))
        data = client.get("/api/progress").json()
        detail_id = data["weeks"][-1]["runs"][0]["activity"]["id"]
        detail = client.get(f"/api/activities/{detail_id}").json()

    assert data["weeks"][-1]["runs"][0]["kind"] == detail["kind"] == "long"


def test_elevation_of_older_runs_is_filled_in_at_start(tmp_path: Path) -> None:
    db = tmp_path / "test.db"
    with make_client(db) as client:
        upload(client, make_fit(start=MONDAY, ascent_m=(84, 80), record_hrs=(140, 150)))
    with sqlite3.connect(db) as connection:
        connection.execute("UPDATE activity SET elevation_gain_m = NULL")
    connection.close()

    with make_client(db) as client:
        data = client.get("/api/progress").json()

    assert data["weeks"][-1]["elevation_gain_m"] == 84
