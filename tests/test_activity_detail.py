"""Ein Lauf im Detail (US-07): Splits, Abschnitte, Verläufe, Höhenmeter und Pausen."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from activity_files import make_gpx
from app.activity_detail import EMPTY, MAX_PACE_S_PER_KM, build_detail
from app.activity_import.intervals import group_laps
from app.main import create_app

METERS_PER_DEGREE = 111_195


def track(
    seconds: int,
    pace: float = 300,
    hr: float | None = 140,
    altitude: Any = 400.0,
    gps: bool = True,
    pauses: list[tuple[float, float]] | None = None,
    laps: list[dict[str, Any]] | None = None,
    east_m: float = 0,
) -> dict[str, Any]:
    """Messpunkte wie gespeichert, ein Punkt pro Sekunde, gleichmäßig nach Norden.

    altitude: fester Wert oder Funktion der Distanz. In Pausen steht man still.
    east_m: Ab hier geht es nach Osten statt nach Norden.
    """
    pauses = pauses or []
    times, distances = [], []
    distance = 0.0
    for second in range(seconds + 1):
        if second and not any(begin < second <= end for begin, end in pauses):
            distance += 1000 / pace
        times.append(float(second))
        distances.append(round(distance, 1))
    north = [min(d, east_m) if east_m else d for d in distances]
    east = [max(0.0, d - east_m) if east_m else 0.0 for d in distances]
    return {
        "time_s": times,
        "distance_m": distances,
        "hr": [hr] * len(times),
        "altitude_m": [altitude(d) if callable(altitude) else altitude for d in distances],
        "lat": [47 + n / METERS_PER_DEGREE if gps else None for n in north],
        "lon": [9 + e / METERS_PER_DEGREE / 0.682 if gps else None for e in east],
        "laps": laps or [],
        "pauses": [[begin, end] for begin, end in pauses],
    }


def lap(start_s: float, seconds: float, meters: float, hr: float = 150) -> dict[str, Any]:
    return {"start_s": start_s, "moving_time_s": seconds, "distance_m": meters, "avg_hr": hr}


# --- Splits ---


def test_splits_per_kilometer_with_the_rest_at_the_end() -> None:
    detail = build_detail(track(750))

    assert [(s.distance_m, s.moving_time_s) for s in detail.splits] == [
        (1000, 300),
        (1000, 300),
        (500, 150),
    ]
    assert detail.splits[0].pace_s_per_km == 300
    assert detail.splits[0].avg_hr == 140


def test_a_tiny_rest_is_no_split() -> None:
    # 2005 m: Die letzten 5 m wären ein Split mit unsinniger Pace.
    assert len(build_detail(track(601, pace=300 * 601 / 601.5)).splits) == 2


def test_pauses_do_not_count_in_split_times() -> None:
    detail = build_detail(track(420, pauses=[(100, 160)]))

    assert [s.moving_time_s for s in detail.splits] == [300, 60]
    assert [(p.distance_m, p.duration_s) for p in detail.pauses] == [(333.3, 60)]


def test_elevation_change_per_split() -> None:
    detail = build_detail(track(600, altitude=lambda d: 400 + d / 100))

    assert [s.elevation_m for s in detail.splits] == [10, 10]


# --- Werte für den ganzen Lauf ---


def test_elevation_gain_and_loss_without_noise() -> None:
    def altitude(distance: float) -> float:
        # Hoch auf 420 m, runter auf 405 m, dazu 1 m Rauschen.
        base = 400 + min(distance, 1000) / 50 - max(0, distance - 1000) / 66.7
        return base + (1 if int(distance) % 7 == 0 else 0)

    detail = build_detail(track(600, altitude=altitude))

    assert detail.elevation_gain_m == pytest.approx(20, abs=2)
    assert detail.elevation_loss_m == pytest.approx(15, abs=2)


def test_max_hr() -> None:
    data = track(300)
    data["hr"][100] = 171

    assert build_detail(data).max_hr == 171


def test_missing_values_are_none_not_zero() -> None:
    detail = build_detail(track(600, hr=None, altitude=None, gps=False))

    assert detail.max_hr is None
    assert detail.elevation_gain_m is None and detail.elevation_loss_m is None
    assert detail.route_size is None
    assert {s.avg_hr for s in detail.splits} == {None}
    assert {s.elevation_m for s in detail.splits} == {None}
    sample = detail.samples[10]
    assert (sample.hr, sample.altitude_m, sample.x, sample.lat) == (None, None, None, None)
    assert sample.pace_s_per_km == 300


def test_hr_of_zero_counts_as_missing() -> None:
    assert build_detail(track(300, hr=0)).max_hr is None


def test_without_details_everything_is_empty() -> None:
    assert build_detail(None) == EMPTY


def test_without_distance_everything_is_empty() -> None:
    data = track(300)
    data["distance_m"] = [None] * len(data["time_s"])

    assert build_detail(data) == EMPTY


# --- Verläufe und Strecke ---


def test_samples_cover_the_run_in_order() -> None:
    detail = build_detail(track(3000))

    distances = [s.distance_m for s in detail.samples]
    assert distances[0] == 0 and distances[-1] == 10_000
    assert distances == sorted(distances)
    assert 300 <= len(detail.samples) <= 410
    assert detail.samples[-1].moving_time_s == 3000


def test_pace_without_pauses() -> None:
    detail = build_detail(track(600, pauses=[(200, 260)]))

    assert {s.pace_s_per_km for s in detail.samples} == {300}


def test_walking_has_no_pace() -> None:
    detail = build_detail(track(600, pace=MAX_PACE_S_PER_KM + 60))

    assert {s.pace_s_per_km for s in detail.samples} == {None}


def test_route_keeps_its_proportions() -> None:
    # 1000 m nach Norden, dann 500 m nach Osten.
    detail = build_detail(track(450, east_m=1000))

    width, height = detail.route_size or (0, 0)
    assert height == 100
    assert width == pytest.approx(50, abs=2)
    xs = [s.x for s in detail.samples if s.x is not None]
    ys = [s.y for s in detail.samples if s.y is not None]
    assert 0 <= min(xs) and max(xs) <= width and 0 <= min(ys) and max(ys) <= 100
    # Start unten, nach Norden geht es in SVG nach oben.
    assert detail.samples[0].y == 100
    # Für die echte Karte: Start auf dem 47. Breitengrad, 1000 m weiter nördlich nach Osten.
    first, last = detail.samples[0], detail.samples[-1]
    assert (first.lat, first.lon) == (47, 9)
    assert last.lat == pytest.approx(47 + 1000 / METERS_PER_DEGREE, abs=1e-5)
    assert last.lon is not None and last.lon > 9


def test_gps_noise_is_no_route() -> None:
    # 30 m sind keine Strecke, z. B. auf dem Laufband.
    assert build_detail(track(600, pace=20_000)).route_size is None


# --- Abschnitte nach den Runden der Uhr ---


def test_automatic_kilometer_laps_add_nothing() -> None:
    laps = [lap(0, 300, 1000), lap(300, 300, 1000), lap(600, 150, 500)]

    assert build_detail(track(750, laps=laps)).segments is None


def test_own_laps_are_shown() -> None:
    laps = [lap(0, 240, 800), lap(240, 360, 1200), lap(600, 150, 500)]

    segments = build_detail(track(750, laps=laps)).segments or []

    assert [(s.kind, s.distance_m, s.moving_time_s) for s in segments] == [
        ("lap", 800, 240),
        ("lap", 1200, 360),
        ("lap", 500, 150),
    ]


def interval_laps() -> list[dict[str, Any]]:
    """Einlaufen, 3 × (2 min schnell, 1 min Traben), Auslaufen, dazu eine Runde aus Versehen."""
    laps = [lap(0, 600, 1700, 130)]
    start = 600.0
    for index in range(3):
        laps.append(lap(start, 120, 500, 170))
        if index == 0:
            laps.append(lap(start + 120, 3, 12, 171))
            start += 3
        laps.append(lap(start + 120, 60, 150, 150))
        start += 180
    laps.append(lap(start, 300, 850, 140))
    return laps


def test_intervals_are_named_by_their_part() -> None:
    segments = build_detail(track(1500, laps=interval_laps())).segments or []

    assert [s.kind for s in segments] == [
        "warmup",
        "work",
        "rest",
        "work",
        "rest",
        "work",
        "cooldown",
    ]
    # Die Runde aus Versehen zählt zum Abschnitt davor.
    assert (segments[1].moving_time_s, segments[1].distance_m) == (123, 512)
    assert segments[1].avg_hr == 170
    # Die Rast nach dem letzten schnellen Abschnitt ist schon Auslaufen.
    assert segments[-1].moving_time_s == 360


def test_group_laps_without_intervals() -> None:
    assert group_laps([lap(0, 300, 1000), lap(300, 300, 1000)]) is None


def test_group_laps_keeps_every_lap() -> None:
    laps = interval_laps()
    groups = group_laps(laps) or []

    assert sum(len(group) for _, group in groups) == len(laps)
    assert [is_fast for is_fast, _ in groups] == [False, True, False, True, False, True, False]


# --- Endpunkt ---


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(tmp_path / "test.db")) as test_client:
        yield test_client


def upload(client: TestClient, content: bytes) -> int:
    response = client.post(
        "/api/activities/import",
        params={"filename": "lauf.gpx"},
        content=content,
        headers={"Content-Type": "application/octet-stream"},
    )
    return response.json()[0]["activity_ids"][0]


def test_detail_of_a_run(client: TestClient) -> None:
    run_id = upload(client, make_gpx([(second, second * 3, 150) for second in range(1201)]))

    detail = client.get(f"/api/activities/{run_id}").json()

    assert detail["activity"]["id"] == run_id
    assert detail["activity"] == client.get("/api/activities").json()[0]
    assert detail["kind"] in {"easy", "unknown"}
    assert detail["intervals"] is None
    assert [round(split["distance_m"]) for split in detail["splits"]] == [1000, 1000, 1000, 600]
    assert detail["max_hr"] == 150
    assert detail["segments"] is None
    assert detail["samples"][0]["hr"] == 150


def test_detail_needs_no_profile(client: TestClient) -> None:
    run_id = upload(client, make_gpx())

    assert client.get(f"/api/activities/{run_id}").status_code == 200


def test_unknown_run(client: TestClient) -> None:
    response = client.get("/api/activities/999")

    assert response.status_code == 404
    assert response.json() == {"detail": "Diesen Lauf gibt es nicht."}


# --- Kadenz und Höhenmeter der Uhr ---


def test_cadence_in_samples_splits_and_average() -> None:
    data = track(600)
    data["cadence_spm"] = [170.0] * 301 + [180.0] * 300

    detail = build_detail(data)

    assert detail.avg_cadence_spm == 175
    assert detail.samples[0].cadence_spm == 170
    assert detail.samples[-1].cadence_spm == 180
    assert [split.avg_cadence_spm for split in detail.splits] == [170, 180]


def test_average_cadence_from_the_watch_wins() -> None:
    data = track(600)
    data["cadence_spm"] = [172.0] * 601
    data["avg_cadence_spm"] = 170

    assert build_detail(data).avg_cadence_spm == 170


def test_cadence_zero_is_standing() -> None:
    data = track(100)
    data["cadence_spm"] = [0.0] * 50 + [170.0] * 51

    assert build_detail(data).avg_cadence_spm == 170


def test_older_runs_have_no_cadence() -> None:
    detail = build_detail(track(600))

    assert detail.avg_cadence_spm is None
    assert all(sample.cadence_spm is None for sample in detail.samples)


def test_elevation_from_the_watch_wins() -> None:
    data = track(600, altitude=lambda d: 400 + d / 100)
    data["ascent_m"], data["descent_m"] = 25, 3

    detail = build_detail(data)

    assert (detail.elevation_gain_m, detail.elevation_loss_m) == (25, 3)


def test_elevation_is_computed_without_watch_values() -> None:
    data = track(600, altitude=lambda d: 400 + d / 100)
    data["ascent_m"], data["descent_m"] = None, None

    assert (build_detail(data).elevation_gain_m, build_detail(data).elevation_loss_m) == (20, 0)
