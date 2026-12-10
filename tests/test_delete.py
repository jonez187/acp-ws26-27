"""Läufe und alle Daten löschen (US-12)."""

import sqlite3
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from activity_files import make_fit
from test_reaction import NOW, fit, make_client, upload

# Kommt nur in Namen und Text vor, die gelöscht werden.
SECRET = "Geheimrunde am Seerhein"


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


def database(tmp_path: Path) -> Path:
    return tmp_path / "test.db"


def rows(tmp_path: Path, sql: str) -> list[Any]:
    with sqlite3.connect(database(tmp_path)) as connection:
        return connection.execute(sql).fetchall()


def details_blob(tmp_path: Path, activity_id: int) -> bytes:
    [(blob,)] = rows(tmp_path, f"SELECT data FROM activity_details WHERE activity_id = {activity_id}")
    return bytes(blob)


def runs(client: TestClient) -> list[dict[str, Any]]:
    return client.get("/api/activities").json()


def latest(client: TestClient) -> int:
    return runs(client)[0]["id"]


# --- Einen Lauf löschen ---


def test_run_is_deleted_with_its_samples(client: TestClient, tmp_path: Path) -> None:
    run_id = latest(client)
    before = len(runs(client))

    assert client.delete(f"/api/activities/{run_id}").status_code == 204

    assert len(runs(client)) == before - 1
    assert run_id not in [run["id"] for run in runs(client)]
    assert client.get(f"/api/activities/{run_id}").status_code == 404
    assert rows(tmp_path, f"SELECT * FROM activity_details WHERE activity_id = {run_id}") == []


def test_recommendation_follows_the_deletion(client: TestClient) -> None:
    today = client.get("/api/today").json()["content"]
    last_id = today["last_run"]["id"]

    client.delete(f"/api/activities/{last_id}")

    after = client.get("/api/today").json()["content"]
    assert after["last_run"]["id"] != last_id
    assert last_id not in [run["id"] for run in after["used_runs"]]


def test_deleted_run_is_gone_from_the_file(client: TestClient, tmp_path: Path) -> None:
    # Die anderen Läufe haben gleiche Messpunkte, dieser nicht.
    upload(client, fit(0, 61, hr=141))
    run_id = latest(client)
    client.patch(f"/api/activities/{run_id}", json={"title": SECRET})
    blob = details_blob(tmp_path, run_id)
    assert database(tmp_path).read_bytes().count(blob) == 1
    assert SECRET.encode() in database(tmp_path).read_bytes()

    client.delete(f"/api/activities/{run_id}")

    content = database(tmp_path).read_bytes()
    assert SECRET.encode() not in content
    assert blob not in content


def test_stored_explanations_are_deleted(client: TestClient, tmp_path: Path) -> None:
    with sqlite3.connect(database(tmp_path)) as connection:
        connection.execute(
            "INSERT INTO ai_explanation VALUES ('k', '2026-12-02', 'm', 'Text', 1, '2026-12-02')"
        )

    client.delete(f"/api/activities/{latest(client)}")

    assert rows(tmp_path, "SELECT * FROM ai_explanation") == []


def test_deleted_run_can_be_imported_again(client: TestClient) -> None:
    content = fit(1, 55)
    upload(client, content)
    run_id = latest(client)
    client.delete(f"/api/activities/{run_id}")

    result = client.post(
        "/api/activities/import?filename=lauf.fit",
        content=content,
        headers={"Content-Type": "application/octet-stream"},
    ).json()

    assert result[0]["status"] == "imported"


def test_deleting_an_unknown_run(client: TestClient) -> None:
    assert client.delete("/api/activities/9999").status_code == 404


# --- Alle Daten löschen ---


def test_everything_is_deleted(client: TestClient, tmp_path: Path) -> None:
    client.put("/api/today/reaction", json={"day": "2026-12-02", "reaction": "fits"})
    key = client.get("/api/today").json()["content"]["recommendation_key"]
    client.post(
        "/api/today/feedback",
        json={"day": "2026-12-02", "key": key, "rating": "helpful", "comment": SECRET},
    )
    client.put("/api/ai/note-consent", json={"consent": True})
    client.patch(f"/api/activities/{latest(client)}", json={"title": SECRET})
    # Tabelle aus einer früheren Version, die das Programm nicht mehr kennt.
    with sqlite3.connect(database(tmp_path)) as connection:
        connection.execute("CREATE TABLE ai_request (id INTEGER PRIMARY KEY, sent TEXT)")
        connection.execute("INSERT INTO ai_request (sent) VALUES (?)", (SECRET,))

    assert client.delete("/api/data").status_code == 204

    found = rows(tmp_path, "SELECT name FROM sqlite_master WHERE type = 'table'")
    tables = [name for (name,) in found]
    assert "ai_request" in tables
    assert {table: rows(tmp_path, f'SELECT * FROM "{table}"') for table in tables} == {
        table: [] for table in tables
    }
    assert SECRET.encode() not in database(tmp_path).read_bytes()
    assert client.get("/api/profile").json() is None
    assert client.get("/api/activities").json() == []
    assert client.get("/api/today").json() == {"missing": "profile", "content": None}
    assert client.get("/api/ai").json()["note_consent"] is False


def test_app_works_after_deleting_everything(client: TestClient) -> None:
    client.delete("/api/data")

    client.put("/api/profile", json={"goal": "10k", "max_hr": None})
    upload(client, make_fit(start=NOW - timedelta(days=1), timer_s=1800, elapsed_s=1800))

    assert len(runs(client)) == 1
    assert client.get("/api/today").json()["content"] is not None


def test_deleted_data_is_overwritten(client: TestClient) -> None:
    engine = client.app.state.engine  # type: ignore[attr-defined]
    with engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA secure_delete").scalar() == 1
