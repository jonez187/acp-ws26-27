from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

VALID_PROFILE = {
    "goal": "half_marathon",
    "experience_level": "intermediate",
    "running_days": 4,
}


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(tmp_path / "test.db")) as test_client:
        yield test_client


def test_profile_is_null_before_first_save(client: TestClient) -> None:
    response = client.get("/api/profile")

    assert response.status_code == 200
    assert response.json() is None


@pytest.mark.parametrize(
    ("field", "value"),
    [
        *[("goal", goal) for goal in ("10k", "half_marathon", "marathon", "fitness")],
        *[("experience_level", level) for level in ("beginner", "intermediate", "advanced")],
        *[("running_days", days) for days in (2, 3, 4, 5, 6)],
    ],
)
def test_every_selectable_value_can_be_saved(
    client: TestClient, field: str, value: str | int
) -> None:
    profile = {**VALID_PROFILE, field: value}

    response = client.put("/api/profile", json=profile)

    assert response.status_code == 200
    assert response.json() == profile
    assert client.get("/api/profile").json() == profile


def test_profile_can_be_changed(client: TestClient) -> None:
    changed = {"goal": "10k", "experience_level": "beginner", "running_days": 2}
    client.put("/api/profile", json=VALID_PROFILE)

    client.put("/api/profile", json=changed)

    assert client.get("/api/profile").json() == changed


@pytest.mark.parametrize("missing", ["goal", "experience_level", "running_days"])
def test_incomplete_profile_is_rejected(client: TestClient, missing: str) -> None:
    incomplete = {key: value for key, value in VALID_PROFILE.items() if key != missing}

    assert client.put("/api/profile", json=incomplete).status_code == 422
    assert client.get("/api/profile").json() is None


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("goal", "ultra"),
        ("goal", ""),
        ("goal", None),
        ("experience_level", "pro"),
        ("experience_level", None),
        ("running_days", 1),
        ("running_days", 7),
        ("running_days", 3.5),
        ("running_days", "4"),
        ("running_days", None),
    ],
)
def test_invalid_value_does_not_overwrite_profile(
    client: TestClient, field: str, value: object
) -> None:
    client.put("/api/profile", json=VALID_PROFILE)

    response = client.put("/api/profile", json={**VALID_PROFILE, field: value})

    assert response.status_code == 422
    assert client.get("/api/profile").json() == VALID_PROFILE


def test_profile_survives_restart(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    with TestClient(create_app(db_path)) as client:
        client.put("/api/profile", json=VALID_PROFILE)

    with TestClient(create_app(db_path)) as restarted_client:
        assert restarted_client.get("/api/profile").json() == VALID_PROFILE
