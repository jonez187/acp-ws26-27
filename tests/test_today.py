"""Seite "Heute": Zusammenstellung und Endpunkt (US-09)."""

import json
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from activity_files import make_fit, make_gpx
from app.coach.pauses import SickPause
from app.coach.today import Today, build_today
from app.coach.zones import current_zones
from app.main import create_app
from app.clock import get_now

# Mittwoch. Die Woche beginnt am Montag, 30.11.2026.
NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
TODAY = date(2026, 12, 2)
GOAL = "half_marathon"
ZONES = current_zones(None, None, 200)
PROFILE = {"goal": GOAL}


@dataclass
class FakeRun:
    start_time: datetime
    moving_time_s: float = 45 * 60
    id: int = 0
    distance_m: float = 8000
    avg_pace_s_per_km: float = 360
    effort: dict[str, Any] | None = None

    @property
    def elapsed_time_s(self) -> float:
        return self.moving_time_s


def run(days_ago: int, minutes: float = 45, hour: int = 8, is_hard: bool = False) -> FakeRun:
    start = datetime(2026, 12, 2, hour, tzinfo=timezone.utc) - timedelta(days=days_ago)
    hr = 195 if is_hard else 130
    effort = {"hr_seconds": {str(hr): 900}, "measured_s": 900, "best_pace_s_per_km": None}
    return FakeRun(start, minutes * 60, id=days_ago * 100 + hour, effort=effort)


VOLUME = ((28, 60), (28, 1), (27, 1), (26, 1), (16, 60), (11, 100), (5, 65.5), (3, 65.5))

# Eine Woche mit vier Lauftagen, damit später nicht schon die Lauftage erreicht sind.
OLDER_DAYS = (23, 24, 26, 27)
OLDER = [run(days) for days in OLDER_DAYS]


def build(*runs: FakeRun, now: datetime = NOW, tz: timezone = timezone.utc) -> Today:
    today = build_today(GOAL, ZONES, runs, now, tz)
    assert today
    return today


def test_without_runs_there_is_nothing_to_show() -> None:
    assert build_today(GOAL, ZONES, [], NOW, timezone.utc) is None


def test_recommendation_is_for_today() -> None:
    today = build(run(1), run(3), run(5))

    assert (today.today, today.day) == (TODAY, TODAY)


def test_after_todays_run_the_recommendation_is_for_tomorrow() -> None:
    today = build(*OLDER, run(0, is_hard=True), run(3), run(5), run(8, minutes=70))

    assert (today.today, today.day) == (TODAY, TODAY + timedelta(days=1))
    assert today.recommendation.rule == "day_after_hard_or_long"
    assert today.recommendation.facts[0] == "Heute: 45 min, hart"
    assert today.headline == "Diese Woche ein Lauf. Morgen ist Pause dran."


def test_runs_in_the_future_are_ignored() -> None:
    today = build(run(1), run(3), run(5), run(0, hour=13), run(-2))

    assert today.day == TODAY
    assert today.last_run.id == run(1).id


def test_only_future_runs_count_as_none() -> None:
    assert build_today(GOAL, ZONES, [run(-1)], NOW, timezone.utc) is None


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
            # Deutlich mehr gelaufen als in den Wochen davor.
            [run(day, minutes, 9 if minutes == 1 else 8) for day, minutes in VOLUME],
            "Diese Woche noch kein Lauf. Heute reicht etwas Kurzes.",
        ),
        (
            [*OLDER, run(2), run(5), run(9, 70)],
            "Diese Woche ein Lauf. Heute darf es länger werden.",
        ),
        (
            [*OLDER, run(2), run(5, 70), run(8), run(13), run(17), run(20)],
            "Diese Woche ein Lauf. Heute darf es schneller werden.",
        ),
    ],
)
def test_headline(runs: list[FakeRun], headline: str) -> None:
    assert build(*runs).headline == headline


# Fünf Wochen: Dienstag locker, Donnerstag hart, Samstag lang, Sonntag locker.
RHYTHM = [
    run(days + 7 * week, minutes, is_hard=minutes == 50)
    for week in range(5)
    for days, minutes in ((1, 45), (3, 40), (4, 90), (6, 50))
]


def test_preview_matches_the_later_recommendations() -> None:
    """Läuft man wie angenommen, stimmt die Empfehlung jeden Tag mit der Vorschau überein."""
    today = build(*RHYTHM)
    assert [(entry.day.day, entry.session.kind) for entry in today.preview] == [
        (3, "hard"),
        (4, "rest"),
        (5, "long"),
        (6, "rest"),
    ]
    runs, session = list(RHYTHM), today.recommendation.session
    for expected in today.preview:
        if session.kind != "rest":
            low, high = session.minutes or (0, 0)
            ran = run(-(expected.day - TODAY).days + 1, (low + high) / 2, 8, session.kind == "hard")
            runs.append(ran)
        morning = datetime.combine(expected.day, datetime.min.time(), timezone.utc)
        session = build(*runs, now=morning).recommendation.session
        assert session == expected.session


def test_preview_without_rhythm_and_if_unwell() -> None:
    # Ohne Rhythmus gibt es eine Vorschau, bei zu wenig Daten nicht.
    assert build(run(1), run(3), run(5)).preview
    assert build(run(1), run(3)).recommendation.rule == "too_little_data"
    assert build(run(1), run(3)).preview == []
    # Heute Ruhetag, die Tage danach wie sonst.
    unwell = build_today(GOAL, ZONES, RHYTHM, NOW, timezone.utc, pauses=[SickPause(TODAY)])
    assert unwell and unwell.preview == build(*RHYTHM).preview


def test_used_runs_and_last_run_are_summarized() -> None:
    today = build(*OLDER, run(9), run(5, minutes=70), run(3), run(1, is_hard=True))

    assert [(item.id, item.minutes, item.kind) for item in today.used_runs] == [
        (run(1).id, 45, "hard")
    ]
    assert today.last_run.day == date(2026, 12, 1)
    assert today.last_run.kind == "hard"


def test_runs_close_together_are_one_session() -> None:
    """Getrennt aufgezeichnetes Ein- und Auslaufen gehört zur Einheit (US-32)."""
    day = 1
    warm_up = replace(run(day, minutes=15), id=1)
    test = replace(run(day, minutes=20, is_hard=True), id=2)
    cool_down = replace(run(day, minutes=10), id=3)
    # 5 und 10 Minuten Pause dazwischen.
    test = replace(test, start_time=warm_up.start_time + timedelta(minutes=20))
    cool_down = replace(cool_down, start_time=test.start_time + timedelta(minutes=30))
    # Am Abend ist ein eigener Lauf.
    evening = replace(run(day, minutes=30, hour=19), id=4)
    weekly = [run(days) for days in (8, 10, 12, 15, 17, 19)]

    today = build(*OLDER, *weekly, warm_up, test, cool_down, evening)
    alone = build(*OLDER, *weekly, replace(test, moving_time_s=45 * 60), evening)

    [monday] = [entry for entry in today.week if entry.day == date(2026, 12, 1)]
    assert [(r.id, r.minutes, r.kind, r.part_ids) for r in monday.runs] == [
        (2, 45, "hard", (1, 2, 3)),
        (4, 30, "easy", ()),
    ]
    assert today.last_run.id == 4
    # Ein- und Auslaufen drücken die übliche Dauer nicht.
    found, expected = today.recommendation, alone.recommendation
    assert (found.rule, found.session, found.facts) == (expected.rule, expected.session, expected.facts)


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
    for days_ago in (*OLDER_DAYS, 9, 5, 3):
        upload(client, fit(days_ago, minutes=70 if days_ago == 5 else 45))
    upload(client, fit(1, hrs=(195,) * 60, workout_name="4x4 vo2Max", with_position=True))

    answer = client.get("/api/today").json()
    content = answer["content"]

    assert answer["missing"] is None
    assert (content["today"], content["day"]) == ("2026-12-02", "2026-12-02")
    assert content["headline"] == "Diese Woche ein Lauf. Heute ist Pause dran."
    assert content["recommendation"] == {
        "rule": "day_after_hard_or_long",
        "rule_text": "am Tag davor hart oder lang gelaufen",
        "is_general": False,
        "session": {
            "kind": "rest",
            "minutes": None,
            "intervals": None,
            "focus": None,
            "stage": None,
        },
        "alternatives": [],
        "facts": ["Gestern: 45 min, hart", "Wenn du trotzdem laufen möchtest, geht ein kurzer lockerer Lauf."],
        "plan_problem": None,
    }
    assert [item["kind"] for item in content["used_runs"]] == ["hard"]
    assert content["last_run"]["kind"] == "hard"
    assert [len(entry["runs"]) for entry in content["week"]] == [0, 1, 0, 0, 0, 0, 0]
    assert [item["title"] for item in content["activities"]] == ["4x4 vo2Max"]
    assert content["activities"][0]["route"]


def test_names_for_used_runs_and_last_run(client: TestClient) -> None:
    client.put("/api/profile", json={**PROFILE, "max_hr": 200})
    for days_ago in OLDER_DAYS:
        upload(client, fit(days_ago))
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


@pytest.mark.parametrize(
    "stored_effort", [None]
)
def test_effort_of_earlier_versions_is_calculated_again(
    tmp_path: Path, stored_effort: str | None
) -> None:
    db_path = tmp_path / "test.db"
    with TestClient(create_app(db_path)) as client:
        upload(client, fit(1, hrs=(150,) * 11))
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    with engine.begin() as connection:
        if stored_effort is None:
            connection.execute(text("ALTER TABLE activity DROP COLUMN effort"))
        else:
            connection.execute(text("UPDATE activity SET effort = :old"), {"old": stored_effort})
        connection.execute(text("ALTER TABLE profile DROP COLUMN max_hr"))

    for _ in range(2):
        with TestClient(create_app(db_path)) as client:
            assert client.put("/api/profile", json={**PROFILE, "max_hr": 190}).status_code == 200
        with engine.connect() as connection:
            stored = connection.execute(text("SELECT effort FROM activity")).scalar_one()
        assert json.loads(stored) == {
            "version": 3,
            "measured_s": 10,
            "hr_seconds": {"150": 10},
            "intervals": None,
            "work_hr": None,
            "best_pace_s_per_km": None,
        }
    engine.dispose()


# --- Ausgefallene Einheit nachholen ---

# Mittwochs wird sonst hart gelaufen, am 02.12. aber nicht.
THURSDAY_NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
CHOICE_URL = "/api/today/choice"


def thursday_fit(days_ago: int, minutes: float, hr: int = 130) -> bytes:
    start = THURSDAY_NOW - timedelta(days=days_ago, hours=4)
    return make_fit(
        start=start, timer_s=minutes * 60, elapsed_s=minutes * 60, record_hrs=(hr,) * 60
    )


@pytest.fixture
def rhythm_client(tmp_path: Path) -> Iterator[TestClient]:
    """Dienstag locker, Mittwoch hart, Samstag lang, der letzte Mittwoch ist ausgefallen."""
    app = create_app(tmp_path / "test.db")
    app.dependency_overrides[get_now] = lambda: THURSDAY_NOW
    with TestClient(app) as test_client:
        test_client.put("/api/profile", json={"goal": "fitness", "max_hr": 200})
        for week in range(4):
            upload(test_client, thursday_fit(7 * week + 2, 55))
            upload(test_client, thursday_fit(7 * week + 5, 75))
            if week > 0:
                upload(test_client, thursday_fit(7 * week + 1, 40, hr=195))
        yield test_client


def content(client: TestClient) -> dict[str, Any]:
    return client.get("/api/today").json()["content"]


def choose(client: TestClient, choice: object, day: str = "2026-12-03") -> int:
    return client.put(CHOICE_URL, json={"day": day, "choice": choice}).status_code


def test_proposal_is_shown(rhythm_client: TestClient) -> None:
    found = content(rhythm_client)

    assert found["recommendation"]["rule"] == "rhythm_rest"
    assert found["proposal"] == {
        "kind": "make_up",
        "missed_day": "2026-12-02",
        "session": {
            "kind": "hard",
            "minutes": [35, 40],
            "intervals": {"count": 3, "work_s": 300, "rest_s": 120},
            "focus": "threshold",
            "stage": 1,
        },
        "choice": None,
    }


def test_answer_contains_the_changed_page(rhythm_client: TestClient) -> None:
    answer = rhythm_client.put(CHOICE_URL, json={"day": "2026-12-03", "choice": "accept"})

    assert answer.status_code == 200
    assert answer.json() == rhythm_client.get("/api/today").json()


def test_proposal_can_be_accepted_and_taken_back(rhythm_client: TestClient) -> None:
    assert choose(rhythm_client, "accept") == 200

    found = content(rhythm_client)
    assert found["recommendation"]["rule"] == "make_up"
    assert found["headline"] == "Diese Woche ein Lauf. Heute darf es schneller werden."
    assert found["proposal"]["choice"] == "accept"

    assert choose(rhythm_client, None) == 200
    found = content(rhythm_client)
    assert found["recommendation"]["rule"] == "rhythm_rest"
    assert found["proposal"]["choice"] is None


def test_proposal_can_be_declined_and_changed(rhythm_client: TestClient) -> None:
    choose(rhythm_client, "decline")

    found = content(rhythm_client)
    assert found["recommendation"]["rule"] == "rhythm_rest"
    assert found["proposal"]["choice"] == "decline"

    choose(rhythm_client, "accept")
    assert content(rhythm_client)["recommendation"]["rule"] == "make_up"


def test_choice_is_kept_after_restart(rhythm_client: TestClient, tmp_path: Path) -> None:
    choose(rhythm_client, "decline")

    app = create_app(tmp_path / "test.db")
    app.dependency_overrides[get_now] = lambda: THURSDAY_NOW
    with TestClient(app) as restarted:
        assert content(restarted)["proposal"]["choice"] == "decline"


@pytest.mark.parametrize("day", ["2026-12-02"])
def test_choice_for_another_day_is_rejected(rhythm_client: TestClient, day: str) -> None:
    """Die Seite kann noch von gestern offen sein."""
    assert choose(rhythm_client, "accept", day) == 409
    assert content(rhythm_client)["recommendation"]["rule"] == "rhythm_rest"


def test_choice_only_applies_to_its_day(rhythm_client: TestClient) -> None:
    """Am Sonntag steht ein anderer Vorschlag an, der lange Lauf vom Samstag."""
    choose(rhythm_client, "accept")
    app: Any = rhythm_client.app
    app.dependency_overrides[get_now] = lambda: THURSDAY_NOW + timedelta(days=3)

    found = content(rhythm_client)
    assert found["proposal"]["missed_day"] == "2026-12-05"
    assert found["proposal"]["choice"] is None
    # Seit Mittwoch kein Lauf: Der freie Sonntag wird ein lockerer Lauf.
    assert found["recommendation"]["rule"] == "free_day_after_break"


@pytest.mark.parametrize("choice", ["yes"])
def test_unknown_choice_is_rejected(rhythm_client: TestClient, choice: object) -> None:
    assert choose(rhythm_client, choice) == 422


def test_choice_without_proposal_is_rejected(client: TestClient) -> None:
    assert choose(client, "accept", "2026-12-02") == 409
    client.put("/api/profile", json=PROFILE)
    assert choose(client, "accept", "2026-12-02") == 409
    upload(client, fit(1))
    assert choose(client, "accept", "2026-12-02") == 409
