"""Anbindung an einen KI-Dienst mit OpenAI-kompatibler Schnittstelle (T-14: Groq).

Schlüssel, Adresse und Modell kommen aus Umgebungsvariablen, siehe backend/.env.example.
Ohne Schlüssel gibt es keine KI, die App nutzt dann die Begründung der Regeln.
"""

import io
import json
import os
import urllib.error
import urllib.request
from urllib.parse import urlparse
from concurrent import futures
from concurrent.futures import ThreadPoolExecutor
from typing import Protocol

DEFAULT_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_MODEL = "openai/gpt-oss-120b"
# Danach gilt die Begründung der Regeln.
TIMEOUT_S = 10
# Die Modelle denken vor der Antwort nach, auch das zählt mit. Bei 1000 blieb für die Antwort
# gelegentlich nichts übrig.
MAX_TOKENS = 2000

# Damit eine Anfrage nach TIMEOUT_S abgebrochen werden kann, egal wo sie hängt.
_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="ai")


class ChatClient(Protocol):
    model: str
    # Wohin die Anfragen gehen, z. B. "api.groq.com".
    host: str

    def complete(self, instructions: str, message: str, as_json: bool = False) -> str:
        """Antwort der KI. Wirft bei Fehlern und nach TIMEOUT_S.

        as_json: Die Antwort ist ein JSON-Objekt, wie es die Anweisung beschreibt.
        """
        ...


class OpenAiCompatibleClient:
    def __init__(self, api_key: str, base_url: str = DEFAULT_BASE_URL, model: str = DEFAULT_MODEL):
        self._api_key = api_key
        self._url = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self.host = urlparse(base_url).netloc

    def complete(self, instructions: str, message: str, as_json: bool = False) -> str:
        future = _POOL.submit(self._post, instructions, message, as_json)
        try:
            return future.result(timeout=TIMEOUT_S)
        except futures.TimeoutError as error:
            # Bis Python 3.10 ist das ein anderer Fehler als TimeoutError.
            raise TimeoutError(f"Keine Antwort nach {TIMEOUT_S} s") from error

    def _post(self, instructions: str, message: str, as_json: bool) -> str:
        body: dict[str, object] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": message},
            ],
            "temperature": 0.3,
            "max_completion_tokens": MAX_TOKENS,
        }
        if as_json:
            body["response_format"] = {"type": "json_object"}
        request = urllib.request.Request(
            self._url,
            data=json.dumps(body).encode(),
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
                "User-Agent": "ai-running-coach",
            },
        )
        try:
            return self._send(request)
        except urllib.error.HTTPError as error:
            # Groq prüft JSON-Antworten selbst und lehnt sie gelegentlich ab, obwohl ein zweiter
            # Versuch klappt. Dann einmal wiederholen.
            details = error.read()
            if not (as_json and error.code == 400 and b"json_validate_failed" in details):
                raise urllib.error.HTTPError(
                    error.url, error.code, error.reason, error.headers, io.BytesIO(details)
                ) from None
            return self._send(request)

    @staticmethod
    def _send(request: urllib.request.Request) -> str:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
            answer = json.load(response)
        return answer["choices"][0]["message"]["content"] or ""


def describe_error(error: Exception) -> str:
    """Fürs Log: Art des Fehlers und Meldung des Dienstes, ohne Schlüssel und Inhalt."""
    if isinstance(error, urllib.error.HTTPError):
        try:
            message = json.loads(error.read())["error"]["message"]
        except Exception:
            message = error.reason
        return f"HTTP {error.code}: {message}"
    return f"{type(error).__name__}: {error}"


def client_from_env() -> ChatClient | None:
    """None ohne Schlüssel."""
    api_key = os.environ.get("AI_API_KEY", "").strip()
    if not api_key:
        return None
    return OpenAiCompatibleClient(
        api_key,
        os.environ.get("AI_BASE_URL", "").strip() or DEFAULT_BASE_URL,
        os.environ.get("AI_MODEL", "").strip() or DEFAULT_MODEL,
    )
