"""Anbindung an die Personal API von Garmin Connect (US-20, T-20).

Der persönliche Schlüssel wird gegen einen Zugangs-Token getauscht, der 24 h gilt. Mit dem Token
werden Aktivitäten aufgelistet und als Datei geladen. Siehe
https://developer.garmin.com/gc-developer-program/personal/personal-api/
"""

import json
import logging
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any, Protocol
from urllib.parse import urlencode

BASE_URL = "https://personal.connectapi.garmin.com"
TOKEN_URL = BASE_URL + "/personalapitoken-service/personal-api/personal-api-key/token"
SEARCH_URL = BASE_URL + "/activitylist-service/activities/search/activities"
DOWNLOAD_URL = BASE_URL + "/download-service/files/activity/{activity_id}"
TIMEOUT_S = 30
# Pause vor dem zweiten Versuch bei einer Störung.
RETRY_AFTER_S = 2
PAGE_SIZE = 100
# Mehr als das wird nie geladen, auch wenn Garmin weiter blättern ließe.
MAX_PAGES = 20
# Antworten sind nie größer, sonst stimmt etwas nicht.
MAX_DOWNLOAD_BYTES = 50 * 1024 * 1024

logger = logging.getLogger(__name__)


class GarminError(Exception):
    """Basis der Fehler. Die Meldung enthält nie den Schlüssel oder den Token."""


class KeyRejected(GarminError):
    """Garmin kennt den Schlüssel nicht, oder er ist abgelaufen oder gelöscht."""


class GarminUnavailable(GarminError):
    """Garmin ist nicht erreichbar oder antwortet nicht wie erwartet."""

    def __init__(self, message: str, retry: bool = False) -> None:
        super().__init__(message)
        # True bei einer Störung, die gleich wieder vorbei sein kann.
        self.retry = retry


@dataclass(frozen=True)
class GarminActivity:
    activity_id: int
    start_time: datetime
    # Garmins Bezeichnung der Sportart, z. B. "running" oder "trail_running".
    type_key: str

    @property
    def is_run(self) -> bool:
        return "running" in self.type_key


class GarminClient(Protocol):
    def get_token(self, api_key: str) -> str:
        """Zugangs-Token. Wirft KeyRejected oder GarminUnavailable."""
        ...

    def list_activities(self, token: str, first_day: date, last_day: date) -> list[GarminActivity]:
        """Aktivitäten dieser Tage, beide eingeschlossen. Wirft GarminError."""
        ...

    def download(self, token: str, activity_id: int) -> bytes:
        """Datei der Aktivität, als ZIP oder FIT. Wirft GarminError."""
        ...


class PersonalApiClient:
    def get_token(self, api_key: str) -> str:
        # Wie Garmins eigener Client: POST ohne Inhalt, Accept */*.
        headers = {"Authorization": f"ApiKey {api_key}", "Accept": "*/*", "Content-Length": "0"}
        with self._open(TOKEN_URL, method="POST", headers=headers) as response:
            text = response.read(64_000).decode("utf-8", errors="replace").strip()
        return _token_from(text)

    def list_activities(self, token: str, first_day: date, last_day: date) -> list[GarminActivity]:
        found: list[GarminActivity] = []
        for page in range(MAX_PAGES):
            query = urlencode(
                {
                    "startDate": first_day.isoformat(),
                    "endDate": last_day.isoformat(),
                    "start": page * PAGE_SIZE,
                    "limit": PAGE_SIZE,
                }
            )
            body = self._json(f"{SEARCH_URL}?{query}", headers=_bearer(token))
            items = _activity_items(body)
            found += [activity for item in items if (activity := _to_activity(item))]
            if len(items) < PAGE_SIZE:
                break
        return found

    def download(self, token: str, activity_id: int) -> bytes:
        url = DOWNLOAD_URL.format(activity_id=activity_id)
        accept = "application/zip, application/x-zip-compressed, application/octet-stream"
        with self._open(url, headers={**_bearer(token), "Accept": accept}) as response:
            content = response.read(MAX_DOWNLOAD_BYTES + 1)
        if len(content) > MAX_DOWNLOAD_BYTES:
            raise GarminUnavailable("Datei zu groß")
        return content

    def _json(self, url: str, method: str = "GET", headers: dict[str, str] | None = None) -> Any:
        with self._open(url, method, headers) as response:
            try:
                return json.load(response)
            except ValueError:
                raise GarminUnavailable("Antwort ist kein JSON") from None

    def _open(self, url: str, method: str = "GET", headers: dict[str, str] | None = None) -> Any:
        """Bei einer kurzen Störung bei Garmin (502, 503, 504, Zeitüberschreitung) ein zweiter
        Versuch, danach GarminUnavailable."""
        try:
            return self._open_once(url, method, headers)
        except GarminUnavailable as error:
            if not error.retry:
                raise
            logger.info("Garmin gestört, zweiter Versuch: %s", error)
            time.sleep(RETRY_AFTER_S)
            return self._open_once(url, method, headers)

    def _open_once(self, url: str, method: str, headers: dict[str, str] | None) -> Any:
        request = urllib.request.Request(
            url,
            method=method,
            headers={"User-Agent": "ai-running-coach", **(headers or {})},
        )
        # Nur der Pfad, ohne Abfrage: Für die Fehlersuche genügt, welcher Schritt scheiterte.
        step = f"{method} {urllib.parse.urlsplit(url).path}"
        try:
            return urllib.request.urlopen(request, timeout=TIMEOUT_S)
        except urllib.error.HTTPError as error:
            text = _error_text(error)
            # Falls Garmin den Schlüssel oder Token zurückschickt: nie ins Log.
            secret = (headers or {}).get("Authorization", "").split(" ")[-1]
            if secret:
                text = text.replace(secret, "…")
            reason = f"{step}: HTTP {error.code}{text}"
            if error.code in (400, 401, 403):
                raise KeyRejected(reason) from None
            raise GarminUnavailable(reason, retry=error.code in (502, 503, 504)) from None
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            detail = getattr(error, "reason", None) or type(error).__name__
            raise GarminUnavailable(f"{step}: {detail}", retry=True) from None


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Accept": "application/json"}


def _error_text(error: urllib.error.HTTPError) -> str:
    """Anfang der Fehlermeldung von Garmin, einzeilig. Garmin schickt dort keine Laufdaten."""
    try:
        text = error.read(4000).decode("utf-8", errors="replace")
    except OSError:
        return ""
    # Bei Störungen schickt Garmin eine HTML-Seite. Deren Titel sagt genug.
    title = re.search(r"<title>(.*?)</title>", text, re.IGNORECASE | re.DOTALL)
    if title:
        text = title.group(1)
    elif text.lstrip().startswith("<"):
        text = "HTML-Seite"
    text = " ".join(text.split())[:200]
    return f" ({text})" if text else ""


def _token_from(text: str) -> str:
    """Garmins eigener Client liest den Token als reinen Text. Zur Sicherheit auch JSON."""
    if text.startswith("{"):
        try:
            body = json.loads(text)
        except ValueError:
            body = None
        token = _first_text(body, ("access_token", "accessToken", "token"))
        if token is None:
            names = sorted(body) if isinstance(body, dict) else "kein JSON"
            raise GarminUnavailable(f"Kein Token in der Antwort, Felder: {names}")
        return token
    if not text or any(char.isspace() for char in text):
        raise GarminUnavailable("Kein Token in der Antwort")
    return text.strip('"')


def _first_text(body: Any, names: tuple[str, ...]) -> str | None:
    if not isinstance(body, dict):
        return None
    for name in names:
        if isinstance(body.get(name), str) and body[name]:
            return body[name]
    return None


def _activity_items(body: Any) -> list[dict[str, Any]]:
    """Die Liste steht direkt in der Antwort oder in einem Feld des Objekts."""
    if isinstance(body, list):
        return [item for item in body if isinstance(item, dict)]
    if isinstance(body, dict):
        for value in body.values():
            if isinstance(value, list) and all(isinstance(item, dict) for item in value):
                return value
    raise GarminUnavailable("Unerwartete Liste der Aktivitäten")


def _to_activity(item: dict[str, Any]) -> GarminActivity | None:
    """None, wenn Angaben fehlen. Die Feldnamen sind die von Garmin Connect."""
    activity_id = item.get("activityId")
    start = _start_time(item)
    activity_type = item.get("activityType")
    type_key = activity_type.get("typeKey") if isinstance(activity_type, dict) else None
    if not isinstance(activity_id, int) or start is None or not isinstance(type_key, str):
        logger.warning("Aktivität ohne erwartete Felder übersprungen: %s", sorted(item))
        return None
    return GarminActivity(activity_id, start, type_key)


def _start_time(item: dict[str, Any]) -> datetime | None:
    stamp = item.get("beginTimestamp")
    if isinstance(stamp, int):
        return datetime.fromtimestamp(stamp / 1000, tz=timezone.utc)
    text = item.get("startTimeGMT")
    if isinstance(text, str):
        try:
            return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None
