"""Namen und Streckenformen der Läufe (US-13)."""

import math
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from random import Random

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from activity_files import START, make_fit, make_gpx, make_tcx
from app.activity_import.fit import parse_fit
from app.activity_import.route import MIN_EXTENT_M, SIZE, simplify_route
from app.activity_import.types import clean_name
from app.activity_import.xml_formats import parse_gpx
from app.main import create_app

METERS_PER_DEGREE = 111_195


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(tmp_path / "test.db")) as test_client:
        yield test_client


def upload(client: TestClient, filename: str, content: bytes) -> dict:
    response = client.post(
        "/api/activities/import",
        params={"filename": filename},
        content=content,
        headers={"Content-Type": "application/octet-stream"},
    )
    return response.json()[0]


def only_run(client: TestClient) -> dict:
    [run] = client.get("/api/activities").json()
    return run


# --- Namen ---


def test_fit_workout_name() -> None:
    assert parse_fit(make_fit(workout_name="4x4 vo2Max"))[0].name == "4x4 vo2Max"


def test_fit_without_workout_has_no_name() -> None:
    assert parse_fit(make_fit())[0].name is None


def test_fit_workout_name_is_not_used_for_several_activities() -> None:
    assert [run.name for run in parse_fit(make_fit(workout_name="X", sessions=2))] == [None, None]


@pytest.mark.parametrize(
    ("raw", "expected"), [(None, None), ("", None), ("Insellauf", "Insellauf"), (" ä &amp; ö ", "ä & ö")]
)
def test_gpx_track_name(raw: str | None, expected: str | None) -> None:
    assert parse_gpx(make_gpx(name=raw))[0].name == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Lange \n Runde\t ", "Lange Runde"),
        ("a\x00b", "a b"),
        ("\x00\n ", None),
        (None, None),
        ("x" * 150, "x" * 100),
        ("x" * 99 + " y", "x" * 99),
    ],
)
def test_clean_name(raw: object, expected: str | None) -> None:
    assert clean_name(raw) == expected


def test_name_from_file_becomes_title(client: TestClient) -> None:
    upload(client, "a.fit", make_fit(workout_name="Tempolauf"))

    assert only_run(client)["title"] == "Tempolauf"


def test_title_can_be_changed_and_reset(client: TestClient) -> None:
    upload(client, "a.fit", make_fit(workout_name="Tempolauf"))
    url = f"/api/activities/{only_run(client)['id']}"

    response = client.patch(url, json={"title": "  Mein  Lauf "})

    assert (response.status_code, response.json()["title"]) == (200, "Mein Lauf")
    assert only_run(client)["title"] == "Mein Lauf"
    assert client.patch(url, json={"title": "  "}).json()["title"] == "Tempolauf"


def test_title_without_name_in_file(client: TestClient) -> None:
    upload(client, "a.fit", make_fit())
    url = f"/api/activities/{only_run(client)['id']}"

    assert only_run(client)["title"] is None
    assert client.patch(url, json={"title": "Seerunde"}).json()["title"] == "Seerunde"
    assert client.patch(url, json={"title": ""}).json()["title"] is None


def test_renaming_only_affects_this_run(client: TestClient) -> None:
    first = upload(client, "a.fit", make_fit())["activity_ids"][0]
    upload(client, "b.fit", make_fit(start=START + timedelta(days=1), workout_name="B"))

    client.patch(f"/api/activities/{first}", json={"title": "A"})

    assert [run["title"] for run in client.get("/api/activities").json()] == ["B", "A"]


@pytest.mark.parametrize("body", [{}, {"title": None}, {"title": 5}, {"title": "x" * 101}])
def test_invalid_title_is_rejected(client: TestClient, body: dict) -> None:
    upload(client, "a.fit", make_fit(workout_name="Tempolauf"))

    response = client.patch(f"/api/activities/{only_run(client)['id']}", json=body)

    assert response.status_code == 422
    assert only_run(client)["title"] == "Tempolauf"


def test_renaming_unknown_run(client: TestClient) -> None:
    assert client.patch("/api/activities/99", json={"title": "x"}).status_code == 404


def test_reimport_adds_missing_name_but_keeps_own_one(client: TestClient) -> None:
    upload(client, "a.fit", make_fit())
    url = f"/api/activities/{only_run(client)['id']}"
    client.patch(url, json={"title": "Eigener"})

    upload(client, "a.fit", make_fit(workout_name="Aus der Datei"))

    assert only_run(client)["title"] == "Eigener"
    assert client.patch(url, json={"title": ""}).json()["title"] == "Aus der Datei"


def test_reimport_does_not_replace_name(client: TestClient) -> None:
    upload(client, "a.fit", make_fit(workout_name="Erster"))
    upload(client, "a.gpx", make_gpx(name="Zweiter"))

    assert only_run(client)["title"] == "Erster"


# --- Streckenform ---


def coordinates(points: list[tuple[float, float]], lat: float = 47) -> list[tuple[float, float]]:
    """Punkte in Metern (Osten, Norden) als Breite und Länge."""
    per_degree_lon = METERS_PER_DEGREE * math.cos(math.radians(lat))
    return [(lat + north / METERS_PER_DEGREE, 9 + east / per_degree_lon) for east, north in points]


def test_square_keeps_corners_and_drops_points_between() -> None:
    side = [(i * 10.0) for i in range(101)]
    square = [(x, 0.0) for x in side] + [(1000.0, y) for y in side]
    square += [(1000 - x, 1000.0) for x in side] + [(0.0, 1000 - y) for y in side]

    route = simplify_route(coordinates(square))

    assert [(round(x), round(y)) for x, y in route] == [
        (0, 100),
        (100, 100),
        (100, 0),
        (0, 0),
        (0, 100),
    ]


@pytest.mark.parametrize("lat", [0, 47, 65, -35])
def test_shape_is_not_distorted_at_any_latitude(lat: float) -> None:
    """Doppelt so breit wie hoch muss es auch bleiben."""
    route = simplify_route(coordinates([(0, 0), (2000, 0), (2000, 1000), (0, 1000)], lat))

    xs, ys = [x for x, _ in route], [y for _, y in route]
    assert max(xs) - min(xs) == pytest.approx(SIZE, abs=0.5)
    assert max(ys) - min(ys) == pytest.approx(SIZE / 2, abs=0.5)
    # In der kurzen Richtung mittig.
    assert min(ys) == pytest.approx(SIZE / 4, abs=0.5)


def test_north_is_up_and_east_is_right() -> None:
    [start, end] = simplify_route(coordinates([(0, 0), (1000, 1000)]))

    assert end[0] > start[0]
    assert end[1] < start[1]


def test_curve_stays_recognizable() -> None:
    angles = [i * 2 * math.pi / 720 for i in range(721)]
    circle = [(500 * math.cos(a), 500 * math.sin(a)) for a in angles]

    route = simplify_route(coordinates(circle))

    assert 12 <= len(route) <= 60
    assert all(math.dist(point, (50, 50)) == pytest.approx(50, abs=1) for point in route)


def test_route_contains_no_coordinates() -> None:
    route = simplify_route(coordinates([(0, 0), (800, 300), (100, 900)]))

    assert all(0 <= value <= SIZE for point in route for value in point)


def test_long_recording_is_limited() -> None:
    # Jeder Punkt weicht weit ab, weglassen lässt sich beim Vereinfachen also keiner.
    random = Random(1)
    noise = [(random.uniform(0, 5000), random.uniform(0, 5000)) for _ in range(3000)]

    assert len(simplify_route(coordinates(noise))) <= 801


def test_long_recording_keeps_start_and_end() -> None:
    # 2502 Punkte, jeder vierte wird verwendet: Der letzte wäre nicht dabei.
    line = [(i * 1.0, 0.0) for i in range(2501)] + [(2500.0, 2500.0)]

    route = simplify_route(coordinates(line))

    assert (route[0], route[-1]) == ((0, 100), (100, 0))


def test_turning_point_of_out_and_back_run_is_kept() -> None:
    """Der Wendepunkt liegt auf der verlängerten Linie von Start zu Ziel."""
    route = simplify_route(coordinates([(0, 0), (1000, 0), (400, 0)]))

    assert [round(x) for x, _ in route] == [0, 100, 40]


@pytest.mark.parametrize(
    "points",
    [[], [(0, 0)], [(0, 0), (0, 0)], [(0, 0), (MIN_EXTENT_M - 1, 0), (3, 10)]],
)
def test_no_route_without_real_movement(points: list[tuple[float, float]]) -> None:
    assert simplify_route(coordinates(points)) == []


@pytest.mark.parametrize(
    ("filename", "content"), [("a.gpx", make_gpx()), ("a.tcx", make_tcx(with_position=True))]
)
def test_route_is_stored_on_import(client: TestClient, filename: str, content: bytes) -> None:
    upload(client, filename, content)

    assert only_run(client)["route"] == [[50, 100], [50, 0]]


def test_run_without_gps_has_empty_route(client: TestClient) -> None:
    upload(client, "laufband.fit", make_fit(record_hrs=(140, 150)))

    assert only_run(client)["route"] == []


def test_run_without_points_has_no_route(client: TestClient) -> None:
    upload(client, "a.fit", make_fit())

    assert only_run(client)["route"] is None


def test_database_from_before_names_and_routes(tmp_path: Path) -> None:
    """Spalten kommen dazu, Strecken werden berechnet, alles andere bleibt."""
    path = tmp_path / "old.db"
    app = create_app(path)
    with TestClient(app) as client:
        upload(client, "a.gpx", make_gpx())
        before = only_run(client)
        with app.state.engine.begin() as connection:
            for column in ("name", "custom_name", "route"):
                connection.execute(text(f"ALTER TABLE activity DROP COLUMN {column}"))

    for _ in range(2):
        with TestClient(create_app(path)) as client:
            assert only_run(client) == before
            assert before["route"]


def test_route_of_run_with_gps_is_not_recalculated(tmp_path: Path) -> None:
    path = tmp_path / "test.db"
    app = create_app(path)
    with TestClient(app) as client:
        upload(client, "a.gpx", make_gpx())
        with app.state.engine.begin() as connection:
            connection.execute(text("UPDATE activity SET route = '[[1, 2], [3, 4]]'"))

    with TestClient(create_app(path)) as client:
        assert only_run(client)["route"] == [[1, 2], [3, 4]]


def test_missing_details_also_add_the_route(client: TestClient) -> None:
    upload(client, "a.fit", make_fit())
    assert only_run(client)["route"] is None

    upload(client, "a.gpx", make_gpx())

    assert only_run(client)["route"] == [[50, 100], [50, 0]]
