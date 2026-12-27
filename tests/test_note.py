"""Hinweis zum Tag: Die KI wählt aus dem, was die Regeln erlauben (US-15). Ohne echten Dienst."""

import json
import logging
from collections.abc import Iterator
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from activity_files import make_fit
from app.coach import choices, note_ai
from app.coach.choices import Note
from app.coach.rules import REST, Caution, Limit, Move, Proposal, Recommendation, Session
from app.coach.training import Intervals
from app.main import create_app
from app.clock import get_now

# Dienstag. Gelaufen wird dienstags, donnerstags und samstags locker. Die Regeln planen
# heute locker und bieten eine harte Einheit an (US-17).
TUESDAY = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
DAY = "2026-12-01"
URL = "/api/today/note"
EASY = {"kind": "easy", "minutes": [45, 55], "intervals": None, "focus": None, "stage": None}
HARD = {
    "kind": "hard",
    "minutes": [35, 40],
    "intervals": {"count": 3, "work_s": 300, "rest_s": 120},
    "focus": "threshold",
    "stage": 1,
}
# Auf Wunsch geht auch die andere Art Intervalle (US-29).
VO2MAX = {
    "kind": "hard",
    "minutes": [30, 35],
    "intervals": {"count": 4, "work_s": 120, "rest_s": 120},
    "focus": "vo2max",
    "stage": 1,
}
SHORT = {"kind": "short", "minutes": [30, 40], "intervals": None, "focus": None, "stage": None}
LESS_TIME = {"kind": "short", "minutes": [20, 30], "intervals": None, "focus": None, "stage": None}
REST_DATA = {"kind": "rest", "minutes": None, "intervals": None, "focus": None, "stage": None}
REASON = "Nach wenig Schlaf ist heute ein Ruhetag sinnvoll."


class FakeAi:
    model = "test-modell"
    host = "ki.example"

    def __init__(self) -> None:
        self.answer: str = answer(6)
        self.error: Exception | None = None
        self.messages: list[str] = []

    def complete(self, instructions: str, message: str, as_json: bool = False) -> str:
        assert instructions == note_ai.INSTRUCTIONS and as_json
        self.messages.append(message)
        if self.error:
            raise self.error
        return self.answer


def answer(choice: Any, reason: Any = REASON) -> str:
    return json.dumps({"wahl": choice, "begruendung": reason})


class Coach:
    def __init__(self, path: Path, ai: FakeAi | None) -> None:
        self.path, self.ai, self.now = path, ai, TUESDAY

    def client(self) -> TestClient:
        app = create_app(self.path / "test.db", self.ai)
        app.dependency_overrides[get_now] = lambda: self.now
        return TestClient(app)


@pytest.fixture
def ai() -> FakeAi:
    return FakeAi()


@pytest.fixture
def coach(tmp_path: Path, ai: FakeAi) -> Iterator[tuple[Coach, TestClient]]:
    found = Coach(tmp_path, ai)
    with found.client() as client:
        client.put("/api/profile", json={"goal": "10k", "max_hr": 200})
        for week in range(5):
            for days in (7 * week + 3, 7 * week + 5, 7 * week + 7):
                start = TUESDAY - timedelta(days=days, hours=4)
                client.post(
                    "/api/activities/import?filename=lauf.fit",
                    content=make_fit(
                        start=start,
                        timer_s=3000,
                        elapsed_s=3000,
                        record_hrs=(130,) * 60,
                        with_position=True,
                        workout_name="Seerunde Konstanz",
                    ),
                    headers={"Content-Type": "application/octet-stream"},
                )
        yield found, client


@pytest.fixture
def client(coach: tuple[Coach, TestClient]) -> TestClient:
    """Mit Einwilligung."""
    found = coach[1]
    assert found.put("/api/ai/note-consent", json={"consent": True}).json()["note_consent"]
    return found


def send(client: TestClient, note: str | None, day: str = DAY) -> dict[str, Any]:
    response = client.put(URL, json={"day": day, "text": note})
    assert response.status_code == 200, response.text
    return response.json()


def content(client: TestClient) -> dict[str, Any]:
    return client.get("/api/today").json()["content"]


def stored_notes(path: Path) -> list[str]:
    engine = create_engine(f"sqlite:///{(path / 'test.db').as_posix()}")
    with engine.connect() as connection:
        found = [row[0] for row in connection.execute(text("SELECT text FROM day_note"))]
    engine.dispose()
    return found


# --- Endpunkt ---


def test_ai_chooses_from_what_the_rules_allow(client: TestClient, ai: FakeAi) -> None:
    before = content(client)
    assert before["recommendation"]["session"] == EASY and before["proposal"] is not None

    result = send(client, "  Hab heute schlecht geschlafen.  ")

    assert result["result"] == "chosen"
    found = result["today"]["content"]
    assert found["recommendation"]["session"] == REST_DATA
    assert found["headline"].endswith("Heute ist Pause dran.")
    assert found["can_shorten"] is False
    # Mit dem Hinweis ist entschieden, das Angebot verschwindet.
    assert found["proposal"] is None
    assert found["note"] == {
        "text": "Hab heute schlecht geschlafen.",
        "planned": EASY,
        "options": [EASY, HARD, VO2MAX, SHORT, LESS_TIME, REST_DATA],
        "chosen": 5,
        "reason": REASON,
        "model": "test-modell",
        "complaint": False,
        "alternative": None,
        "accepted": None,
        "to_plan": False,
        "plan_day": None,
    }
    # "Warum gerade das?" begründet den Hinweis und nennt, was geplant war.
    assert found["recommendation"]["rule_text"] == "auf deinen Hinweis an den Coach geändert"
    assert found["recommendation"]["facts"] == [
        f"Geplant war: locker, 45–55 min ({before['recommendation']['rule_text']})"
    ]
    assert found["used_runs"] == []
    assert content(client) == found


def test_only_summaries_and_the_note_are_sent(client: TestClient, ai: FakeAi) -> None:
    send(client, "Hab heute schlecht geschlafen.")

    [message] = ai.messages
    lines = message.splitlines()
    assert lines[0] == "Tag der Empfehlung: heute, Dienstag, 01.12."
    assert lines[-10:] == [
        "Das geht:",
        "1. geplant: lockerer Lauf, 45–55 min",
        "2. für „hart“: Schwellenintervalle 3 × 5 min, dazwischen 2 min Traben, mit Ein- und "
        "Auslaufen insgesamt 35–40 min. Im Wechsel ist Schwelle als Nächstes dran. Passt, in den "
        "2 Tagen davor war nichts Hartes.",
        "3. für „hart“: VO2max-Intervalle 4 × 2 min, dazwischen 2 min Traben, mit Ein- und "
        "Auslaufen insgesamt 30–35 min. Im Wechsel wäre Schwelle dran, VO2max geht aber genauso. "
        "Passt, in den 2 Tagen davor war nichts Hartes.",
        "4. leichter: kurzer lockerer Lauf, 30–40 min",
        "5. leichter: kurzer lockerer Lauf, 20–30 min",
        "6. leichter: Ruhetag",
        "Das geht nicht:",
        "für „lang“: In deinem Wochenrhythmus gibt es keinen langen Lauf.",
        "Hinweis: „Hab heute schlecht geschlafen.“",
    ]
    for private in ("Seerunde", "Konstanz", "47.", "lauf.fit", "{"):
        assert private not in message


def test_choosing_the_offer_counts_as_accepted(
    coach: tuple[Coach, TestClient], client: TestClient, ai: FakeAi
) -> None:
    ai.answer = answer(2, "Du fühlst dich frisch, heute darf es schneller werden.")

    found = send(client, "Fühl mich super und hab Lust auf was Schnelles!")["today"]["content"]

    assert found["recommendation"]["rule"] == "hard_offer"
    assert found["recommendation"]["session"] == HARD
    assert found["proposal"] is None
    assert found["note"]["chosen"] == 1
    # Die Intervalle sind gemerkt wie bei einem angenommenen Angebot.
    engine = create_engine(f"sqlite:///{(coach[0].path / 'test.db').as_posix()}")
    with engine.connect() as connection:
        plans = list(connection.execute(text("SELECT day, count FROM planned_workout")))
    engine.dispose()
    assert [tuple(row) for row in plans] == [(DAY, 3)]


def test_short_run_instead_of_a_free_day(
    coach: tuple[Coach, TestClient], client: TestClient, ai: FakeAi
) -> None:
    coach[0].now = TUESDAY - timedelta(days=1)
    before = content(client)
    assert (before["recommendation"]["rule"], before["recommendation"]["session"]) == (
        "rhythm_rest",
        REST_DATA,
    )
    ai.answer = answer(2, "Am freien Tag passt ein kurzer lockerer Lauf.")

    found = send(client, "Hab heute frei und Lust zu laufen.", "2026-11-30")["today"]["content"]

    assert "2. für „laufen“: kurzer lockerer Lauf" in ai.messages[0]
    assert found["recommendation"]["session"]["kind"] == "short"
    assert found["headline"].endswith("Heute reicht etwas Kurzes.")
    # Kürzer geht es nicht, der Tag war ohnehin frei.
    assert found["can_shorten"] is False


def test_alternative_can_be_accepted_or_dismissed(
    coach: tuple[Coach, TestClient], client: TestClient, ai: FakeAi
) -> None:
    coach[0].now = TUESDAY - timedelta(days=1)
    day = "2026-11-30"
    ai.answer = json.dumps(
        {"wahl": 1, "begruendung": "Heute bleibt es beim freien Tag.", "alternative": 2}
    )

    found = send(client, "Hätte Lust auf Intervalle.", day)["today"]["content"]

    assert found["recommendation"]["session"] == REST_DATA
    assert found["note"]["alternative"]["kind"] == "short"
    assert found["note"]["accepted"] is None

    response = client.put(f"{URL}/alternative", json={"day": day, "accept": True})
    assert response.status_code == 200, response.text
    accepted = response.json()["content"]
    assert accepted["recommendation"]["session"] == found["note"]["alternative"]
    assert accepted["note"]["accepted"] is True
    assert content(client) == accepted
    # Entschieden ist entschieden, etwa in einem zweiten Tab.
    assert client.put(f"{URL}/alternative", json={"day": day, "accept": False}).status_code == 409

    removed = send(client, None, day)["today"]["content"]
    assert removed["note"] is None and removed["recommendation"]["session"] == REST_DATA
    assert client.put(f"{URL}/alternative", json={"day": day, "accept": True}).status_code == 409

    send(client, "Hätte Lust auf Intervalle.", day)
    client.put(f"{URL}/alternative", json={"day": day, "accept": False})
    dismissed = content(client)
    assert dismissed["note"]["accepted"] is False
    assert dismissed["recommendation"]["session"] == REST_DATA


@pytest.mark.parametrize(
    ("other_day", "to_plan", "plan_day"),
    [
        ("morgen", True, "2026-12-02"),
        ("Freitag", True, "2026-12-04"),
        # Mehrere Tage: ohne Auswahl.
        ("woche", True, None),
        # Über den Tag der Empfehlung, einen Dienstag, entscheidet der Coach selbst.
        ("Dienstag", False, None),
        (None, False, None),
    ],
)
def test_other_days_lead_to_the_planning(
    client: TestClient, ai: FakeAi, other_day: str | None, to_plan: bool, plan_day: str | None
) -> None:
    before = content(client)["recommendation"]
    ai.answer = json.dumps({"wahl": 1, "anderer_tag": other_day, "begruendung": REASON})

    after = send(client, "Dann habe ich keine Zeit")["today"]["content"]

    assert (after["note"]["to_plan"], after["note"]["plan_day"]) == (to_plan, plan_day)
    # Der Coach ändert selbst keinen anderen Tag.
    assert after["recommendation"]["session"] == before["session"]
    assert not any(day["is_own"] for day in after["preview"])


def test_today_is_eased_and_stays_so_after_planning(client: TestClient, ai: FakeAi) -> None:
    ai.answer = json.dumps({"wahl": 6, "anderer_tag": "morgen", "begruendung": REASON})
    note = send(client, "Heute keine Zeit, lieber morgen")["today"]["content"]
    assert note["recommendation"]["session"]["kind"] == "rest" and note["note"]["to_plan"]

    kinds = [day["kind"] for day in client.get("/api/plan").json()["days"]]
    assert kinds[0] == "rest"
    saved = client.put(
        "/api/plan", json={"day": DAY, "kinds": ["rest", "easy", *kinds[2:]], "later": []}
    )

    assert saved.status_code == 200, saved.text
    assert content(client)["recommendation"]["session"]["kind"] == "rest"


def test_planned_choice_keeps_the_recommendation(client: TestClient, ai: FakeAi) -> None:
    before = content(client)["recommendation"]
    ai.answer = answer(1, "Alles gut, dann bleibt es beim lockeren Lauf.")

    found = send(client, "Alles gut heute.")["today"]["content"]

    assert found["recommendation"] == before
    assert found["note"]["chosen"] == 0


def test_complaints_only_allow_something_lighter(client: TestClient, ai: FakeAi) -> None:
    ai.answer = answer(3, "Mit Beschwerden ist heute ein Ruhetag dran.")

    found = send(client, "Mein Knie tut beim Treppensteigen weh.")["today"]["content"]

    assert ai.messages[0].splitlines()[-5:-1] == [
        "Das geht:",
        "1. leichter: kurzer lockerer Lauf, 30–40 min",
        "2. leichter: kurzer lockerer Lauf, 20–30 min",
        "3. leichter: Ruhetag",
    ]
    assert found["note"]["options"] == [SHORT, LESS_TIME, REST_DATA]
    assert found["note"]["complaint"] is True
    assert found["recommendation"]["session"] == REST_DATA


@pytest.mark.parametrize(
    "reply",
    [
        "kein JSON",
        "[1]",
        answer(0),
        answer(7),
        answer("1"),
        answer(True),
        answer(1.0),
        answer(1, ""),
        answer(1, 42),
        # 90 wurde nicht übergeben.
        answer(1, "Lauf heute 90 Minuten."),
        answer(1, "Lang. " * 200),
    ],
)
def test_unusable_answer_keeps_the_rules(client: TestClient, ai: FakeAi, reply: str) -> None:
    send(client, "Erster Hinweis")
    ai.answer = reply
    before = content(client)

    result = send(client, "Zweiter Hinweis")

    assert result["result"] == "invalid"
    found = result["today"]["content"]
    # Der frühere Hinweis ist verworfen, es gilt die Empfehlung der Regeln.
    assert found["note"] is None
    assert found["recommendation"]["session"] == EASY
    assert found["proposal"] is not None
    assert before["note"] is not None


def test_error_keeps_the_rules(coach: tuple[Coach, TestClient], client: TestClient, ai: FakeAi) -> None:
    send(client, "Erster Hinweis")
    ai.error = TimeoutError()

    result = send(client, "Zweiter Hinweis")

    assert result["result"] == "error"
    assert result["today"]["content"]["note"] is None
    assert result["today"]["content"]["recommendation"]["session"] == EASY
    assert stored_notes(coach[0].path) == []


def test_empty_text_removes_the_note(client: TestClient, ai: FakeAi) -> None:
    send(client, "Hab heute schlecht geschlafen.")

    for empty in ("   ", None):
        result = send(client, empty)
        assert result["result"] == "removed"
        assert result["today"]["content"]["note"] is None
    assert len(ai.messages) == 1


def test_note_needs_consent(coach: tuple[Coach, TestClient], ai: FakeAi) -> None:
    client = coach[1]

    response = client.put(URL, json={"day": DAY, "text": "Hinweis"})

    assert response.status_code == 409
    assert response.json()["detail"] == "Ohne Einwilligung geht kein Hinweis an die KI."
    assert ai.messages == []


def test_revoking_consent_deletes_notes(
    coach: tuple[Coach, TestClient], client: TestClient, ai: FakeAi
) -> None:
    send(client, "Hab heute schlecht geschlafen.")

    assert client.put("/api/ai/note-consent", json={"consent": False}).json()["note_consent"] is False

    assert stored_notes(coach[0].path) == []
    assert content(client)["note"] is None
    assert client.put(URL, json={"day": DAY, "text": "Hinweis"}).status_code == 409


def test_consent_is_kept_until_revoked(coach: tuple[Coach, TestClient], client: TestClient) -> None:
    client.put("/api/ai/note-consent", json={"consent": True})
    with coach[0].client() as restarted:
        assert restarted.get("/api/ai").json()["note_consent"] is True
    # Der Schalter ändert nichts an der Einwilligung.
    client.put("/api/ai", json={"enabled": False})
    client.put("/api/ai", json={"enabled": True})
    assert client.get("/api/ai").json()["note_consent"] is True


def test_nothing_is_sent_when_switched_off_or_without_key(tmp_path: Path, client: TestClient, ai: FakeAi) -> None:
    client.put("/api/ai", json={"enabled": False})
    assert client.put(URL, json={"day": DAY, "text": "Hinweis"}).status_code == 409

    without_key = Coach(tmp_path, None)
    with without_key.client() as other:
        assert other.put(URL, json={"day": DAY, "text": "Hinweis"}).status_code == 409
    assert ai.messages == []


def test_nothing_is_sent_when_feeling_unwell(client: TestClient, ai: FakeAi) -> None:
    client.put("/api/today/reaction", json={"day": DAY, "reaction": "unwell"})

    response = client.put(URL, json={"day": DAY, "text": "Hinweis"})

    assert response.status_code == 409
    assert ai.messages == []


def test_less_time_applies_first(client: TestClient, ai: FakeAi) -> None:
    client.put("/api/today/reaction", json={"day": DAY, "reaction": "less_time"})
    ai.answer = answer(1, "Dann eben kurz und locker.")

    found = send(client, "Hab Lust auf mehr!")["today"]["content"]

    # Nach "Weniger Zeit" gibt es nichts Härteres zur Wahl.
    assert [option["kind"] for option in found["note"]["options"]] == ["short", "rest"]
    assert found["reaction"] == "less_time"


@pytest.mark.parametrize(
    ("reaction", "kept"), [("fits", True), ("less_time", False), ("unwell", False)]
)
def test_reaction_after_the_note(
    client: TestClient, ai: FakeAi, reaction: str, kept: bool
) -> None:
    ai.answer = answer(1, "Alles gut, dann bleibt es beim lockeren Lauf.")
    send(client, "Alles gut heute.")

    client.put("/api/today/reaction", json={"day": DAY, "reaction": reaction})
    client.put("/api/today/reaction", json={"day": DAY, "reaction": None})

    assert (content(client)["note"] is not None) == kept


def test_rest_chosen_by_the_ai_cannot_be_shortened(client: TestClient) -> None:
    send(client, "Hab heute schlecht geschlafen.")

    response = client.put("/api/today/reaction", json={"day": DAY, "reaction": "less_time"})

    assert response.status_code == 409
    assert content(client)["note"] is not None


def test_note_for_tomorrow_still_applies_the_next_day(
    coach: tuple[Coach, TestClient], client: TestClient, ai: FakeAi
) -> None:
    """Nach einem heutigen Lauf gilt die Empfehlung für morgen, der Hinweis auch."""
    client.post(
        "/api/activities/import?filename=heute.fit",
        content=make_fit(
            start=TUESDAY - timedelta(hours=4), timer_s=3000, elapsed_s=3000, record_hrs=(130,) * 60
        ),
        headers={"Content-Type": "application/octet-stream"},
    )
    # Mittwoch ist frei, auf Wunsch geht ein kurzer Lauf.
    assert content(client)["day"] == "2026-12-02"
    ai.answer = answer(2, "Am Mittwoch passt ein kurzer lockerer Lauf.")
    send(client, "Morgen hab ich frei und Lust zu laufen.", "2026-12-02")

    coach[0].now = TUESDAY + timedelta(days=1)
    found = content(client)

    assert (found["today"], found["day"]) == ("2026-12-02", "2026-12-02")
    assert found["note"]["text"] == "Morgen hab ich frei und Lust zu laufen."
    assert found["recommendation"]["session"]["kind"] == "short"


def test_note_is_deleted_after_its_day(coach: tuple[Coach, TestClient], client: TestClient) -> None:
    send(client, "Hab heute schlecht geschlafen.")

    coach[0].now = TUESDAY + timedelta(days=1)
    found = content(client)

    assert found["note"] is None
    assert stored_notes(coach[0].path) == []


def test_outdated_day_and_too_long_text(client: TestClient, ai: FakeAi) -> None:
    assert client.put(URL, json={"day": "2026-11-30", "text": "Hinweis"}).status_code == 409
    assert client.put(URL, json={"day": DAY, "text": "x" * 501}).status_code == 422
    assert ai.messages == []


def test_no_explanation_with_a_note(client: TestClient) -> None:
    send(client, "Hab heute schlecht geschlafen.")

    assert client.get("/api/today/explanation").status_code == 409


# --- Was zur Wahl steht ---

EASY_SESSION = Session("easy", (45, 55))
SHORT_SESSION = Session("short", (30, 35))
LESS_TIME_SESSION = Session("short", (20, 30))
HARD_SESSION = Session("hard", (35, 40), Intervals(3, 300, 120), "threshold", 1)
LONG_SESSION = Session("long", (70, 75))


def recommendation(
    session: Session = EASY_SESSION,
    alternatives: list[Session] | None = None,
    proposal: Proposal | None = None,
    rule: str = "rhythm_easy",
    on_request: tuple[Session, ...] = (),
) -> Recommendation:
    return Recommendation(
        rule=rule,  # type: ignore[arg-type]
        rule_text="",
        session=session,
        alternatives=[SHORT_SESSION, REST] if alternatives is None else alternatives,
        facts=[],
        used_runs=[],
        proposal=proposal,
        on_request=on_request,
    )


def test_options_planned_first_then_harder_then_lighter() -> None:
    offer = Proposal("offer", HARD_SESSION, None)

    assert choices.options(recommendation(proposal=offer), "") == [
        EASY_SESSION,
        HARD_SESSION,
        SHORT_SESSION,
        LESS_TIME_SESSION,
        REST,
    ]
    # Ein abgelehntes Angebot steht weiter zur Wahl, ein angenommenes ist schon die Einheit.
    declined = Proposal("offer", HARD_SESSION, "decline")
    assert HARD_SESSION in choices.options(recommendation(proposal=declined), "")
    accepted = recommendation(HARD_SESSION, [EASY_SESSION, REST], Proposal("offer", HARD_SESSION, "accept"))
    assert choices.options(accepted, "") == [HARD_SESSION, EASY_SESSION, LESS_TIME_SESSION, REST]


def test_options_on_a_rest_day_and_when_unwell() -> None:
    assert choices.options(recommendation(REST, []), "Lust zu laufen") == [REST]
    assert choices.options(recommendation(REST, []), "Knie tut weh") == [REST]
    assert choices.options(recommendation(REST, [], rule="unwell"), "") == []


def test_free_day_allows_a_run_on_request() -> None:
    wishes = (SHORT_SESSION, HARD_SESSION, LONG_SESSION)
    free_day = recommendation(REST, [], rule="rhythm_rest", on_request=wishes)

    assert choices.options(free_day, "Hab heute frei und Lust zu laufen") == [REST, *wishes]
    # Bei Beschwerden bleibt es beim Ruhetag.
    assert choices.options(free_day, "Bin erkältet, will aber laufen") == [REST]
    lines = note_ai.option_lines(free_day, [REST, *wishes])
    assert [line[:12] for line in lines] == [
        "1. geplant: ",
        "2. für „lauf",
        "3. für „hart",
        "4. für „lang",
    ]


def test_complaint_removes_planned_and_harder() -> None:
    offer = Proposal("offer", HARD_SESSION, None)

    assert choices.options(recommendation(proposal=offer), "Wade zieht") == [
        SHORT_SESSION,
        LESS_TIME_SESSION,
        REST,
    ]


def test_less_time_run_is_not_offered_twice() -> None:
    planned = recommendation(SHORT_SESSION, [REST])

    assert choices.options(planned, "") == [SHORT_SESSION, Session("short", (20, 30)), REST]
    shortened = recommendation(Session("short", (20, 30)), [REST], rule="less_time")
    assert choices.options(shortened, "") == [Session("short", (20, 30)), REST]


@pytest.mark.parametrize(
    ("note", "complaint"),
    [
        ("Mein Knie tut weh", True),
        ("Kopfweh seit heute früh", True),
        ("Bin etwas erkältet", True),
        ("Seit drei Tagen Schmerzen in der Achillessehne", True),
        ("Die Wade zieht", True),
        ("Muskelkater vom Krafttraining", True),
        # Lieber zu vorsichtig.
        ("Keine Schmerzen mehr", True),
        ("Hab heute schlecht geschlafen", False),
        ("Nur 25 Minuten Zeit", False),
        ("Ich zieh das heute durch", False),
        ("Weiß nicht, ob ich Lust habe", False),
    ],
)
def test_has_complaint(note: str, complaint: bool) -> None:
    assert choices.has_complaint(note) is complaint


@pytest.mark.parametrize(
    ("number", "text", "expected"),
    [
        (3, "Hätte Lust auf mehr.", 2),
        (1, "Hätte Lust auf mehr.", None),  # die Wahl selbst
        (2, "Hätte Lust auf mehr.", None),  # hart
        (4, "Hätte Lust auf mehr.", None),  # Ruhetag
        (5, "Hätte Lust auf mehr.", None),
        (True, "Hätte Lust auf mehr.", None),
        (None, "Hätte Lust auf mehr.", None),
        (3, "Mein Knie tut weh.", None),
    ],
)
def test_only_an_easy_run_is_an_alternative(number: Any, text: str, expected: int | None) -> None:
    found = [REST, HARD_SESSION, SHORT_SESSION, REST]
    assert choices.alternative({"alternative": number}, found, [], 0, text) == expected
    # Statt eines Laufs gibt es keinen leichteren als Vorschlag.
    planned = [EASY_SESSION, *found[1:]]
    assert choices.alternative({"alternative": number}, planned, [], 0, text) is None


def test_suggestion_follows_from_the_wish_if_the_ai_forgets_it() -> None:
    found = [REST, SHORT_SESSION]
    caution = [Caution(HARD_SESSION, "Grund")]
    for wish in ("hart", "lang", "laufen"):
        assert choices.alternative({"wunsch": wish}, found, [], 0, "") == 1
    assert choices.alternative({"wunsch": "hart", "alternative": None}, found, caution, 0, "") == 2
    assert choices.alternative({"wunsch": "lang"}, [EASY_SESSION, REST], caution, 0, "") is None
    assert choices.alternative({"wunsch": "weniger"}, found, [], 0, "") is None
    assert choices.alternative({"wunsch": "hart"}, found, [], 0, "Knie tut weh") is None


def test_ai_learns_which_day_a_moved_session_is_missing() -> None:
    wednesday = date(2026, 12, 2)
    tuesday = replace(
        recommendation(on_request=(HARD_SESSION,)), moves=(Move("hard", wednesday),)
    )
    line = note_ai.option_lines(tuesday, [EASY_SESSION, HARD_SESSION])[1]
    assert line.endswith(
        "Passt, damit ziehst du die harte Einheit vom Mittwoch vor. Dort fällt sie dann aus."
    )


def test_what_is_not_ideal_can_only_be_suggested() -> None:
    long_day = replace(
        recommendation(LONG_SESSION, [EASY_SESSION, REST], rule="rhythm_long"),
        with_caution=(Caution(HARD_SESSION, "Der lange Lauf fehlt dann."),),
        wish_limits=(Limit("short", "Grund"),),
    )
    found, suggested = choices.options(long_day, ""), choices.suggestions(long_day, "")
    number = len(found) + 1

    assert HARD_SESSION not in found and choices.offered(long_day, "")[-1] == HARD_SESSION
    assert choices.alternative({"alternative": number}, found, suggested, 0, "") == number - 1
    with pytest.raises(note_ai.UnusableAnswer):
        note_ai.parse(answer(number), len(found), [], len(suggested))
    # Zusätzlich als Vorschlag genannt ist klar, was gemeint ist.
    both = json.dumps({"wahl": number, "alternative": number, "begruendung": REASON})
    assert note_ai.parse(both, len(found), [], len(suggested)) == (0, REASON)
    day = TUESDAY.date()
    lines = note_ai.message_lines([], long_day, "Lieber Intervalle", day, day)
    assert lines[-5] == "Das geht, ist aber nicht ideal:"
    assert lines[-4].startswith(f"{number}. für „hart“: ") and lines[-4].endswith(
        "Dagegen spricht: Der lange Lauf fehlt dann."
    )
    assert lines[-3:-1] == ["Das geht nicht:", "für „laufen“: Grund"]
    # Bei Beschwerden fällt beides weg.
    assert choices.suggestions(long_day, "Knie zwickt") == []
    assert "Das geht nicht:" not in note_ai.message_lines([], long_day, "Knie zwickt", day, day)


def test_stale_note_is_ignored() -> None:
    base = recommendation()
    note = Note("Hinweis", EASY_SESSION, tuple(choices.options(base, "Hinweis")), 2, "", "m")

    assert choices.is_still_valid(note, base)
    assert not choices.is_still_valid(note, recommendation(Session("easy", (50, 60))))
    assert not choices.is_still_valid(note, recommendation(alternatives=[REST]))


def test_sessions_survive_the_database() -> None:
    for session in (EASY_SESSION, HARD_SESSION, REST):
        stored = json.loads(json.dumps(choices.session_to_json(session)))
        assert choices.session_from_json(stored) == session


def test_log_names_the_problem_but_not_the_answer(
    client: TestClient, ai: FakeAi, caplog: pytest.LogCaptureFixture
) -> None:
    """Die Antwort kann den Hinweis wiedergeben, also auch Angaben zur Gesundheit."""
    ai.answer = answer(1, "Wegen der Knieschmerzen heute nur 90 Minuten gehen.")

    with caplog.at_level(logging.WARNING):
        assert send(client, "Mein Knie tut weh")["result"] == "invalid"

    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert "Begründung: Text enthält Zahlen, die nicht übergeben wurden" in logged
    assert "Knie" not in logged and "90" not in logged


def test_parse_strips_the_reason() -> None:
    sent = ["Ziel: 10 km", "1. geplant: lockerer Lauf, 45–55 min"]

    assert note_ai.parse(answer(1, "  Heute locker, 45–55 min.  "), 1, sent) == (
        0,
        "Heute locker, 45–55 min.",
    )


DAYS = [date(2026, 12, 1) + timedelta(days=offset) for offset in range(7)]


@pytest.mark.parametrize(
    ("note", "expected"),
    [
        ("Heute nur 30 Minuten und am Freitag bin ich weg", (True, DAYS[3])),
        ("Morgen und am Freitag bin ich weg", (True, None)),
        ("Kann ich den Lauf von morgen heute laufen?", (False, None)),
        ("War heute Morgen schon müde", (False, None)),
        ("Am Sonntag war ich wandern", (False, None)),
    ],
)
def test_other_day_is_found_if_the_ai_forgets_it(
    note: str, expected: tuple[bool, date | None]
) -> None:
    assert choices.other_days({"anderer_tag": None}, note, "", DAYS[0], DAYS) == expected


def test_what_the_coach_decides_himself_does_not_lead_to_the_planning() -> None:
    tomorrow = {"anderer_tag": "morgen"}

    # Die Empfehlung gilt schon für morgen, oder er zieht die Einheit von morgen gerade vor.
    assert choices.other_days(tomorrow, "", "", DAYS[0], DAYS[1:]) == (False, None)
    assert choices.other_days(tomorrow, "", "", DAYS[0], DAYS, [DAYS[1]]) == (False, None)
    # Verweist die Antwort auf die Planung, gibt es immer einen Weg dorthin.
    reason = "Andere Tage kannst du in der Planung ändern."
    assert choices.other_days({}, "", reason, DAYS[0], DAYS) == (True, None)


def test_note_for_tomorrow_names_weekdays() -> None:
    """Die Begründung steht am Tag selbst noch da, "morgen" wäre dann falsch."""
    base = recommendation()
    tuesday, wednesday = TUESDAY.date(), TUESDAY.date() + timedelta(days=1)

    today_lines = note_ai.message_lines([], base, "Hinweis", tuesday, tuesday)
    tomorrow_lines = note_ai.message_lines([], base, "Hinweis", tuesday, wednesday)

    assert today_lines[-1] == "Hinweis: „Hinweis“"
    assert tomorrow_lines[-1] == (
        "Wichtig: Was oben „heute“ heißt, ist der Dienstag. Die Begründung wird auch am "
        "Mittwoch selbst noch gezeigt. Nenn Tage deshalb nur beim Wochentag und schreib nie "
        "„heute“, „morgen“ oder „gestern“."
    )
