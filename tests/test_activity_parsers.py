"""Auslesen der Formate FIT, GPX und TCX (US-02)."""

import math
import struct
from datetime import datetime, timedelta, timezone
from pathlib import Path

import fitdecode
import pytest

from activity_files import START, make_fit, make_gpx, make_tcx
from app.activity_import.details import ActivityDetails, Lap, SamplePoint
from app.activity_import.fit import parse_fit
from app.activity_import.track import TrackPoint, pauses_from_gaps, summarize_track
from app.activity_import.types import ImportFileError, classify_sport
from app.activity_import.xml_formats import parse_gpx, parse_tcx

DATA_DIR = Path(__file__).parent / "data"


# --- FIT ---


def test_real_fit_file_is_read() -> None:
    """Echter Lauf (Garmin Forerunner 955), reduziert auf die Zusammenfassung."""
    [run] = parse_fit((DATA_DIR / "garmin_run.fit").read_bytes())

    assert run.sport == "running"
    assert run.start_time == datetime(2026, 10, 11, 14, 54, 38, tzinfo=timezone.utc)
    assert run.distance_m == pytest.approx(14244.39)
    assert run.moving_time_s == pytest.approx(5216.79)
    assert run.elapsed_time_s == pytest.approx(5480.077)
    assert run.avg_hr == 144
    assert not run.distance_estimated


def test_real_fit_file_contains_no_private_data() -> None:
    """Das Repository ist öffentlich: keine Positionen, Geräte- oder Profildaten."""
    with fitdecode.FitReader(str(DATA_DIR / "garmin_run.fit")) as reader:
        messages = [frame for frame in reader if isinstance(frame, fitdecode.FitDataMessage)]

    assert {message.name for message in messages} == {"file_id", "session", "activity"}
    fields = {field.name for message in messages for field in message.fields}
    assert not [name for name in fields if "position" in name or "serial" in name]


def test_fit_moving_and_elapsed_time_are_separate() -> None:
    [run] = parse_fit(make_fit(timer_s=3000, elapsed_s=3120))

    assert (run.moving_time_s, run.elapsed_time_s) == (3000, 3120)


def test_fit_without_heart_rate() -> None:
    [run] = parse_fit(make_fit(avg_hr=None))

    assert run.avg_hr is None
    assert run.distance_m == 10_000


def test_fit_average_heart_rate_falls_back_to_records() -> None:
    [run] = parse_fit(make_fit(avg_hr=None, record_hrs=(140, 150, 160)))

    assert run.avg_hr == 150


def test_fit_other_sport() -> None:
    [activity] = parse_fit(make_fit(sport="cycling"))

    assert (activity.sport, activity.sport_label) == ("other", "Radfahren")


def test_fit_without_distance_is_rejected() -> None:
    with pytest.raises(ImportFileError, match="keine Distanz"):
        parse_fit(make_fit(distance_m=None))


def test_fit_without_activity_is_rejected() -> None:
    with pytest.raises(ImportFileError, match="keine Aktivität"):
        parse_fit(make_fit(sessions=0, file_type=5))


def _flip_byte(content: bytes) -> bytes:
    middle = len(content) // 2
    return content[:middle] + bytes([content[middle] ^ 0xFF]) + content[middle + 1 :]


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(b"", id="leer"),
        pytest.param(make_fit()[: len(make_fit()) // 2], id="abgeschnitten"),
        pytest.param(_flip_byte(make_fit()), id="verändertes Byte"),
    ],
)
def test_damaged_fit_is_rejected(content: bytes) -> None:
    with pytest.raises(ImportFileError, match="beschädigt oder keine gültige FIT-Datei"):
        parse_fit(content)


def test_fit_with_changed_value_is_rejected() -> None:
    """Aufbau intakt, aber ein Wert wurde verändert: Nur die Prüfsumme verrät es."""
    distance, changed = (struct.pack("<I", cm) for cm in (1_000_000, 2_000_000))
    content = make_fit(distance_m=10_000)
    assert content.count(distance) == 1

    with pytest.raises(ImportFileError, match="beschädigt"):
        parse_fit(content.replace(distance, changed))


def test_xml_with_entity_definitions_is_rejected() -> None:
    """Entities könnten eine kleine Datei beim Lesen riesig werden lassen."""
    doctype = b'<?xml version="1.0"?><!DOCTYPE gpx [<!ENTITY a "running">]>'
    content = make_gpx().replace(b'<?xml version="1.0"?>', doctype)

    with pytest.raises(ImportFileError, match="beschädigt"):
        parse_gpx(content.replace(b"<type>running</type>", b"<type>&a;</type>"))


# Nach dem Kopf, mitten in den Daten und kurz vor dem Ende abgeschnitten.
@pytest.mark.parametrize("cut", [0, 70, 140])
def test_truncated_real_fit_never_crashes(cut: int) -> None:
    with pytest.raises(ImportFileError):
        parse_fit((DATA_DIR / "garmin_run.fit").read_bytes()[:cut])


# --- GPX ---


def test_gpx_run() -> None:
    [run] = parse_gpx(make_gpx())

    assert run.sport == "running"
    assert run.start_time == START
    assert run.distance_m == pytest.approx(1800, rel=0.001)
    assert (run.moving_time_s, run.elapsed_time_s) == (600, 600)
    assert run.avg_hr == 150
    assert run.distance_estimated


def test_gpx_pause_counts_only_for_elapsed_time() -> None:
    before = [(second, second * 3, 150) for second in range(301)]
    after = [(second + 120, second * 3, 150) for second in range(300, 601)]

    [run] = parse_gpx(make_gpx(before + after))

    assert run.moving_time_s == 600
    assert run.elapsed_time_s == 720


def test_gpx_short_pause_between_segments() -> None:
    before = [(second, second * 3, 150) for second in range(301)]
    after = [(second + 6, second * 3, 150) for second in range(300, 601)]

    [run] = parse_gpx(make_gpx(before + after, new_segment_at=301))

    assert (run.moving_time_s, run.elapsed_time_s) == (600, 606)


def test_gpx_without_heart_rate() -> None:
    [run] = parse_gpx(make_gpx([(second, second * 3, None) for second in range(61)]))

    assert run.avg_hr is None


@pytest.mark.parametrize(("sport", "expected"), [(None, "unknown")])
def test_gpx_sport(sport: str | None, expected: str) -> None:
    [activity] = parse_gpx(make_gpx(sport=sport))

    assert activity.sport == expected


def test_gpx_route_without_times_is_rejected() -> None:
    with pytest.raises(ImportFileError, match="geplante Strecke"):
        parse_gpx(make_gpx(with_time=False))


def test_gpx_over_several_days_is_rejected() -> None:
    with pytest.raises(ImportFileError, match="länger als 24 Stunden"):
        parse_gpx(make_gpx([(0, 0, None), (10, 30, None), (90_000, 60, None)]))


@pytest.mark.parametrize(
    "point",
    ['lat="nan" lon="9"', 'lat="abc" lon="9"', 'lon="9"'],
)
def test_gpx_ignores_invalid_points(point: str) -> None:
    broken = f"<trkpt {point}><time>2026-10-01T08:05:00Z</time></trkpt></trkseg>"
    content = make_gpx().replace(b"</trkseg>", broken.encode())

    [run] = parse_gpx(content)

    assert run.distance_m == pytest.approx(1800, rel=0.001)


@pytest.mark.parametrize(
    "time",
    [
        "2026-10-01T08:00:00Z",
        "2026-10-01T08:00:00.0000000Z",
        "2026-10-01T10:00:00+02:00",
        "2026-10-01T10:00:00+0200",
        "2026-10-01T08:00:00",
    ],
)
def test_time_formats_of_different_apps(time: str) -> None:
    content = make_gpx().replace(b"<time>2026-10-01T08:00:00Z</time>", f"<time>{time}</time>".encode())

    assert parse_gpx(content)[0].start_time == START


# --- TCX ---


def test_tcx_run_sums_laps() -> None:
    [run] = parse_tcx(make_tcx())

    assert run.sport == "running"
    assert run.start_time == START
    assert run.distance_m == 3000
    assert (run.moving_time_s, run.elapsed_time_s) == (800, 900)
    # Nach Rundendauer gewichtet: (600 * 140 + 200 * 180) / 800
    assert run.avg_hr == 150
    assert not run.distance_estimated


def test_tcx_without_heart_rate() -> None:
    [run] = parse_tcx(make_tcx([(600, 2000, None)]))

    assert run.avg_hr is None


def test_tcx_without_distance_uses_gps_points() -> None:
    [run] = parse_tcx(make_tcx([(900, 0, 150)], with_position=True))

    assert run.distance_m == pytest.approx(2700, rel=0.001)
    assert run.distance_estimated


def test_tcx_other_sport() -> None:
    [activity] = parse_tcx(make_tcx(sport="Biking"))

    assert (activity.sport, activity.sport_label) == ("other", "Radfahren")


# --- Fehlerhafte XML-Dateien ---


@pytest.mark.parametrize("parse", [parse_gpx, parse_tcx])
@pytest.mark.parametrize(
    "content",
    [
        pytest.param(b"", id="leer"),
        pytest.param(b"kein XML", id="text"),
        pytest.param(
            b'<!DOCTYPE g [<!ENTITY a "b"><!ENTITY c "&a;&a;">]><gpx>&c;</gpx>', id="Entities"
        ),
        pytest.param(bytes(range(256)), id="binär"),
    ],
)
def test_damaged_xml_is_rejected(parse, content: bytes) -> None:
    with pytest.raises(ImportFileError):
        parse(content)


# --- Messpunkte, Runden und Pausen ---


def test_fit_details() -> None:
    content = make_fit(
        record_hrs=(140, 0xFF, 160), laps=[(0, 300, 1000, 145), (400, 240, 1000, 170)],
        pauses=[(300, 400)], with_position=True,
    )

    details = parse_fit(content)[0].details

    assert details is not None
    assert [point.time_s for point in details.points] == [0, 1, 2]
    assert [point.hr for point in details.points] == [140, None, 160]
    assert details.points[1].lat == pytest.approx(47 + 3 / 111_195, abs=1e-6)
    assert details.points[1].lon == pytest.approx(9, abs=1e-6)
    assert details.points[1].altitude_m == pytest.approx(400)
    assert details.points[1].distance_m == pytest.approx(3)
    assert [(lap.start_s, lap.moving_time_s, lap.distance_m, lap.avg_hr) for lap in details.laps] == [
        (0, 300, 1000, 145),
        (400, 240, 1000, 170),
    ]
    assert details.pauses == [(300, 400)]


def test_fit_without_gps_keeps_heart_rate() -> None:
    """Zum Beispiel ein Lauf auf dem Laufband."""
    details = parse_fit(make_fit(record_hrs=(140, 150)))[0].details

    assert details is not None
    assert [(point.lat, point.lon, point.hr) for point in details.points] == [
        (None, None, 140),
        (None, None, 150),
    ]


def test_fit_stop_at_the_end_is_not_a_pause() -> None:
    details = parse_fit(make_fit(record_hrs=(140,), pauses=[(3000, None)]))[0].details

    assert details is not None
    assert details.pauses == []


def test_fit_sessions_only_get_their_own_points() -> None:
    first, second = parse_fit(make_fit(record_hrs=(140, 150), sessions=2))

    assert first.details is not None and len(first.details.points) == 2
    assert second.details is None


def test_fit_sessions_only_get_their_own_laps() -> None:
    day = 24 * 3600
    content = make_fit(laps=[(0, 300, 1000, 140), (day, 310, 1000, 150)], sessions=2)

    first, second = parse_fit(content)

    assert first.details is not None and second.details is not None
    assert [(lap.start_s, lap.moving_time_s) for lap in first.details.laps] == [(0, 300)]
    assert [(lap.start_s, lap.moving_time_s) for lap in second.details.laps] == [(0, 310)]


def test_details_as_json() -> None:
    details = ActivityDetails(
        points=[
            SamplePoint(0, 47.12345678, 9.98765432, 140.4, 400.04, 0),
            SamplePoint(1.04, None, None, None, None, None),
        ],
        laps=[Lap(0, 300.06, 1000.04, 145.4), Lap(400, 240, 1000)],
        pauses=[(300.06, 400)],
    )

    assert details.to_json() == {
        "time_s": [0, 1.0],
        "lat": [47.123457, None],
        "lon": [9.987654, None],
        "hr": [140, None],
        "altitude_m": [400.0, None],
        "distance_m": [0, None],
        "cadence_spm": [None, None],
        "laps": [
            {"start_s": 0, "moving_time_s": 300.1, "distance_m": 1000.0, "avg_hr": 145},
            {"start_s": 400, "moving_time_s": 240, "distance_m": 1000, "avg_hr": None},
        ],
        "pauses": [[300.1, 400]],
        "ascent_m": None,
        "descent_m": None,
        "avg_cadence_spm": None,
    }


def test_gpx_details() -> None:
    points = [(0, 0, 140), (5, 15, 150), (125, 15, None), (130, 30, 160), (135, 45, 160)]

    details = parse_gpx(make_gpx(points))[0].details

    assert details is not None
    assert [point.time_s for point in details.points] == [0, 5, 125, 130, 135]
    assert [point.hr for point in details.points] == [140, 150, None, 160, 160]
    assert [point.distance_m for point in details.points] == pytest.approx(
        [0, 15, 15, 30, 45], abs=0.1
    )
    assert details.points[0].altitude_m == 400
    assert details.pauses == [(5, 125)]
    assert details.laps == []


def test_gpx_pauses_match_difference_of_both_times() -> None:
    samples = [(second, second * 3, 150) for second in range(301)]
    samples += [(300 + second, 900, 150) for second in range(1, 121)]
    samples += [(500 + second, 900 + second * 3, 150) for second in range(301)]

    [run] = parse_gpx(make_gpx(samples))

    assert run.details is not None and run.elapsed_time_s and run.moving_time_s
    paused = sum(end - begin for begin, end in run.details.pauses)
    assert paused == pytest.approx(run.elapsed_time_s - run.moving_time_s)
    assert len(run.details.pauses) == 1


def test_tcx_details() -> None:
    details = parse_tcx(make_tcx([(900, 2700, 150)], with_position=True))[0].details

    assert details is not None
    assert [point.time_s for point in details.points[:3]] == [0, 5, 10]
    assert details.points[1].lat == pytest.approx(47 + 15 / 111_195, abs=1e-6)
    assert details.points[1].hr == 150
    assert details.points[1].distance_m == 15
    assert details.points[1].altitude_m == 400
    assert [(lap.start_s, lap.moving_time_s, lap.distance_m, lap.avg_hr) for lap in details.laps] == [
        (0, 900, 2700, 150)
    ]
    assert details.pauses == []


def test_tcx_gap_is_a_pause() -> None:
    assert pauses_from_gaps([0, 1, 2, 62, 63]) == [(2, 62)]
    assert pauses_from_gaps([0, 30, 60, 90]) == []
    assert pauses_from_gaps([]) == pauses_from_gaps([5]) == []


# --- Pausen und Distanz aus GPS-Punkten ---


def _points(samples: list[tuple[float, float]]) -> list[TrackPoint]:
    return [
        TrackPoint(START + timedelta(seconds=second), 47 + meters / 111_195, 9)
        for second, meters in samples
    ]


def test_standing_still_with_running_watch_is_a_pause() -> None:
    """Zwei Minuten an der Ampel, GPS schwankt dabei um 1,5 m."""
    samples = [(second, second * 3.0) for second in range(301)]
    samples += [(300 + s, 900 + 1.5 * math.sin(s)) for s in range(1, 121)]
    samples += [(420 + s, 900 + s * 3.0) for s in range(1, 301)]

    summary = summarize_track(_points(samples))

    assert summary is not None
    assert summary.elapsed_time_s == 720
    assert summary.moving_time_s == pytest.approx(600, abs=15)
    assert summary.distance_m == pytest.approx(1800, rel=0.02)


def test_slow_walking_is_not_a_pause() -> None:
    summary = summarize_track(_points([(second, second * 1.0) for second in range(301)]))

    assert summary is not None
    assert summary.moving_time_s == 300


def test_sparse_recording_is_not_mistaken_for_pauses() -> None:
    """Manche Apps zeichnen nur alle 30 Sekunden einen Punkt auf."""
    summary = summarize_track(_points([(second, second * 3) for second in range(0, 1801, 30)]))

    assert summary is not None
    assert summary.moving_time_s == 1800


def test_duplicate_and_backward_timestamps_are_ignored() -> None:
    summary = summarize_track(_points([(0, 0), (5, 15), (5, 400), (3, 9), (10, 30)]))

    assert summary is not None
    assert summary.distance_m == pytest.approx(30, rel=0.01)


@pytest.mark.parametrize("samples", [[(0, 0), (0, 10)]])
def test_too_few_points(samples: list[tuple[float, float]]) -> None:
    assert summarize_track(_points(samples)) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("running", "running"),
        ("9", "running"),
        ("Laufen", "running"),
        ("cycling", "other"),
        (99, "other"),
        (None, "unknown"),
    ],
)
def test_sport_names_of_different_apps(raw: object, expected: str) -> None:
    assert classify_sport(raw)[0] == expected


# --- Kadenz und Höhenmeter der Uhr ---


def test_fit_cadence_counts_both_feet() -> None:
    # 85 Doppelschritte und 64/128 = 85,5 pro Fuß
    details = parse_fit(make_fit(record_hrs=(140, 150), cadence=(85, 64)))[0].details

    assert details is not None
    assert [point.cadence_spm for point in details.points] == [171, 171]


def test_fit_standing_has_no_cadence() -> None:
    details = parse_fit(make_fit(record_hrs=(140,), cadence=(0, 0)))[0].details

    assert details is not None
    assert details.points[0].cadence_spm is None


def test_fit_ascent_from_the_watch() -> None:
    details = parse_fit(make_fit(record_hrs=(140,), ascent_m=(12, 0)))[0].details

    assert details is not None
    # 0 m bergab ist ein Messwert, kein fehlender Wert.
    assert (details.ascent_m, details.descent_m) == (12, 0)


def test_fit_without_ascent() -> None:
    details = parse_fit(make_fit(record_hrs=(140,)))[0].details

    assert details is not None
    assert (details.ascent_m, details.descent_m) == (None, None)


def test_gpx_cadence() -> None:
    content = make_gpx([(0, 0, 150), (5, 15, 150)]).replace(
        b"<ns3:hr>150</ns3:hr>", b"<ns3:hr>150</ns3:hr><ns3:cad>84</ns3:cad>"
    )

    details = parse_gpx(content)[0].details

    assert details is not None
    assert [point.cadence_spm for point in details.points] == [168, 168]


def test_tcx_cadence() -> None:
    extension = (
        b"<Extensions><TPX xmlns=\"http://www.garmin.com/xmlschemas/ActivityExtension/v2\">"
        b"<RunCadence>80</RunCadence></TPX></Extensions></Trackpoint>"
    )
    content = make_tcx(with_position=True).replace(b"</Trackpoint>", extension)

    details = parse_tcx(content)[0].details

    assert details is not None
    assert {point.cadence_spm for point in details.points} == {160}


@pytest.mark.parametrize("sport", ["running", None])
def test_fit_average_cadence_from_the_watch(sport: str | None) -> None:
    # 85 + 1/128 Doppelschritte
    content = make_fit(sport=sport, record_hrs=(140,), avg_cadence=(85, 1))

    details = parse_fit(content)[0].details

    assert details is not None
    assert details.avg_cadence_spm == pytest.approx(170.016, abs=0.001)
