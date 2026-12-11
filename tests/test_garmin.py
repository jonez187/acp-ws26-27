"""Verbindung zu Garmin Connect und Abruf der Läufe (US-20)."""

import io
import sqlite3
import zipfile
from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from activity_files import make_fit
from app.clock import get_now
from app.garmin_client import GarminActivity, GarminUnavailable, KeyRejected, _token_from
from app.main import create_app
from app.secret_box import load_secret_box
from test_reaction import NOW

KEY = "gk-test-4f9a1c7e2b"
TOKEN = "token-1"


def zipped(content: bytes, name: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, content)
    return buffer.getvalue()


class FakeGarmin:
    """Nachbau: kennt genau einen gültigen Schlüssel und eine Liste von Aktivitäten."""

    def __init__(self) -> None:
        self.reachable = True
        self.activities: dict[int, tuple[GarminActivity, bytes]] = {}
        self.listed: list[tuple[date, date]] = []
        self.failing_download: int | None = None
        self.downloaded: list[int] = []

    def add(self, activity_id: int, days_ago: int, type_key: str = "running") -> None:
        start = NOW - timedelta(days=days_ago)
        sport = "running" if "running" in type_key else "cycling"
        content = make_fit(sport=sport, start=start)
        # Garmin liefert meist ein ZIP, manchmal die FIT-Datei selbst.
        file = zipped(content, f"{activity_id}_ACTIVITY.fit") if activity_id % 2 else content
        self.activities[activity_id] = (GarminActivity(activity_id, start, type_key), file)

    def get_token(self, api_key: str) -> str:
        if not self.reachable:
            raise GarminUnavailable("Timeout")
        if api_key != KEY:
            raise KeyRejected("HTTP 401")
        return TOKEN

    def list_activities(self, token: str, first_day: date, last_day: date) -> list[GarminActivity]:
        assert token == TOKEN
        self.listed.append((first_day, last_day))
        return [
            activity
            for activity, _ in self.activities.values()
            if first_day <= activity.start_time.date() <= last_day
        ]

    def download(self, token: str, activity_id: int) -> bytes:
        assert token == TOKEN
        if activity_id == self.failing_download:
            raise GarminUnavailable("HTTP 503")
        self.downloaded.append(activity_id)
        return self.activities[activity_id][1]


@pytest.fixture
def garmin() -> FakeGarmin:
    return FakeGarmin()


@pytest.fixture
def client(tmp_path: Path, garmin: FakeGarmin) -> Iterator[TestClient]:
    app = create_app(tmp_path / "test.db", garmin_client=garmin)
    app.dependency_overrides[get_now] = lambda: NOW
    with TestClient(app) as test_client:
        yield test_client


def fetch(client: TestClient) -> dict:
    """Wie die Seite: suchen, jeden Lauf einzeln holen, bei Erfolg abschließen."""
    response = client.post("/api/garmin/fetch", json={})
    assert response.status_code == 200, response.text
    results: list[dict] = []
    for run in response.json()["runs"]:
        response = client.post(f"/api/garmin/fetch/{run['activity_id']}", json={})
        if response.status_code != 200:
            return {"results": results, "complete": False, "status": response.status_code}
        results += response.json()["results"]
    garmin = client.post("/api/garmin/fetch/done", json={}).json()
    return {"results": results, "complete": True, "garmin": garmin}


def run_ids(client: TestClient) -> list[int]:
    return [run["id"] for run in client.get("/api/activities").json()]


# --- Verbinden ---


def test_key_is_checked_and_stored_only_encrypted(client: TestClient, tmp_path: Path) -> None:
    assert client.get("/api/garmin").json()["connected"] is False

    response = client.put("/api/garmin", json={"api_key": f"  {KEY}\n", "valid_days": 30})

    assert response.status_code == 200
    data = response.json()
    assert data["connected"] is True
    assert data["key_expires_at"] == "2027-01-01T12:00:00Z"  # NOW + 30 Tage
    assert KEY not in client.get("/api/garmin").text
    # Nicht im Klartext in der Datei, aber mit secret.key wieder lesbar.
    assert KEY.encode() not in (tmp_path / "test.db").read_bytes()
    with sqlite3.connect(tmp_path / "test.db") as connection:
        [(sealed,)] = connection.execute("SELECT sealed_key FROM garmin_connection").fetchall()
    assert load_secret_box(tmp_path / "test.db").open(sealed) == KEY


@pytest.mark.parametrize(
    ("api_key", "detail"),
    [("gk-wrong-key", "rejected"), ("gk mit leerzeichen", "invalid"), ("", "invalid")],
)
def test_unusable_key_is_not_stored_or_echoed(
    client: TestClient, api_key: str, detail: str
) -> None:
    response = client.put("/api/garmin", json={"api_key": api_key})

    assert (response.status_code, response.json()["detail"]) == (400, detail)
    if api_key:
        assert api_key not in response.text
    assert client.get("/api/garmin").json()["connected"] is False


def test_garmin_unreachable(client: TestClient, garmin: FakeGarmin) -> None:
    garmin.reachable = False

    response = client.put("/api/garmin", json={"api_key": KEY})

    assert (response.status_code, response.json()["detail"]) == (502, "unavailable")
    assert client.get("/api/garmin").json()["connected"] is False


def test_disconnect_and_delete_everything_remove_the_key(client: TestClient) -> None:
    client.put("/api/garmin", json={"api_key": KEY})
    assert client.delete("/api/garmin").status_code == 204
    assert client.get("/api/garmin").json()["connected"] is False

    client.put("/api/garmin", json={"api_key": KEY})
    assert client.delete("/api/data").status_code == 204
    assert client.get("/api/garmin").json()["connected"] is False


# --- Abrufen ---


def test_first_fetch_imports_runs_of_90_days_only(client: TestClient, garmin: FakeGarmin) -> None:
    client.put("/api/garmin", json={"api_key": KEY})
    garmin.add(11, days_ago=3)
    garmin.add(12, days_ago=10)
    garmin.add(13, days_ago=5, type_key="cycling")
    garmin.add(15, days_ago=120)

    data = fetch(client)

    assert garmin.listed == [((NOW - timedelta(days=90)).date(), NOW.date() + timedelta(days=1))]
    shown = [(result["status"], result["filename"]) for result in data["results"]]
    assert shown == [("imported", "Garmin Connect")] * 2
    assert data["complete"] is True
    assert data["garmin"]["last_fetch_at"] is not None
    assert len(run_ids(client)) == 2


def test_deleted_run_comes_back_and_known_runs_are_not_loaded_again(
    client: TestClient, garmin: FakeGarmin
) -> None:
    client.put("/api/garmin", json={"api_key": KEY})
    garmin.add(11, days_ago=2)
    garmin.add(12, days_ago=4)
    garmin.add(13, days_ago=3, type_key="running")
    garmin.activities[13] = (garmin.activities[13][0], b"keine FIT-Datei")
    fetch(client)
    client.delete(f"/api/activities/{run_ids(client)[0]}")
    garmin.downloaded.clear()

    data = fetch(client)

    assert garmin.listed[-1][0] == (NOW - timedelta(days=90)).date()
    # Nur der gelöschte Lauf, nicht der vorhandene und nicht die kaputte Datei.
    assert len(garmin.downloaded) == 1
    assert [result["status"] for result in data["results"]] == ["imported"]
    assert len(run_ids(client)) == 2


def test_interrupted_fetch_keeps_what_it_got(client: TestClient, garmin: FakeGarmin) -> None:
    client.put("/api/garmin", json={"api_key": KEY})
    garmin.add(11, days_ago=3)
    garmin.add(12, days_ago=2)
    garmin.failing_download = 12

    data = fetch(client)

    assert (len(data["results"]), data["complete"], data["status"]) == (1, False, 502)
    assert client.get("/api/garmin").json()["last_fetch_at"] is None
    garmin.failing_download = None
    assert len(fetch(client)["results"]) == 1
    assert len(run_ids(client)) == 2


@pytest.mark.parametrize(
    ("connect", "status", "detail"), [(False, 409, "not_connected"), (True, 400, "rejected")]
)
def test_fetch_problems(
    client: TestClient, garmin: FakeGarmin, connect: bool, status: int, detail: str
) -> None:
    if connect:
        client.put("/api/garmin", json={"api_key": KEY})
        # Inzwischen abgelaufen
        garmin.get_token = lambda api_key: (_ for _ in ()).throw(KeyRejected("HTTP 401"))

    response = client.post("/api/garmin/fetch", json={})

    assert (response.status_code, response.json()["detail"]) == (status, detail)


def test_fetch_needs_json(client: TestClient) -> None:
    for path in ("/api/garmin/fetch", "/api/garmin/fetch/11", "/api/garmin/fetch/done"):
        assert client.post(path).status_code == 415


JWT = "eyJhbGciOi.eyJleHAiOjE.sig"


@pytest.mark.parametrize("body", [f"{JWT}\n", f'"{JWT}"', f'{{"access_token": "{JWT}"}}'])
def test_token_is_read_as_text_or_json(body: str) -> None:
    # Garmins eigener Client liest den Token als reinen Text.
    assert _token_from(body.strip()) == JWT
