"""Pause von "Fühl mich nicht gut" bis "Wieder fit" und der Wiedereinstieg (US-38)."""

from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from activity_files import make_fit
from app.clock import get_now
from app.coach.pauses import SickPause
from app.coach.rules import Recommendation, recommend
from app.coach.training import History, Intervals, Run
from app.main import create_app

# Ein Mittwoch, sonst ein harter Tag.
DAY = date(2026, 12, 2)
FOUR_BY_FOUR = Intervals(4, 240, 180)
# Dienstag locker, Mittwoch hart, Samstag lang.
WEEK = {1: (55, False), 2: (40, True), 5: (75, False)}


def ago(days: int) -> date:
    return DAY - timedelta(days=days)


def advise(last_run: date, *pauses: SickPause, extra: tuple[date, ...] = ()) -> Recommendation:
    """Zehn Wochen im Rhythmus bis last_run, danach nur noch die lockeren Läufe in extra."""
    days = [ago(days) for days in range(70, 0, -1)]
    runs = [
        Run(index, day, 8000, *WEEK[day.weekday()], FOUR_BY_FOUR if day.weekday() == 2 else None)
        for index, day in enumerate(days)
        if day.weekday() in WEEK and day <= last_run
    ]
    runs += [Run(100 + index, day, 5000, 40, False) for index, day in enumerate(extra)]
    return recommend("half_marathon", History(DAY, runs, pauses), True)


# --- Regeln ---


@pytest.mark.parametrize(
    ("pause", "easy"),
    [(1, 0), (2, 3), (3, 3), (4, 4), (9, 9), (14, 14)],
)
def test_days_after_a_pause_are_easy_only(pause: int, easy: int) -> None:
    def after(days: int) -> Recommendation:
        """Seit so vielen Tagen wieder fit."""
        fit = ago(days)
        start = fit - timedelta(days=pause)
        runs = tuple(ago(back) for back in range(days, 1, -2))
        return advise(start - timedelta(days=1), SickPause(start, fit), extra=runs)

    if easy:
        last = after(easy - 1)
        assert last.rule == "after_pause"
        assert not {session.kind for session in last.on_request} & {"hard", "long"}
    assert after(easy).rule != "after_pause"


def test_long_pause_leads_to_the_long_comeback() -> None:
    result = advise(ago(16), SickPause(ago(15), DAY))

    assert result.rule == "comeback"


def test_first_half_is_shorter_and_not_on_consecutive_days() -> None:
    pause = SickPause(ago(9), ago(1))

    first = advise(ago(10), pause).session
    assert first.kind == "easy" and first.minutes and first.minutes[1] < 45
    assert advise(ago(10), pause, extra=(ago(1),)).session.kind == "rest"


def test_relapse_counts_the_days_before() -> None:
    # Vier Tage Pause, zwei Tage später noch einmal drei.
    pauses = (SickPause(ago(9), ago(5)), SickPause(ago(3), DAY))

    assert advise(ago(10), *pauses).facts[0].endswith("7 Tage")


@pytest.mark.parametrize(
    ("last_run", "extra", "rule"),
    [
        (ago(8), (), "rhythm_hard"),
        (ago(15), (), "after_pause"),
        (ago(18), (ago(4),), "after_pause"),
        # Der zweite Lauf nicht gleich am nächsten Tag, sonst wäre die Woche danach schon voll.
        (ago(18), (ago(1),), "after_pause"),
        # Nach zwei lockeren Läufen geht es im Rhythmus weiter.
        (ago(18), (ago(6), ago(4)), "rhythm_hard"),
    ],
)
def test_days_without_runs_and_without_report(
    last_run: date, extra: tuple[date, ...], rule: str
) -> None:
    assert advise(last_run, extra=extra).rule == rule


# --- Endpunkte ---

NOW = datetime(2026, 12, 2, 11, tzinfo=timezone.utc)


def open_app(tmp_path: Path, days: int = 0) -> TestClient:
    app = create_app(tmp_path / "test.db")
    app.dependency_overrides[get_now] = lambda: NOW + timedelta(days=days)
    return TestClient(app)


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with open_app(tmp_path) as client:
        client.put("/api/profile", json={"goal": "fitness", "max_hr": None})
        for days in range(1, 36):
            minutes = {1: 55, 2: 40, 5: 75}.get(ago(days).weekday())
            if minutes:
                upload(client, NOW - timedelta(days=days), minutes)
        client.put("/api/today/reaction", json={"day": DAY.isoformat(), "reaction": "unwell"})
        yield client


def upload(client: TestClient, start: datetime, minutes: int) -> None:
    content = make_fit(start=start, timer_s=60 * minutes, elapsed_s=60 * minutes)
    answer = client.post(
        "/api/activities/import?filename=lauf.fit",
        content=content,
        headers={"Content-Type": "application/octet-stream"},
    )
    assert answer.is_success


def content(client: TestClient) -> dict[str, Any]:
    return client.get("/api/today").json()["content"]


def fit(client: TestClient, days: int, since: int) -> int:
    body = {"day": ago(-days).isoformat(), "since": ago(-since).isoformat()}
    return client.put("/api/today/fit", json=body).status_code


def test_pause_lasts_until_fit_again(client: TestClient, tmp_path: Path) -> None:
    with open_app(tmp_path, days=4) as later:
        found = content(later)
        assert (found["reaction"], found["recommendation"]["rule"]) == ("unwell", "unwell")
        assert found["proposal"] is None
        assert found["pause"] == {
            "start": "2026-12-02",
            "fit": None,
            "latest": "2026-12-06",
            "can_change": False,
        }

        assert fit(later, 4, since=0) == 422
        assert fit(later, 4, since=5) == 422
        assert fit(later, 4, since=4) == 200
        found = content(later)
        assert (found["reaction"], found["recommendation"]["rule"]) == (None, "after_pause")
        # Doch schon nach einem Tag wieder fit: Alles geht normal weiter.
        assert fit(later, 4, since=1) == 200
        assert content(later)["recommendation"]["rule"] != "after_pause"
        # Vertippt: Auch das lässt sich noch ändern.
        assert content(later)["pause"]["can_change"]
        assert fit(later, 4, since=3) == 200


def test_run_ends_the_pause_and_the_day_can_be_corrected(
    client: TestClient, tmp_path: Path
) -> None:
    with open_app(tmp_path, days=6) as later:
        upload(later, NOW + timedelta(days=5), 30)
        found = content(later)
        assert found["reaction"] is None
        assert (found["pause"]["fit"], found["pause"]["latest"]) == ("2026-12-07", "2026-12-07")

        assert fit(later, 6, since=6) == 422
        assert fit(later, 6, since=1) == 200
        assert content(later)["pause"]["can_change"]
    # Fünf Tage Pause, fünf Tage locker: Danach würde ein anderer Tag nichts mehr ändern.
    with open_app(tmp_path, days=10) as much_later:
        assert not content(much_later)["pause"]["can_change"]


def test_unwell_can_be_taken_back_on_the_same_day(client: TestClient) -> None:
    client.put("/api/today/reaction", json={"day": DAY.isoformat(), "reaction": None})

    found = content(client)
    assert (found["reaction"], found["pause"]) == (None, None)
