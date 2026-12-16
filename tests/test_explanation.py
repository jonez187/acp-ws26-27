"""Erklärung der Empfehlung durch die KI, mit Fallback (US-10). Ohne echten KI-Dienst."""

import io
import json
import time
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from email.message import Message
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from activity_files import make_fit, make_gpx
from app import ai_client
from app.ai_client import OpenAiCompatibleClient, client_from_env, describe_error
from app.coach.explanation import INSTRUCTIONS, is_usable, numbers, session_text
from app.coach.rules import Session
from app.coach.training import Intervals
from app.main import create_app
from app.clock import get_now

# Mittwoch.
NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
URL = "/api/today/explanation"
TEXT = "Mittwochs läufst du meist hart. Deshalb heute 3 × 5 min an der Schwelle."
SENT = [
    "Tag der Empfehlung: heute, Mittwoch, 02.12.",
    "Ziel: allgemein fitter werden",
    "Empfehlung: Schwellenintervalle 3 × 5 min, dazwischen 2 min Traben, "
    "mit Ein- und Auslaufen insgesamt 35–40 min",
    "Angewandte Regel: in deinem Rhythmus ein harter Tag",
    "Begründung: Mittwochs meist hart: 11.11., 18.11., 25.11.",
    "Begründung: Diesmal Schwelle",
    "Begründung: Noch keine Intervalle erkannt, daher der Einstieg",
    "Diese Woche bisher: ein Lauf, 55 min",
]


class FakeAi:
    model = "test-modell"
    host = "ki.example"

    def __init__(self, answer: str = TEXT, error: Exception | None = None):
        self.answer, self.error = answer, error
        self.messages: list[str] = []

    def complete(self, instructions: str, message: str, as_json: bool = False) -> str:
        assert instructions == INSTRUCTIONS and not as_json
        self.messages.append(message)
        if self.error:
            raise self.error
        return self.answer


def fit(days_ago: int, minutes: float, hr: int = 130, name: str | None = None) -> bytes:
    start = NOW - timedelta(days=days_ago, hours=4)
    return make_fit(
        start=start,
        timer_s=minutes * 60,
        elapsed_s=minutes * 60,
        record_hrs=(hr,) * 60,
        with_position=True,
        workout_name=name,
    )


def upload(client: TestClient, content: bytes, filename: str = "lauf.fit") -> None:
    client.post(
        f"/api/activities/import?filename={filename}",
        content=content,
        headers={"Content-Type": "application/octet-stream"},
    )


def make_client(path: Path, ai: FakeAi | None) -> TestClient:
    app = create_app(path / "test.db", ai)
    app.dependency_overrides[get_now] = lambda: NOW
    return TestClient(app)


def fill(client: TestClient) -> None:
    """Mittwochs hart, heute ist Mittwoch. Die Läufe haben Namen und GPS."""
    client.put("/api/profile", json={"goal": "fitness", "max_hr": 200})
    for week in range(3):
        upload(client, fit(7 * week + 1, 55, name="Seerunde Konstanz"))
        upload(client, fit(7 * week + 4, 75))
        upload(client, fit(7 * week + 7, 40, hr=195))


@pytest.fixture
def ai() -> FakeAi:
    return FakeAi()


@pytest.fixture
def client(tmp_path: Path, ai: FakeAi) -> Iterator[TestClient]:
    with make_client(tmp_path, ai) as test_client:
        fill(test_client)
        yield test_client


def explain(client: TestClient) -> dict[str, Any]:
    response = client.get(URL)
    assert response.status_code == 200
    return response.json()


# --- Endpunkt ---


def test_ai_explains_the_recommendation(client: TestClient, ai: FakeAi) -> None:
    assert explain(client) == {
        "source": "ai",
        "text": TEXT,
        "reason": None,
        "model": "test-modell",
    }
    assert ai.messages == ["\n".join(SENT)]


def test_only_summaries_are_sent(client: TestClient, ai: FakeAi) -> None:
    upload(client, make_gpx(start=NOW - timedelta(hours=30), name="Insellauf"), "lauf.gpx")

    explain(client)

    [message] = ai.messages
    for private in ("Seerunde", "Konstanz", "Insellauf", "47.", "lauf.fit", "gpx"):
        assert private not in message
    # Nur ausgeschriebene Angaben, keine Messpunkte.
    assert len(message.splitlines()) <= 12
    assert "{" not in message


def test_one_request_per_recommendation(client: TestClient, ai: FakeAi, tmp_path: Path) -> None:
    first = explain(client)

    assert explain(client) == first
    with make_client(tmp_path, ai) as restarted:
        assert explain(restarted) == first
    assert len(ai.messages) == 1


def test_simultaneous_requests_ask_only_once(tmp_path: Path) -> None:
    """Im Entwicklungsmodus lädt React die Erklärung zweimal gleichzeitig."""

    class SlowAi(FakeAi):
        def complete(self, instructions: str, message: str) -> str:
            time.sleep(0.3)
            return super().complete(instructions, message)

    ai = SlowAi()
    with make_client(tmp_path, ai) as client:
        fill(client)
        with ThreadPoolExecutor(2) as pool:
            answers = list(pool.map(lambda _: client.get(URL), range(2)))

    assert [answer.status_code for answer in answers] == [200, 200]
    assert [answer.json()["text"] for answer in answers] == [TEXT, TEXT]
    assert len(ai.messages) == 1


def test_new_request_when_the_recommendation_changes(client: TestClient, ai: FakeAi) -> None:
    explain(client)
    client.put("/api/today/reaction", json={"day": "2026-12-02", "reaction": "less_time"})

    explain(client)

    assert len(ai.messages) == 2
    assert "Empfehlung: kurzer lockerer Lauf, 20–30 min" in ai.messages[1]


def test_nothing_is_sent_when_feeling_unwell(client: TestClient, ai: FakeAi) -> None:
    client.put("/api/today/reaction", json={"day": "2026-12-02", "reaction": "unwell"})

    assert explain(client) == {
        "source": "fallback",
        "text": None,
        "reason": "unwell",
        "model": None,
    }
    assert ai.messages == []


@pytest.mark.parametrize(
    "answer",
    [
        # 4 × 5 wurde nicht übergeben.
        "Heute 4 × 5 min an der Schwelle.",
        "   ",
        "Lang. " * 200,
    ],
)
def test_unusable_answer_shows_the_rules(tmp_path: Path, answer: str) -> None:
    ai = FakeAi(answer)
    with make_client(tmp_path, ai) as client:
        fill(client)

        found = explain(client)
        explain(client)

    assert (found["source"], found["reason"], found["text"]) == ("fallback", "invalid", None)
    # Auch eine unbrauchbare Antwort zählt als Anfrage.
    assert ai.messages == ["\n".join(SENT)]


def test_error_shows_the_rules_and_is_tried_again(tmp_path: Path) -> None:
    ai = FakeAi(error=TimeoutError())
    with make_client(tmp_path, ai) as client:
        fill(client)

        found = explain(client)
        ai.error = None
        again = explain(client)

    assert (found["source"], found["reason"]) == ("fallback", "error")
    assert (again["source"], again["text"]) == ("ai", TEXT)
    assert len(ai.messages) == 2


def test_without_key_nothing_is_sent(tmp_path: Path) -> None:
    with make_client(tmp_path, None) as client:
        fill(client)

        assert explain(client) == {
            "source": "fallback",
            "text": None,
            "reason": "no_key",
            "model": None,
        }
        assert client.get("/api/ai").json() == {
            "enabled": True,
            "available": False,
            "model": None,
            "host": None,
            "note_consent": False,
        }


def test_without_recommendation(tmp_path: Path, ai: FakeAi) -> None:
    with make_client(tmp_path, ai) as client:
        assert client.get(URL).status_code == 409
        client.put("/api/profile", json={"goal": "fitness"})
        assert client.get(URL).status_code == 409
    assert ai.messages == []


def test_explanation_does_not_change_the_recommendation(client: TestClient) -> None:
    before = client.get("/api/today").json()

    explain(client)

    assert client.get("/api/today").json() == before


# --- Einstellung im Profil ---


def test_settings_name_model_and_destination(client: TestClient) -> None:
    assert client.get("/api/ai").json() == {
        "enabled": True,
        "available": True,
        "model": "test-modell",
        "host": "ki.example",
        "note_consent": False,
    }


def test_switched_off_nothing_is_sent(client: TestClient, ai: FakeAi, tmp_path: Path) -> None:
    assert client.put("/api/ai", json={"enabled": False}).json()["enabled"] is False

    assert explain(client)["reason"] == "off"
    with make_client(tmp_path, ai) as restarted:
        assert explain(restarted)["reason"] == "off"
    assert ai.messages == []

    client.put("/api/ai", json={"enabled": True})
    assert explain(client)["source"] == "ai"


@pytest.mark.parametrize("body", [{}, {"enabled": "ja"}])
def test_invalid_setting_is_rejected(client: TestClient, body: dict) -> None:
    assert client.put("/api/ai", json=body).status_code == 422
    assert client.get("/api/ai").json()["enabled"] is True


# --- Was gesendet und was gezeigt wird ---


@pytest.mark.parametrize(
    ("session", "text"),
    [
        (Session("rest"), "Ruhetag"),
        (Session("short", (20, 30)), "kurzer lockerer Lauf, 20–30 min"),
        (Session("long", (90, 100)), "langer lockerer Lauf, 90–100 min"),
        (
            Session("hard", (45, 45), Intervals(4, 240, 180), "vo2max"),
            "VO2max-Intervalle 4 × 4 min, dazwischen 3 min Traben, "
            "mit Ein- und Auslaufen insgesamt 45 min",
        ),
        (
            Session("hard", (35, 35), Intervals(10, 60, 90), None),
            "Intervalle 10 × 60 s, dazwischen 90 s Traben, mit Ein- und Auslaufen insgesamt 35 min",
        ),
    ],
)
def test_session_text(session: Session, text: str) -> None:
    assert session_text(session) == text


def test_numbers() -> None:
    assert numbers("3 × 8 min, 02.12., 1:45 h, VO2max, 2,5 min") == {3, 8, 2, 12, 1, 45, 5}
    # Aus einem Hinweis wie "8x600m" zählen beide.
    assert numbers("8x600m") == {8, 600}


@pytest.mark.parametrize(
    ("text", "usable"),
    [
        ("Heute 3 × 5 min, wie am 25.11.", True),
        ("Am 2.12. läufst du VO2max-Intervalle.", True),
        ("Drei Abschnitte an der Schwelle.", True),
        ("Heute 3 × 6 min.", False),
        ("Wie vor 14 Tagen.", False),
        ("", False),
    ],
)
def test_only_numbers_that_were_sent(text: str, usable: bool) -> None:
    assert is_usable(text, SENT) is usable


# --- Anbindung ---


def test_client_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    assert client_from_env() is None
    monkeypatch.setenv("AI_API_KEY", "  ")
    assert client_from_env() is None

    monkeypatch.setenv("AI_API_KEY", "geheim")
    assert client_from_env().model == "openai/gpt-oss-120b"
    monkeypatch.setenv("AI_MODEL", "anderes-modell")
    assert client_from_env().model == "anderes-modell"


def test_request_to_the_service(monkeypatch: pytest.MonkeyPatch) -> None:
    requests = []

    class Response:
        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *args: object) -> None:
            pass

        def read(self) -> bytes:
            return json.dumps({"choices": [{"message": {"content": "Antwort"}}]}).encode()

    def urlopen(request: Any, timeout: float) -> Response:
        requests.append((request, timeout))
        return Response()

    monkeypatch.setattr(ai_client.urllib.request, "urlopen", urlopen)

    answer = OpenAiCompatibleClient("geheim", "http://localhost:11434/v1/", "modell").complete(
        "Anweisung", "Angaben"
    )

    [(request, timeout)] = requests
    body = json.loads(request.data)
    assert answer == "Antwort"
    assert request.full_url == "http://localhost:11434/v1/chat/completions"
    assert OpenAiCompatibleClient("geheim").host == "api.groq.com"
    assert request.get_header("Authorization") == "Bearer geheim"
    assert (body["model"], timeout) == ("modell", 10)
    assert body["messages"] == [
        {"role": "system", "content": "Anweisung"},
        {"role": "user", "content": "Angaben"},
    ]
    assert "response_format" not in body

    # US-15: Die Wahl kommt als JSON.
    OpenAiCompatibleClient("geheim").complete("Anweisung", "Angaben", as_json=True)
    assert json.loads(requests[-1][0].data)["response_format"] == {"type": "json_object"}


def test_rejected_json_is_tried_once_more(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []

    def send(request: Any) -> str:
        calls.append(1)
        if len(calls) == 1:
            body = io.BytesIO(b'{"error": {"code": "json_validate_failed"}}')
            headers = Message()
            raise urllib.error.HTTPError("url", 400, "Bad Request", headers, body)
        return '{"wahl": 1}'

    monkeypatch.setattr(OpenAiCompatibleClient, "_send", staticmethod(send))

    assert OpenAiCompatibleClient("geheim").complete("A", "B", as_json=True) == '{"wahl": 1}'
    # Andere Fehler und Antworten ohne JSON werden nicht wiederholt.
    calls.clear()
    with pytest.raises(urllib.error.HTTPError):
        OpenAiCompatibleClient("geheim").complete("A", "B")
    assert len(calls) == 1


def test_slow_service_is_given_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ai_client, "TIMEOUT_S", 0.2)
    monkeypatch.setattr(OpenAiCompatibleClient, "_post", lambda *args: time.sleep(2) or "")

    start = time.perf_counter()
    with pytest.raises(TimeoutError):
        OpenAiCompatibleClient("geheim").complete("Anweisung", "Angaben")
    assert time.perf_counter() - start < 1


def test_error_is_described_without_the_key() -> None:
    body = io.BytesIO(b'{"error": {"message": "Invalid API Key"}}')
    error = urllib.error.HTTPError("https://example.org", 401, "Unauthorized", Message(), body)

    assert describe_error(error) == "HTTP 401: Invalid API Key"
    assert describe_error(TimeoutError("Keine Antwort nach 10 s")) == (
        "TimeoutError: Keine Antwort nach 10 s"
    )
