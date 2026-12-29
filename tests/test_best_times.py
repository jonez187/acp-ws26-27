"""Bestzeiten über feste Distanzen (US-23)."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from activity_files import make_fit
from app.best_times import best_times_from_details, bests_in_run, new_best, rank
from app.clock import get_now
from app.main import create_app
from app.models import Activity

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)


def times_of(*parts: tuple[int, float]) -> dict[str, list[float]]:
    """Schnellste Abschnitte eines Laufs. Teil: (Sekunden, Meter pro Sekunde), ein Punkt je s."""
    times, distances = [0], [0.0]
    for seconds, speed in parts:
        for _ in range(seconds):
            times.append(times[-1] + 1)
            distances.append(distances[-1] + speed)
    return best_times_from_details({"time_s": times, "distance_m": distances})["times"]


# --- Berechnung ---


def test_finds_the_fastest_part_of_a_longer_run() -> None:
    # 2 km locker, 1 km in 200 s, 2 km locker.
    found = times_of((800, 2.5), (200, 5), (800, 2.5))

    assert found["1k"] == [200, 2000]
    assert found["400m"][0] == 80
    # Die Meile schließt das schnelle Stück ein, der Rest ist locker.
    assert found["1mi"][0] == round(200 + 609.344 / 2.5)
    assert found["5k"] == [1800, 0]
    assert "10k" not in found


def test_part_may_end_at_a_point_and_begin_between_two() -> None:
    # Punkte alle 10 s, die letzten 350 m sind schnell: Der Abschnitt beginnt 50 m davor.
    times = list(range(0, 171, 10))
    distances = [second * 3.0 if second <= 100 else 300 + (second - 100) * 5.0 for second in times]
    found = best_times_from_details({"time_s": times, "distance_m": distances})["times"]

    assert found["400m"] == [round(70 + 50 / 3), 250]


def test_pauses_count() -> None:
    assert times_of((250, 4))["1k"][0] == 250
    assert times_of((125, 4), (60, 0), (125, 4))["1k"][0] == 310


def test_measuring_errors_do_not_count() -> None:
    # Schneller als der Weltrekord über 1000 m.
    assert "1k" not in times_of((100, 10.5))
    # Ein Sprung um 300 m in einer Sekunde: Abschnitte darüber hinweg zählen nicht.
    found = times_of((200, 3), (1, 300), (200, 3))
    assert found["400m"][0] == 133
    assert "1k" not in found


# --- Rangliste ---


@dataclass
class FakeRun:
    id: int
    seconds: dict[str, int]
    distance_estimated: bool = False
    start_time: datetime = field(init=False)
    best_times: dict[str, Any] = field(init=False)

    def __post_init__(self) -> None:
        self.start_time = NOW + timedelta(days=self.id)
        self.best_times = {"times": {key: [value, 0] for key, value in self.seconds.items()}}


def test_ranking_and_history() -> None:
    runs = [FakeRun(id, {"5k": s}) for id, s in enumerate([1600, 1500, 1550, 1500, 1450], 1)]
    [five] = rank(reversed(runs))

    # Bei gleicher Zeit zählt der frühere Lauf, und sie ist keine Verbesserung.
    assert [entry.activity_id for entry in five.best] == [5, 2, 4]
    assert [entry.seconds for entry in five.history] == [1600, 1500, 1450]
    assert [(best.distance, best.rank) for best in bests_in_run([five], 2)] == [("5k", 2)]
    # Auch ohne Platz unter den besten stehen die Zeiten beim Lauf.
    assert [(best.seconds, best.rank) for best in bests_in_run([five], 1)] == [(1600, None)]
    assert [best.improvement_s for id in (5, 2) for best in bests_in_run([five], id)] == [50, None]


def test_new_best_names_the_longest_distance_and_the_gain() -> None:
    before = FakeRun(1, {"1k": 300, "5k": 1600})
    latest = FakeRun(2, {"1k": 280, "5k": 1560, "10k": 3500})

    found = new_best(rank([before, latest]), [2])

    # Über 10 km ist es die erste Zeit, also keine Verbesserung.
    assert found is not None
    assert (found.distance, found.seconds, found.improvement_s, found.others) == ("5k", 1560, 40, 1)
    assert new_best(rank([before]), [1]) is None
    assert new_best(rank([before, FakeRun(2, {"5k": 1700})]), [2]) is None


def test_new_best_compares_a_session_with_the_runs_before() -> None:
    """Zwei Aufzeichnungen einer Einheit (US-32): Der Vergleich ist die Zeit davor."""
    runs = [FakeRun(1, {"1k": 300}), FakeRun(2, {"1k": 290}), FakeRun(3, {"1k": 280})]

    found = new_best(rank(runs), [2, 3])

    assert found is not None and (found.activity_id, found.improvement_s) == (3, 20)


# --- API ---


def make_client(db: Path) -> TestClient:
    app = create_app(db)
    app.dependency_overrides[get_now] = lambda: NOW
    return TestClient(app)


def add_run(client: TestClient, days_ago: int, seconds: int) -> int:
    """Importiert einen Lauf und setzt seine Zeit über 400 m."""
    response = client.post(
        "/api/activities/import?filename=a.fit",
        content=make_fit(
            start=NOW - timedelta(days=days_ago), record_hrs=(150,) * 200, with_position=True
        ),
        headers={"Content-Type": "application/octet-stream"},
    )
    [id] = response.json()[0]["activity_ids"]
    with Session(client.app.state.engine) as session:  # type: ignore[attr-defined]
        activity = session.get(Activity, id)
        assert activity is not None and activity.best_times is not None
        # 3 m/s, siehe make_fit.
        assert activity.best_times["times"]["400m"][0] == 133
        activity.best_times = {**activity.best_times, "times": {"400m": [seconds, 50]}}
        session.commit()
    return id


def best_ids(bests: list[dict[str, Any]]) -> list[int]:
    return [entry["activity_id"] for entry in bests[0]["best"]] if bests else []


def test_api_shows_and_forgets(tmp_path: Path) -> None:
    with make_client(tmp_path / "test.db") as client:
        client.put("/api/profile", json={"goal": "10k", "max_hr": 190})
        old, new = add_run(client, 5, 110), add_run(client, 1, 100)

        assert best_ids(client.get("/api/progress").json()["best_times"]) == [new, old]
        assert client.get(f"/api/activities/{new}").json()["best_times"] == [
            {
                "distance": "400m",
                "seconds": 100,
                "start_m": 50,
                "distance_m": 400,
                "rank": 1,
                "improvement_s": 10,
            }
        ]
        today = client.get("/api/today").json()["content"]
        assert today["new_best"]["improvement_s"] == 10

        client.delete(f"/api/activities/{new}")
        assert best_ids(client.get("/api/progress").json()["best_times"]) == [old]
