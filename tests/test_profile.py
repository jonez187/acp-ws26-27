from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.main import create_app

VALID_PROFILE = {
    "goal": "half_marathon",
    "max_hr": None,
}


def entered(data: dict[str, object]) -> dict[str, object]:
    """Nur das Eingegebene, ohne das, was die App daraus ableitet."""
    return {key: data[key] for key in ("goal", "max_hr")}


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
        *[("max_hr", hr) for hr in (None, 230)],
    ],
)
def test_every_selectable_value_can_be_saved(
    client: TestClient, field: str, value: str | int | None
) -> None:
    profile = {**VALID_PROFILE, field: value}

    response = client.put("/api/profile", json=profile)

    assert response.status_code == 200
    assert entered(response.json()) == profile
    assert entered(client.get("/api/profile").json()) == profile


def test_profile_can_be_changed(client: TestClient) -> None:
    changed = {
        "goal": "10k",
        "max_hr": 185,
    }
    client.put("/api/profile", json=VALID_PROFILE)

    client.put("/api/profile", json=changed)

    assert entered(client.get("/api/profile").json()) == changed


def test_profile_without_goal_is_rejected(client: TestClient) -> None:
    assert client.put("/api/profile", json={"max_hr": 190}).status_code == 422
    assert client.get("/api/profile").json() is None


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("max_hr", 119),
        ("max_hr", 231),
        ("max_hr", "190"),
        ("birth_year", 1899),
        ("birth_year", 2100),
    ],
)
def test_invalid_value_does_not_overwrite_profile(
    client: TestClient, field: str, value: object
) -> None:
    client.put("/api/profile", json=VALID_PROFILE)

    response = client.put("/api/profile", json={**VALID_PROFILE, field: value})

    assert response.status_code == 422
    assert entered(client.get("/api/profile").json()) == VALID_PROFILE


def test_max_hr_is_optional_and_can_be_removed(client: TestClient) -> None:
    client.put("/api/profile", json={**VALID_PROFILE, "max_hr": 190})
    without = {key: value for key, value in VALID_PROFILE.items() if key != "max_hr"}

    assert client.put("/api/profile", json=without).status_code == 200
    assert client.get("/api/profile").json()["max_hr"] is None


def test_profile_survives_restart(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    with TestClient(create_app(db_path)) as client:
        client.put("/api/profile", json=VALID_PROFILE)

    with TestClient(create_app(db_path)) as restarted_client:
        assert entered(restarted_client.get("/api/profile").json()) == VALID_PROFILE


def test_profile_of_an_earlier_version_can_still_be_used(tmp_path: Path) -> None:
    """Früher gab es Niveau und Lauftage, beides musste ausgefüllt sein."""
    db_path = tmp_path / "test.db"
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE profile (id INTEGER NOT NULL PRIMARY KEY, goal VARCHAR NOT NULL, "
                "experience_level VARCHAR NOT NULL, running_days INTEGER NOT NULL)"
            )
        )
    with TestClient(create_app(db_path)) as client:
        assert client.put("/api/profile", json=VALID_PROFILE).status_code == 200
    with engine.begin() as connection:
        connection.execute(text("UPDATE profile SET experience_level='beginner', running_days=6"))

    with TestClient(create_app(db_path)) as client:
        client.put("/api/profile", json={"goal": "10k", "max_hr": 190})
        assert entered(client.get("/api/profile").json()) == {"goal": "10k", "max_hr": 190}
    with engine.connect() as connection:
        stored = connection.execute(text("SELECT experience_level, running_days FROM profile"))
        assert stored.one() == ("beginner", 6)
    engine.dispose()
