"""Feedback zur Empfehlung: hilfreich oder nicht, einmal pro Tag (US-11)."""

from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.main import create_app
from app.routers.dashboard import get_now
from test_note import FakeAi, answer
from test_reaction import NOW, fit, react, upload

URL = "/api/today/feedback"
DAY = "2026-12-02"


def make_client(path: Path, ai: FakeAi | None = None) -> TestClient:
    app = create_app(path / "test.db", ai)
    app.dependency_overrides[get_now] = lambda: NOW
    return TestClient(app)


@pytest.fixture
def ai() -> FakeAi:
    return FakeAi()


@pytest.fixture
def client(tmp_path: Path, ai: FakeAi) -> Iterator[TestClient]:
    """Mittwochs hart, heute ist Mittwoch."""
    with make_client(tmp_path, ai) as test_client:
        test_client.put("/api/profile", json={"goal": "fitness", "max_hr": 200})
        for week in range(4):
            upload(test_client, fit(7 * week + 1, 55))
            upload(test_client, fit(7 * week + 4, 75))
            upload(test_client, fit(7 * week + 7, 40, hr=195))
        yield test_client


def content(client: TestClient) -> dict[str, Any]:
    return client.get("/api/today").json()["content"]


def rate(client: TestClient, rating: str = "helpful", **values: Any) -> Any:
    body = {"day": DAY, "key": content(client)["recommendation_key"], "rating": rating, **values}
    return client.post(URL, json=body)


def stored(path: Path) -> list[dict[str, Any]]:
    engine = create_engine(f"sqlite:///{(path / 'test.db').as_posix()}")
    with engine.connect() as connection:
        rows = connection.execute(text("SELECT * FROM day_feedback ORDER BY created_at"))
        found = [dict(row._mapping) for row in rows]
    engine.dispose()
    return found


def test_without_feedback(client: TestClient) -> None:
    found = content(client)

    assert found["feedback"] is None


def test_feedback_is_stored_with_the_recommendation(client: TestClient, tmp_path: Path) -> None:
    response = rate(client, "not_helpful", comment="  Zu hart nach der Woche  ", text_source="ai")

    assert response.status_code == 201
    assert response.json() == {"rating": "not_helpful", "comment": "Zu hart nach der Woche"}
    assert content(client)["feedback"] == response.json()
    [row] = stored(tmp_path)
    assert row["day"] == DAY
    assert row["rule"] == "rhythm_hard"
    assert '"kind": "hard"' in row["session"]
    assert row["adjustment"] is None
    assert row["with_note"] == 0
    assert row["text_source"] == "ai"


def test_feedback_is_kept_after_restart(client: TestClient, tmp_path: Path) -> None:
    rate(client)

    with make_client(tmp_path) as restarted:
        assert content(restarted)["feedback"] == {"rating": "helpful", "comment": None}


def test_one_feedback_per_day(client: TestClient, tmp_path: Path) -> None:
    """Gespeichert ist die Empfehlung beim Absenden. Spätere Änderungen fragen nicht neu."""
    rate(client, "helpful")

    react(client, "less_time")
    found = content(client)
    assert found["feedback"] == {"rating": "helpful", "comment": None}
    assert rate(client, "not_helpful").status_code == 409
    [row] = stored(tmp_path)
    assert row["adjustment"] is None
    assert '"kind": "hard"' in row["session"]


def test_feedback_stores_the_adjustment_shown(client: TestClient, tmp_path: Path) -> None:
    react(client, "less_time")

    rate(client, comment="   ")

    [row] = stored(tmp_path)
    assert row["adjustment"] == "less_time"
    assert row["rule"] == "less_time"
    assert row["comment"] is None


def test_feedback_after_a_note_does_not_store_the_note(
    client: TestClient, ai: FakeAi, tmp_path: Path
) -> None:
    client.put("/api/ai/note-consent", json={"consent": True})
    ai.answer = answer(1)
    sent = client.put("/api/today/note", json={"day": DAY, "text": "Knie zwickt seit gestern"})
    assert sent.json()["result"] == "chosen"

    assert rate(client, text_source="ai").status_code == 201
    [row] = stored(tmp_path)
    assert row["with_note"] == 1
    assert "Knie" not in str(row)


def test_feedback_for_tomorrow_after_todays_run(client: TestClient) -> None:
    upload(client, fit(0, 40))
    key = content(client)["recommendation_key"]

    body = {"key": key, "rating": "helpful"}
    assert client.post(URL, json={"day": DAY, **body}).status_code == 409
    assert client.post(URL, json={"day": "2026-12-03", **body}).status_code == 201


def test_outdated_recommendation_is_rejected(client: TestClient, tmp_path: Path) -> None:
    key = content(client)["recommendation_key"]
    react(client, "unwell")

    response = client.post(URL, json={"day": DAY, "key": key, "rating": "helpful"})

    assert response.status_code == 409
    assert stored(tmp_path) == []


@pytest.mark.parametrize(
    "values",
    [
        {"rating": "great"},
        {"rating": None},
        {"comment": "x" * 501},
        {"text_source": "fallback"},
    ],
)
def test_invalid_feedback_is_rejected(client: TestClient, values: dict[str, Any]) -> None:
    body = {"day": DAY, "key": content(client)["recommendation_key"], "rating": "helpful"}

    assert client.post(URL, json={**body, **values}).status_code == 422


def test_feedback_without_profile_is_rejected(tmp_path: Path) -> None:
    with make_client(tmp_path) as empty:
        response = empty.post(URL, json={"day": DAY, "key": "x", "rating": "helpful"})

        assert response.status_code == 409


def test_feedback_only_shows_on_its_day(client: TestClient, tmp_path: Path) -> None:
    rate(client)

    app = create_app(tmp_path / "test.db")
    app.dependency_overrides[get_now] = lambda: NOW + timedelta(days=1)
    with TestClient(app) as next_day:
        assert content(next_day)["feedback"] is None
