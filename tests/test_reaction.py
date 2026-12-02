"""Rückmeldung zum Tag: "Passt", "Weniger Zeit", "Fühl mich nicht gut" (US-08)."""

from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from activity_files import make_fit
from app.coach.rules import Recommendation, Session, recommend
from app.coach.training import History, Intervals, Run
from app.main import create_app
from app.routers.dashboard import get_now

DAY = date(2026, 12, 2)
FOUR_BY_FOUR = Intervals(4, 240, 180)
# Dienstag locker, Mittwoch hart, Samstag lang.
WEEK: dict[int, tuple[float, bool]] = {1: (55, False), 2: (40, True), 5: (75, False)}


def history(day: date = DAY, without: list[date] | None = None) -> History:
    runs = []
    for days in range(1, 36):
        current = day - timedelta(days=days)
        if current.weekday() in WEEK and current not in (without or []):
            minutes, hard = WEEK[current.weekday()]
            runs.append(Run(len(runs), current, 8000, minutes, hard, FOUR_BY_FOUR if hard else None))
    return History(day, sorted(runs, key=lambda run: run.day))


def advise(day: date = DAY, **changes: Any) -> Recommendation:
    return recommend("fitness", history(day, changes.pop("without", None)), True, **changes)


# --- Fühl mich nicht gut ---


@pytest.mark.parametrize("day", [DAY + timedelta(days=offset) for offset in range(7)])
def test_unwell_means_rest_on_every_day(day: date) -> None:
    result = advise(day, reaction="unwell")

    assert (result.rule, result.session, result.alternatives) == ("unwell", Session("rest"), [])
    assert result.rule_text == "dein Befinden geht vor"
    assert result.facts == [
        "Du fühlst dich nicht gut.",
        "Das Training läuft dir nicht weg. Danach geht es wie gewohnt weiter.",
    ]
    assert result.used_runs == []
    assert result.proposal is None


def test_unwell_also_with_too_little_data() -> None:
    result = recommend("fitness", History(DAY, []), True, reaction="unwell")

    assert result.rule == "unwell"
    assert not result.is_general


def test_unwell_also_after_accepting_a_proposal() -> None:
    thursday = DAY + timedelta(days=1)

    result = advise(thursday, without=[DAY], choice="accept", reaction="unwell")

    assert result.rule == "unwell"


# --- Weniger Zeit ---


@pytest.mark.parametrize(
    ("day", "planned"),
    [
        (DAY - timedelta(days=1), "Geplant war: locker, 50–60 min"),
        (DAY, "Geplant war: hart, 45–50 min"),  # Schwelle 3 × 8 nach 4 × 4
        (DAY + timedelta(days=3), "Geplant war: lang, 75–80 min"),
    ],
)
def test_less_time_means_a_short_easy_run(day: date, planned: str) -> None:
    result = advise(day, reaction="less_time")

    assert (result.rule, result.rule_text) == ("less_time", "weniger Zeit")
    assert result.session == Session("short", (20, 30))
    assert result.alternatives == [Session("rest")]
    assert result.facts == ["Du hast heute weniger Zeit.", planned]
    # Die Läufe hinter der eigentlichen Empfehlung bleiben genannt.
    assert result.used_runs == advise(day).used_runs


def test_less_time_after_a_short_run_was_planned() -> None:
    days = (27, 26, 24, 23, 9, 5)
    runs = [Run(index, DAY - timedelta(days=day), 1, 45, False) for index, day in enumerate(days)]
    runs.append(Run(9, DAY - timedelta(days=1), 1, 45, True))

    assert recommend("10k", History(DAY, runs), True).rule == "day_after_hard_or_long"
    result = recommend("10k", History(DAY, runs), True, reaction="less_time")

    assert result.facts[1] == "Geplant war: kurz und locker, 25–35 min"


def test_less_time_tomorrow() -> None:
    result = recommend("fitness", history(), False, reaction="less_time")

    assert result.facts[0] == "Du hast morgen weniger Zeit."


@pytest.mark.parametrize("day", [DAY + timedelta(days=1), DAY + timedelta(days=4)])
def test_less_time_does_not_change_a_rest_day(day: date) -> None:
    assert advise(day, reaction="less_time") == advise(day)


@pytest.mark.parametrize(("usual", "expected"), [(20, (20, 25)), (25, (20, 30)), (45, (20, 30))])
def test_less_time_is_never_longer_than_planned(usual: float, expected: tuple[int, int]) -> None:
    """Geplant sind locker 20–25, 25–30 und 40–50 Minuten."""
    days = (13, 11, 9, 5, 3)
    runs = [Run(index, DAY - timedelta(days=day), 1, usual, False) for index, day in enumerate(days)]

    result = recommend("10k", History(DAY, runs), True, reaction="less_time")

    assert result.session.minutes == expected


def test_less_time_keeps_the_general_hint() -> None:
    result = recommend("10k", History(DAY, []), True, reaction="less_time")

    assert result.is_general


def test_less_time_replaces_an_accepted_make_up() -> None:
    thursday = DAY + timedelta(days=1)

    result = advise(thursday, without=[DAY], choice="accept", reaction="less_time")

    assert result.rule == "less_time"
    assert result.facts[1] == "Geplant war: hart, 45–50 min"
    # Solange weniger Zeit gilt, wird nichts zum Nachholen angeboten.
    assert result.proposal is None


def test_less_time_replaces_an_accepted_offer() -> None:
    """Dienstag, Donnerstag und Samstag locker: Am Dienstag wird hart angeboten."""
    easy = {1: 50, 3: 50, 5: 50}
    runs = [
        Run(index, DAY - timedelta(days=days), 8000, easy[(DAY - timedelta(days=days)).weekday()], False)
        for index, days in enumerate(range(35, 0, -1))
        if (DAY - timedelta(days=days)).weekday() in easy
    ]
    tuesday = History(DAY - timedelta(days=1), [run for run in runs if run.day < DAY - timedelta(days=1)])

    accepted = recommend("10k", tuesday, True, "accept")
    result = recommend("10k", tuesday, True, "accept", "less_time")

    assert accepted.rule == "hard_offer"
    assert result.rule == "less_time"
    assert result.facts[1] == "Geplant war: hart, 35–40 min"
    assert result.proposal is None


def test_less_time_on_a_rest_day_keeps_the_proposal() -> None:
    thursday = DAY + timedelta(days=1)

    result = advise(thursday, without=[DAY], reaction="less_time")

    assert result.rule == "rhythm_rest"
    assert result.proposal is not None


# --- Passt ---


@pytest.mark.parametrize("day", [DAY + timedelta(days=offset) for offset in range(7)])
def test_fits_changes_nothing(day: date) -> None:
    assert advise(day, reaction="fits") == advise(day)


# --- Endpunkt ---

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
URL = "/api/today/reaction"


def fit(days_ago: int, minutes: float, hr: int = 130) -> bytes:
    start = NOW - timedelta(days=days_ago, hours=4)
    return make_fit(start=start, timer_s=minutes * 60, elapsed_s=minutes * 60, record_hrs=(hr,) * 60)


def upload(client: TestClient, content: bytes) -> None:
    client.post(
        "/api/activities/import?filename=lauf.fit",
        content=content,
        headers={"Content-Type": "application/octet-stream"},
    )


def make_client(path: Path, now: datetime = NOW) -> TestClient:
    app = create_app(path / "test.db")
    app.dependency_overrides[get_now] = lambda: now
    return TestClient(app)


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    """Mittwochs hart, heute ist Mittwoch."""
    with make_client(tmp_path) as test_client:
        test_client.put("/api/profile", json={"goal": "fitness", "max_hr": 200})
        for week in range(4):
            upload(test_client, fit(7 * week + 1, 55))
            upload(test_client, fit(7 * week + 4, 75))
            upload(test_client, fit(7 * week + 7, 40, hr=195))
        yield test_client


def content(client: TestClient) -> dict[str, Any]:
    return client.get("/api/today").json()["content"]


def react(client: TestClient, reaction: object, day: str = "2026-12-02") -> int:
    return client.put(URL, json={"day": day, "reaction": reaction}).status_code


def test_without_reaction(client: TestClient) -> None:
    found = content(client)

    assert found["reaction"] is None
    assert found["can_shorten"] is True
    assert found["recommendation"]["rule"] == "rhythm_hard"


@pytest.mark.parametrize(
    ("reaction", "rule", "headline"),
    [
        ("fits", "rhythm_hard", "Heute darf es schneller werden."),
        ("less_time", "less_time", "Heute reicht etwas Kurzes."),
        ("unwell", "unwell", "Heute ist Pause dran."),
    ],
)
def test_reaction_is_stored_and_applied(
    client: TestClient, reaction: str, rule: str, headline: str
) -> None:
    answer = client.put(URL, json={"day": "2026-12-02", "reaction": reaction})

    assert answer.status_code == 200
    assert answer.json() == client.get("/api/today").json()
    found = content(client)
    assert found["reaction"] == reaction
    assert found["recommendation"]["rule"] == rule
    assert found["headline"].endswith(headline)


def test_reaction_can_be_changed_and_taken_back(client: TestClient) -> None:
    react(client, "unwell")
    react(client, "less_time")
    assert content(client)["reaction"] == "less_time"

    assert react(client, None) == 200
    found = content(client)
    assert found["reaction"] is None
    assert found["recommendation"]["rule"] == "rhythm_hard"


def test_reaction_is_kept_after_restart(client: TestClient, tmp_path: Path) -> None:
    react(client, "unwell")

    with make_client(tmp_path) as restarted:
        assert content(restarted)["reaction"] == "unwell"


def test_reaction_only_applies_to_its_day(client: TestClient, tmp_path: Path) -> None:
    react(client, "unwell")

    with make_client(tmp_path, NOW + timedelta(days=1)) as next_day:
        found = content(next_day)
        assert found["reaction"] is None
        assert found["recommendation"]["rule"] != "unwell"


def test_reaction_for_tomorrow_after_todays_run(client: TestClient) -> None:
    upload(client, make_fit(start=NOW - timedelta(hours=2), timer_s=2400, elapsed_s=2400))

    assert react(client, "unwell") == 409
    assert react(client, "unwell", "2026-12-03") == 200
    assert content(client)["recommendation"]["rule"] == "unwell"


@pytest.mark.parametrize("day", ["2026-12-01", "2026-12-03"])
def test_reaction_for_another_day_is_rejected(client: TestClient, day: str) -> None:
    assert react(client, "unwell", day) == 409
    assert content(client)["reaction"] is None


def test_less_time_on_a_rest_day_is_rejected(client: TestClient, tmp_path: Path) -> None:
    with make_client(tmp_path, NOW + timedelta(days=1)) as thursday:
        assert content(thursday)["can_shorten"] is False
        assert react(thursday, "less_time", "2026-12-03") == 409
        assert react(thursday, "unwell", "2026-12-03") == 200
        assert react(thursday, "fits", "2026-12-03") == 200


def test_less_time_cannot_be_avoided_by_unwell_first(client: TestClient, tmp_path: Path) -> None:
    """Der Ruhetag durch "nicht gut" zählt nicht, gekürzt werden kann trotzdem."""
    react(client, "unwell")

    assert content(client)["can_shorten"] is True
    assert react(client, "less_time") == 200
    assert content(client)["can_shorten"] is True


@pytest.mark.parametrize("reaction", ["passt", "", 1, "make_up"])
def test_unknown_reaction_is_rejected(client: TestClient, reaction: object) -> None:
    assert react(client, reaction) == 422


def test_reaction_without_runs_or_profile_is_rejected(tmp_path: Path) -> None:
    with make_client(tmp_path) as empty:
        assert react(empty, "unwell") == 409
        empty.put("/api/profile", json={"goal": "fitness"})
        assert react(empty, "unwell") == 409


def test_proposal_is_hidden_while_unwell(tmp_path: Path) -> None:
    """Am Donnerstag fehlen die Intervalle vom Mittwoch."""
    thursday = NOW + timedelta(days=1)
    with make_client(tmp_path, thursday) as found_client:
        found_client.put("/api/profile", json={"goal": "fitness", "max_hr": 200})
        for week in range(4):
            upload(found_client, fit(7 * week + 1, 55))
            upload(found_client, fit(7 * week + 4, 75))
            if week:
                upload(found_client, fit(7 * week, 40, hr=195))
        assert content(found_client)["proposal"] is not None

        react(found_client, "unwell", "2026-12-03")
        assert content(found_client)["proposal"] is None
        choice = {"day": "2026-12-03", "choice": "accept"}
        assert found_client.put("/api/today/choice", json=choice).status_code == 409

        react(found_client, None, "2026-12-03")
        assert content(found_client)["proposal"] is not None
