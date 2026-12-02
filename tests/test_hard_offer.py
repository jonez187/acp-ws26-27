"""Angebot über den Endpunkt und gemerkte Intervalle (US-17)."""

from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from activity_files import make_fit
from app.main import create_app
from app.routers.dashboard import get_now

# Dienstag. Gelaufen wird bisher dienstags, donnerstags und samstags locker.
TUESDAY = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def fit(now: datetime, days_ago: int, minutes: float = 50, hr: int = 130, **more: Any) -> bytes:
    start = now - timedelta(days=days_ago, hours=4)
    return make_fit(
        start=start, timer_s=minutes * 60, elapsed_s=minutes * 60, record_hrs=(hr,) * 60, **more
    )


def upload(client: TestClient, content: bytes) -> None:
    answer = client.post(
        "/api/activities/import?filename=lauf.fit",
        content=content,
        headers={"Content-Type": "application/octet-stream"},
    )
    assert answer.json()[0]["status"].startswith("imported")


class Coach:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.now = TUESDAY

    def client(self) -> TestClient:
        app = create_app(self.path / "test.db")
        app.dependency_overrides[get_now] = lambda: self.now
        return TestClient(app)


@pytest.fixture
def coach(tmp_path: Path) -> Iterator[tuple[Coach, TestClient]]:
    found = Coach(tmp_path)
    with found.client() as client:
        client.put("/api/profile", json={"goal": "10k", "max_hr": 200})
        for week in range(5):
            for days in (7 * week + 3, 7 * week + 5, 7 * week + 7):
                upload(client, fit(TUESDAY, days))
        yield found, client


def content(client: TestClient) -> dict[str, Any]:
    return client.get("/api/today").json()["content"]


def choose(client: TestClient, choice: str | None, day: str = "2026-12-01") -> int:
    return client.put("/api/today/choice", json={"day": day, "choice": choice}).status_code


def stored_plans(path: Path) -> list[tuple[str, int, int, int]]:
    engine = create_engine(f"sqlite:///{(path / 'test.db').as_posix()}")
    with engine.connect() as connection:
        rows = connection.execute(text("SELECT day, count, work_s, rest_s FROM planned_workout"))
        result = [tuple(row) for row in rows]
    engine.dispose()
    return result  # type: ignore[return-value]


def test_offer_is_shown(coach: tuple[Coach, TestClient]) -> None:
    found = content(coach[1])

    assert found["recommendation"]["rule"] == "rhythm_easy"
    assert found["proposal"] == {
        "kind": "offer",
        "missed_day": None,
        "session": {
            "kind": "hard",
            "minutes": [35, 40],
            "intervals": {"count": 3, "work_s": 300, "rest_s": 120},
            "focus": "threshold",
            "stage": 1,
        },
        "choice": None,
    }


def test_accepting_remembers_the_intervals(coach: tuple[Coach, TestClient]) -> None:
    found_coach, client = coach

    assert choose(client, "accept") == 200
    assert content(client)["recommendation"]["rule"] == "hard_offer"
    assert stored_plans(found_coach.path) == [("2026-12-01", 3, 300, 120)]

    assert choose(client, None) == 200
    assert stored_plans(found_coach.path) == []
    choose(client, "decline")
    assert stored_plans(found_coach.path) == []


def test_less_time_forgets_the_intervals(coach: tuple[Coach, TestClient]) -> None:
    found_coach, client = coach
    choose(client, "accept")

    client.put("/api/today/reaction", json={"day": "2026-12-01", "reaction": "less_time"})

    assert stored_plans(found_coach.path) == []


def test_next_week_steps_on(coach: tuple[Coach, TestClient]) -> None:
    """Angenommen und hart gelaufen, ohne Runden: Danach VO2max, dann Schwelle auf Stufe 2."""
    found_coach, client = coach
    choose(client, "accept")
    upload(client, fit(TUESDAY, 0, minutes=40, hr=190))

    found_coach.now = TUESDAY + timedelta(days=7)
    with found_coach.client() as next_week:
        upload(next_week, fit(found_coach.now, 5))
        upload(next_week, fit(found_coach.now, 3))
        offer = content(next_week)["proposal"]
        assert offer["session"]["focus"] == "vo2max"
        assert offer["session"]["stage"] == 1
        assert offer["session"]["intervals"] == {"count": 4, "work_s": 120, "rest_s": 120}

        assert choose(next_week, "accept", "2026-12-08") == 200
        upload(next_week, fit(found_coach.now, 0, minutes=40, hr=190))

    found_coach.now = TUESDAY + timedelta(days=14)
    with found_coach.client() as third_week:
        upload(third_week, fit(found_coach.now, 5))
        upload(third_week, fit(found_coach.now, 3))
        found_content = content(third_week)
        # Zweimal angenommen: Dienstags ist jetzt ein harter Tag, angeboten wird nichts mehr.
        assert found_content["recommendation"]["rule"] == "rhythm_hard"
        assert found_content["proposal"] is None
        session = found_content["recommendation"]["session"]
        assert (session["focus"], session["stage"]) == ("threshold", 2)


def test_without_hard_run_the_accepted_offer_does_not_count(
    coach: tuple[Coach, TestClient],
) -> None:
    found_coach, client = coach
    choose(client, "accept")
    upload(client, fit(TUESDAY, 0, minutes=50))

    found_coach.now = TUESDAY + timedelta(days=7)
    with found_coach.client() as next_week:
        upload(next_week, fit(found_coach.now, 5))
        upload(next_week, fit(found_coach.now, 3))
        session = content(next_week)["proposal"]["session"]
        assert (session["focus"], session["stage"]) == ("threshold", 1)


def test_decision_blocks_the_offer_for_a_week(coach: tuple[Coach, TestClient]) -> None:
    found_coach, client = coach
    choose(client, "decline")

    found_coach.now = TUESDAY + timedelta(days=2)
    with found_coach.client() as thursday:
        assert content(thursday)["proposal"] is None
    found_coach.now = TUESDAY + timedelta(days=7)
    with found_coach.client() as next_week:
        assert content(next_week)["proposal"]["kind"] == "offer"


def test_fits_on_a_hard_day_remembers_the_intervals(tmp_path: Path) -> None:
    """Mittwochs hart, ohne Runden. Mit "Passt" zählt der Lauf für die nächste Stufe."""
    found = Coach(tmp_path)
    found.now = TUESDAY + timedelta(days=1)
    with found.client() as client:
        client.put("/api/profile", json={"goal": "10k", "max_hr": 200})
        for week in range(4):
            upload(client, fit(found.now, 7 * week + 1, 55))
            upload(client, fit(found.now, 7 * week + 7, 40, hr=190))
            upload(client, fit(found.now, 7 * week + 4, 75))
        assert content(client)["recommendation"]["rule"] == "rhythm_hard"

        client.put("/api/today/reaction", json={"day": "2026-12-02", "reaction": "fits"})
        assert stored_plans(tmp_path) == [("2026-12-02", 3, 300, 120)]

        client.put("/api/today/reaction", json={"day": "2026-12-02", "reaction": "unwell"})
        assert stored_plans(tmp_path) == []

        # Ohne "Passt" wird nichts gemerkt, auch wenn wieder hart empfohlen wird.
        client.put("/api/today/reaction", json={"day": "2026-12-02", "reaction": None})
        assert content(client)["recommendation"]["rule"] == "rhythm_hard"
        assert stored_plans(tmp_path) == []


def test_decisions_of_the_earlier_version_still_count(tmp_path: Path) -> None:
    """Vor US-17 hießen die Entscheidungen "make_up" und "skip"."""
    found = Coach(tmp_path)
    found.now = TUESDAY + timedelta(days=2)
    with found.client() as client:
        client.put("/api/profile", json={"goal": "fitness", "max_hr": 200})
        for week in range(4):
            upload(client, fit(found.now, 7 * week + 2, 55))
            upload(client, fit(found.now, 7 * week + 5, 75))
            if week:
                upload(client, fit(found.now, 7 * week + 1, 40, hr=195))
        assert content(client)["proposal"]["kind"] == "make_up"
    engine = create_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO day_choice (day, choice) VALUES ('2026-12-03', 'make_up')"))
    engine.dispose()

    with found.client() as client:
        found_content = content(client)
        assert found_content["recommendation"]["rule"] == "make_up"
        assert found_content["proposal"]["choice"] == "accept"
