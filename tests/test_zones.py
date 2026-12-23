"""Pulszonen (US-22)."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from activity_files import make_fit
from app.clock import get_now
from app.coach.zones import current_zones, estimate
from app.main import create_app
from test_garmin import KEY, FakeGarmin, fetch, zipped
from test_reaction import NOW

WATCH = (99, 119, 149, 161, 178, 198)


@pytest.fixture
def garmin() -> FakeGarmin:
    return FakeGarmin()


@pytest.fixture
def client(tmp_path: Path, garmin: FakeGarmin) -> Iterator[TestClient]:
    app = create_app(tmp_path / "test.db", garmin_client=garmin)
    app.dependency_overrides[get_now] = lambda: NOW
    with TestClient(app) as test_client:
        yield test_client


def test_zones_come_from_the_profile_else_from_the_max_hr() -> None:
    assert estimate(200) == (120, 150, 164, 180)

    custom = current_zones([110, 140, 160, 175], "custom", 190)
    assert custom is not None and custom.upper == (110, 140, 160, 175)
    assert custom.source == "custom" and custom.max_hr == 190
    estimated = current_zones(None, None, 200)
    assert estimated is not None and estimated.source == "estimate"
    assert estimated.zone_of(100) == 0 and estimated.zone_of(150) == 1
    assert estimated.zone_of(181) == 4
    # Ohne maximalen Puls und ohne Läufe mit Puls lässt sich nichts schätzen.
    assert current_zones(None, None, None) is None


def test_zones_are_checked_saved_and_reset(client: TestClient) -> None:
    profile = client.put("/api/profile", json={"goal": "10k", "max_hr": 200}).json()
    expected = {"upper": [120, 150, 164, 180], "max_hr": 200, "source": "estimate"}
    assert profile["zones"] == expected

    falling = {"goal": "10k", "max_hr": 200, "hr_zones": [120, 150, 140, 180]}
    assert client.put("/api/profile", json=falling).status_code == 422
    above_max = {"goal": "10k", "max_hr": 170, "hr_zones": [120, 150, 164, 180]}
    assert client.put("/api/profile", json=above_max).status_code == 422

    own = {"goal": "10k", "max_hr": 200, "hr_zones": [125, 155, 165, 182]}
    saved = client.put("/api/profile", json=own).json()
    assert saved["hr_zones_source"] == "custom"
    assert saved["zones"]["upper"] == [125, 155, 165, 182]

    reset = client.put("/api/profile", json={"goal": "10k", "max_hr": 200}).json()
    assert reset["hr_zones"] is None and reset["zones"]["source"] == "estimate"


def test_zones_are_taken_from_garmin_only_on_request(
    client: TestClient, garmin: FakeGarmin
) -> None:
    own = {"goal": "10k", "max_hr": None, "hr_zones": [110, 140, 160, 175]}
    client.put("/api/profile", json=own)
    client.put("/api/garmin", json={"api_key": KEY, "valid_days": 30})
    garmin.add(11, days_ago=3)
    garmin.add(13, days_ago=1)
    # Der neueste Lauf hat Zonen, als ZIP wie meist bei Garmin.
    newest = make_fit(start=garmin.activities[13][0].start_time, watch_zones=WATCH)
    garmin.activities[13] = (garmin.activities[13][0], zipped(newest, "13_ACTIVITY.fit"))

    # Der Abruf der Läufe lässt selbst eingetragene Zonen in Ruhe.
    assert fetch(client)["complete"] is True
    assert client.get("/api/profile").json()["hr_zones_source"] == "custom"

    response = client.post("/api/garmin/zones", json={})
    assert response.status_code == 200, response.text
    taken = response.json()
    assert taken["hr_zones"] == [119, 149, 161, 178] and taken["max_hr"] == 198
    assert taken["hr_zones_source"] == "garmin" and taken["hr_zones_synced_at"] is not None

    # Unverändert gespeichert bleibt es „von Garmin“, geändert wird es „selbst eingetragen“.
    kept = client.put("/api/profile", json={**taken, "goal": "half_marathon"}).json()
    assert kept["hr_zones_source"] == "garmin" and kept["hr_zones_synced_at"] is not None
    changed = {**taken, "hr_zones": [119, 150, 161, 178], "hr_zones_source": "custom"}
    edited = client.put("/api/profile", json=changed).json()
    assert edited["hr_zones_source"] == "custom" and edited["hr_zones_synced_at"] is None


def test_no_zones_at_garmin(client: TestClient, garmin: FakeGarmin) -> None:
    client.put("/api/profile", json={"goal": "10k", "max_hr": None})
    client.put("/api/garmin", json={"api_key": KEY, "valid_days": 30})
    garmin.add(11, days_ago=1)

    response = client.post("/api/garmin/zones", json={})

    assert response.status_code == 404
    assert client.get("/api/profile").json()["hr_zones"] is None


def test_max_hr_from_the_age_also_decides_which_runs_are_hard(client: TestClient) -> None:
    """US-35: Nur locker gelaufen, einmal kurz bis 172. Mit 30 Jahren sind 187 zu erwarten."""
    hrs = (135,) * 110 + (155,) * 30 + (172,) * 12
    content = make_fit(start=NOW.replace(hour=7), timer_s=300, elapsed_s=300, record_hrs=hrs)
    response = client.post(
        "/api/activities/import",
        params={"filename": "lauf.fit"},
        content=content,
        headers={"Content-Type": "application/octet-stream"},
    )
    activity_id = response.json()[0]["activity_ids"][0]

    def result(**profile: object) -> tuple[int, str]:
        saved = client.put("/api/profile", json={"goal": "10k", **profile}).json()
        return saved["zones"]["max_hr"], client.get(f"/api/activities/{activity_id}").json()["kind"]

    assert result() == (172, "hard")
    born = NOW.year - 30
    assert result(birth_year=born) == (187, "easy")
    # Der eingetragene Wert geht vor, und gemessen wurde mehr als die Formel mit 70 ergibt.
    assert result(birth_year=born, max_hr=200) == (200, "easy")
    assert result(birth_year=NOW.year - 70)[0] == 172


def test_time_per_zone_on_the_detail_page_and_per_week(client: TestClient) -> None:
    client.put("/api/profile", json={"goal": "10k", "max_hr": 200})
    hrs = (130,) * 120 + (170,) * 60
    content = make_fit(start=NOW.replace(hour=7), timer_s=300, elapsed_s=300, record_hrs=hrs)
    response = client.post(
        "/api/activities/import",
        params={"filename": "lauf.fit"},
        content=content,
        headers={"Content-Type": "application/octet-stream"},
    )
    activity_id = response.json()[0]["activity_ids"][0]

    detail = client.get(f"/api/activities/{activity_id}").json()
    zone_2, zone_4 = detail["zone_seconds"][1], detail["zone_seconds"][3]
    assert zone_2 > zone_4 > 0
    assert detail["zones"]["source"] == "estimate"
    week = client.get("/api/progress").json()["weeks"][-1]
    assert week["zone_seconds"] == detail["zone_seconds"]
