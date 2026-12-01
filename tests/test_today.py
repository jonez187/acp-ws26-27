"""Seite "Heute": Zusammenstellung und Endpunkt (US-09)."""

import json
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from activity_files import make_fit, make_gpx
from app.coach.rules import Runner
from app.coach.today import Today, build_today
from app.main import create_app
from app.routers.dashboard import get_now

# Mittwoch. Die Woche beginnt am Montag, 30.11.2026.
NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
TODAY = date(2026, 12, 2)
RUNNER = Runner("half_marathon", "intermediate", 4)
PROFILE = {"goal": "half_marathon", "experience_level": "intermediate", "running_days": 4}


@dataclass
class FakeRun:
    start_time: datetime
    moving_time_s: float = 45 * 60
    id: int = 0
    distance_m: float = 8000
    avg_pace_s_per_km: float = 360
    effort: dict[str, Any] | None = None


def run(days_ago: int, minutes: float = 45, hour: int = 8, is_hard: bool = False) -> FakeRun:
    start = datetime(2026, 12, 2, hour, tzinfo=timezone.utc) - timedelta(days=days_ago)
    hr = 195 if is_hard else 130
    effort = {"hr_seconds": {str(hr): 900}, "measured_s": 900, "best_pace_s_per_km": None}
    return FakeRun(start, minutes * 60, id=days_ago * 100 + hour, effort=effort)


def build(*runs: FakeRun, now: datetime = NOW, tz: timezone = timezone.utc) -> Today:
    today = build_today(RUNNER, 200, runs, now, tz)
    assert today
    return today


def test_without_runs_there_is_nothing_to_show() -> None:
    assert build_today(RUNNER, 200, [], NOW, timezone.utc) is None


def test_recommendation_is_for_today() -> None:
    today = build(run(1), run(3), run(5))

    assert (today.today, today.day) == (TODAY, TODAY)


def test_after_todays_run_the_recommendation_is_for_tomorrow() -> None:
    today = build(run(0, is_hard=True), run(3), run(5), run(8, minutes=70))

    assert (today.today, today.day) == (TODAY, TODAY + timedelta(days=1))
    assert today.recommendation.rule == "day_after_hard_or_long"
    assert today.recommendation.facts[0] == "Heute: 45 min, hart"
    assert today.headline == "Diese Woche ein Lauf. Morgen reicht etwas Kurzes."


def test_runs_in_the_future_are_ignored() -> None:
    today = build(run(1), run(3), run(5), run(0, hour=13), run(-2))

    assert today.day == TODAY
    assert today.last_run.id == run(1).id


def test_only_future_runs_count_as_none() -> None:
    assert build_today(RUNNER, 200, [run(-1)], NOW, timezone.utc) is None


def test_today_is_the_local_day() -> None:
    """Dienstag 23:30 Uhr in UTC ist in Deutschland schon Mittwoch."""
    night = datetime(2026, 12, 1, 23, 30, tzinfo=timezone.utc)

    today = build(run(2), run(4), run(6), now=night, tz=timezone(timedelta(hours=1)))

    assert today.today == TODAY


def test_week_from_monday_to_sunday() -> None:
    today = build(run(3), run(2, hour=7), run(2, hour=18), run(0, is_hard=True))

    assert [entry.day for entry in today.week] == [
        date(2026, 11, 30) + timedelta(days=offset) for offset in range(7)
    ]
    # Der Lauf vom Sonntag davor gehört nicht dazu, zwei Läufe an einem Tag schon.
    assert [[run.kind for run in entry.runs] for entry in today.week] == [
        ["easy", "easy"],
        [],
        ["hard"],
        *[[]] * 4,
    ]


@pytest.mark.parametrize(
    ("runs", "headline"),
    [
        ([run(4)], "Diese Woche noch kein Lauf. Heute reicht es locker."),
        ([run(1)], "Diese Woche ein Lauf. Heute reicht es locker."),
        (
            [run(1), run(2), run(4), run(5)],
            "Diese Woche zwei Läufe. Heute ist Pause dran.",
        ),
        (
            [run(1, is_hard=True), run(5, 70), run(8)],
            "Diese Woche ein Lauf. Heute reicht etwas Kurzes.",
        ),
        (
            [run(2), run(5), run(9, 70)],
            "Diese Woche ein Lauf. Heute darf es länger werden.",
        ),
        (
            [run(2), run(5, 70), run(9)],
            "Diese Woche ein Lauf. Heute darf es schneller werden.",
        ),
    ],
)
def test_headline(runs: list[FakeRun], headline: str) -> None:
    assert build(*runs).headline == headline


def test_used_runs_and_last_run_are_summarized() -> None:
    today = build(run(8), run(5, minutes=70), run(3), run(1, is_hard=True))

    assert [(item.id, item.minutes, item.kind) for item in today.used_runs] == [
        (run(1).id, 45, "hard")
    ]
    assert today.last_run.day == date(2026, 12, 1)
    assert today.last_run.kind == "hard"


# --- Endpunkt ---


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    app = create_app(tmp_path / "test.db")
    app.dependency_overrides[get_now] = lambda: NOW
    with TestClient(app) as test_client:
        yield test_client


def upload(client: TestClient, content: bytes, name: str = "lauf.fit") -> None:
    response = client.post(
        f"/api/activities/import?filename={name}",
        content=content,
        headers={"Content-Type": "application/octet-stream"},
    )
    assert response.json()[0]["status"].startswith("imported")


def fit(days_ago: int, minutes: float = 45, hrs: tuple[int, ...] = (130,) * 60, **more: Any) -> bytes:
    start = NOW - timedelta(days=days_ago, hours=4)
    return make_fit(
        start=start, timer_s=minutes * 60, elapsed_s=minutes * 60, record_hrs=hrs, **more
    )


def test_profile_is_asked_for_first(client: TestClient) -> None:
    assert client.get("/api/today").json() == {"missing": "profile", "content": None}

    upload(client, fit(1))
    assert client.get("/api/today").json()["missing"] == "profile"


def test_runs_are_asked_for(client: TestClient) -> None:
    client.put("/api/profile", json=PROFILE)

    assert client.get("/api/today").json() == {"missing": "runs", "content": None}


def test_complete_answer(client: TestClient) -> None:
    client.put("/api/profile", json={**PROFILE, "max_hr": 200})
    for days_ago in (9, 5, 3):
        upload(client, fit(days_ago, minutes=70 if days_ago == 5 else 45))
    upload(client, fit(1, hrs=(195,) * 60, workout_name="4x4 vo2Max", with_position=True))

    answer = client.get("/api/today").json()
    content = answer["content"]

    assert answer["missing"] is None
    assert (content["today"], content["day"]) == ("2026-12-02", "2026-12-02")
    assert content["headline"] == "Diese Woche ein Lauf. Heute reicht etwas Kurzes."
    assert content["recommendation"] == {
        "rule": "day_after_hard_or_long",
        "rule_text": "am Tag davor hart oder lang gelaufen",
        "is_general": False,
        "session": {"kind": "short", "minutes": [25, 35]},
        "alternatives": [{"kind": "rest", "minutes": None}],
        "facts": [
            "Gestern: 45 min, hart",
            "Deine übliche Dauer in den letzten vier Wochen: 45 min",
        ],
    }
    assert [item["kind"] for item in content["used_runs"]] == ["hard"]
    assert content["last_run"]["kind"] == "hard"
    assert [len(entry["runs"]) for entry in content["week"]] == [0, 1, 0, 0, 0, 0, 0]
    assert [item["title"] for item in content["activities"]] == ["4x4 vo2Max"]
    assert content["activities"][0]["route"]


def test_names_for_used_runs_and_last_run(client: TestClient) -> None:
    client.put("/api/profile", json={**PROFILE, "max_hr": 200})
    for days_ago, minutes in ((9, 70), (5, 45), (2, 45)):
        upload(client, fit(days_ago, minutes, workout_name=f"Lauf {days_ago}"))

    content = client.get("/api/today").json()["content"]

    # Begründet wird mit dem längsten Lauf, der letzte ist ein anderer.
    assert content["recommendation"]["rule"] == "long_run_due"
    assert [item["title"] for item in content["activities"]] == ["Lauf 9", "Lauf 2"]


def test_reasons_contain_no_names(client: TestClient) -> None:
    """Die Begründungen gehen später an die KI."""
    client.put("/api/profile", json={**PROFILE, "max_hr": 200})
    for days_ago in (9, 5, 3, 1):
        upload(client, fit(days_ago, workout_name=f"Geheimer Ort {days_ago}"))

    content = client.get("/api/today").json()["content"]

    assert "Geheim" not in json.dumps(content["recommendation"]) + content["headline"]
    assert "Geheim" in json.dumps(content["activities"])


def test_max_hr_of_the_profile_changes_the_recommendation(client: TestClient) -> None:
    for days_ago in (9, 5, 3):
        upload(client, fit(days_ago, minutes=70 if days_ago == 5 else 45))
    upload(client, fit(1, hrs=(170,) * 60))

    client.put("/api/profile", json={**PROFILE, "max_hr": 180})
    assert client.get("/api/today").json()["content"]["last_run"]["kind"] == "hard"

    client.put("/api/profile", json={**PROFILE, "max_hr": 200})
    assert client.get("/api/today").json()["content"]["last_run"]["kind"] == "easy"


def test_run_without_heart_rate_is_classified_by_pace(client: TestClient) -> None:
    """GPX mit Strecke, ohne Puls: drei gleichmäßige Läufe und einer mit schnellem Stück."""
    client.put("/api/profile", json=PROFILE)
    for days_ago in (9, 6, 3):
        points = [(second, second * 3.0, None) for second in range(0, 1501, 5)]
        upload(client, make_gpx(points, start=NOW - timedelta(days=days_ago)), "lauf.gpx")
    fast = [(s, s * 3.0 + max(0, min(s, 800) - 600) * 1.5, None) for s in range(0, 1501, 5)]
    upload(client, make_gpx(fast, start=NOW - timedelta(days=1)), "lauf.gpx")

    content = client.get("/api/today").json()["content"]

    assert content["last_run"]["kind"] == "hard"


def test_effort_is_added_to_runs_imported_earlier(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    with TestClient(create_app(db_path)) as client:
        upload(client, fit(1, hrs=(150,) * 11))
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE activity DROP COLUMN effort"))
        connection.execute(text("ALTER TABLE profile DROP COLUMN max_hr"))

    for _ in range(2):
        with TestClient(create_app(db_path)) as client:
            assert client.put("/api/profile", json={**PROFILE, "max_hr": 190}).status_code == 200
        with engine.connect() as connection:
            stored = connection.execute(text("SELECT effort FROM activity")).scalar_one()
        assert json.loads(stored) == {
            "measured_s": 10,
            "hr_seconds": {"150": 10},
            "best_pace_s_per_km": None,
        }
    engine.dispose()
