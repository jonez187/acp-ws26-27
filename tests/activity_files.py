"""Hilfsfunktionen, die kleine Aktivitätsdateien für die Tests erzeugen."""

import struct
from datetime import datetime, timedelta, timezone

from fitdecode.utils import compute_crc

START = datetime(2026, 10, 1, 8, 0, tzinfo=timezone.utc)
_FIT_EPOCH = datetime(1989, 12, 31, tzinfo=timezone.utc)
_METERS_PER_DEGREE = 111_195

_FIT_SPORTS = {"generic": 0, "running": 1, "cycling": 2}


def _fit_message(
    local: int, number: int, fields: list[tuple[int, int, str, int | tuple[int, ...]]]
) -> bytes:
    """Definition und Daten einer FIT-Nachricht. Feld: (Nummer, Basistyp, Format, Wert)."""
    definition = struct.pack("<BBBHB", 0x40 | local, 0, 0, number, len(fields))
    data = struct.pack("<B", local)
    for field, base_type, fmt, value in fields:
        definition += struct.pack("<BBB", field, struct.calcsize("<" + fmt), base_type)
        data += struct.pack("<" + fmt, *(value if isinstance(value, tuple) else (value,)))
    return definition + data


def make_fit(
    sport: str | None = "running",
    start: datetime = START,
    distance_m: float | None = 10_000,
    timer_s: float = 3000,
    elapsed_s: float = 3120,
    avg_hr: int | None = 150,
    record_hrs: tuple[int, ...] = (),
    sessions: int = 1,
    file_type: int = 4,
    laps: list[tuple[int, float, float, int]] | None = None,
    pauses: list[tuple[int, int | None]] | None = None,
    with_position: bool = False,
    workout_name: str | None = None,
    cadence: tuple[int, int] | None = None,
    ascent_m: tuple[int, int] | None = None,
    avg_cadence: tuple[int, int] | None = None,
    watch_zones: tuple[int, int, int, int, int, int] | None = None,
) -> bytes:
    """Minimale FIT-Datei. Mehrere Sessions beginnen jeweils einen Tag später.

    Runde: (Beginn, Sekunden, Meter, Herzfrequenz). Pause: (Beginn, Ende oder None).
    cadence: (Doppelschritte, Bruchteil in 1/128) je Punkt, avg_cadence ebenso für die
    Session. ascent_m: (bergauf, bergab). watch_zones: Pulszonen der Uhr wie bei Garmin.
    """
    first = int((start - _FIT_EPOCH).total_seconds())
    body = _fit_message(0, 0, [(0, 0x00, "B", file_type)])
    if workout_name is not None:
        text = workout_name.encode() + b"\0"
        body += _fit_message(5, 26, [(8, 0x07, f"{len(text)}s", text)])
    for index, hr in enumerate(record_hrs):
        fields = [(253, 0x86, "I", first + index), (3, 0x02, "B", hr)]
        if cadence is not None:
            fields += [(4, 0x02, "B", cadence[0]), (53, 0x02, "B", cadence[1])]
        if with_position:
            lat = 47 + index * 3 / _METERS_PER_DEGREE
            fields += [
                (0, 0x85, "i", round(lat * 2**31 / 180)),
                (1, 0x85, "i", round(9 * 2**31 / 180)),
                (2, 0x84, "H", (400 + 500) * 5),
                (5, 0x86, "I", index * 3 * 100),
            ]
        body += _fit_message(1, 20, fields)
    for begin, end in pauses or []:
        # Ereignis 0 = Uhr, Typ 4 = angehalten, Typ 0 = gestartet
        for second, kind in ((begin, 4), (end, 0)):
            if second is not None:
                event = [(253, 0x86, "I", first + second), (0, 0, "B", 0), (1, 0, "B", kind)]
                body += _fit_message(3, 21, event)
    for begin, seconds, meters, hr in laps or []:
        lap = [(2, 0x86, "I", first + begin), (8, 0x86, "I", round(seconds * 1000))]
        lap += [(9, 0x86, "I", round(meters * 100)), (15, 0x02, "B", hr)]
        body += _fit_message(4, 19, lap)
    for index in range(sessions):
        time = int((start + timedelta(days=index) - _FIT_EPOCH).total_seconds())
        fields = [
            (2, 0x86, "I", time),
            (7, 0x86, "I", round(elapsed_s * 1000)),
            (8, 0x86, "I", round(timer_s * 1000)),
            # 0xFF.. ist in FIT der Wert für "nicht vorhanden".
            (9, 0x86, "I", 0xFFFFFFFF if distance_m is None else round(distance_m * 100)),
            (16, 0x02, "B", 0xFF if avg_hr is None else avg_hr),
        ]
        if sport is not None:
            fields.append((5, 0x00, "B", _FIT_SPORTS[sport]))
        if ascent_m is not None:
            fields += [(22, 0x84, "H", ascent_m[0]), (23, 0x84, "H", ascent_m[1])]
        if avg_cadence is not None:
            fields += [(18, 0x02, "B", avg_cadence[0]), (92, 0x02, "B", avg_cadence[1])]
        body += _fit_message(2, 18, fields)
    if watch_zones is not None:
        zones = [(6, 0x02, "6B", watch_zones), (11, 0x02, "B", watch_zones[-1])]
        body += _fit_message(6, 216, zones)

    header = struct.pack("<BBHI4s", 14, 0x20, 2132, len(body), b".FIT")
    header += struct.pack("<H", compute_crc(header))
    return header + body + struct.pack("<H", compute_crc(header + body))


def iso(time: datetime) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ")


def make_gpx(
    points: list[tuple[float, float, int | None]] | None = None,
    sport: str | None = "running",
    start: datetime = START,
    with_time: bool = True,
    new_segment_at: int | None = None,
    name: str | None = None,
) -> bytes:
    """GPX-Track nach Norden. Punkt: (Sekunde, Meter seit Start, Herzfrequenz)."""
    if points is None:
        points = [(second, second * 3, 150) for second in range(601)]
    xml = '<?xml version="1.0"?><gpx xmlns="http://www.topografix.com/GPX/1/1" version="1.1" '
    xml += 'xmlns:ns3="http://www.garmin.com/xmlschemas/TrackPointExtension/v1"><trk>'
    xml += f"<name>{name}</name>" if name is not None else ""
    xml += f"<type>{sport}</type><trkseg>" if sport is not None else "<trkseg>"
    for index, (second, meters, hr) in enumerate(points):
        if index == new_segment_at:
            xml += "</trkseg><trkseg>"
        xml += f'<trkpt lat="{47 + meters / _METERS_PER_DEGREE:.8f}" lon="9">'
        xml += "<ele>400</ele>"
        if with_time:
            xml += f"<time>{iso(start + timedelta(seconds=second))}</time>"
        if hr is not None:
            xml += "<extensions><ns3:TrackPointExtension>"
            xml += f"<ns3:hr>{hr}</ns3:hr></ns3:TrackPointExtension></extensions>"
        xml += "</trkpt>"
    return (xml + "</trkseg></trk></gpx>").encode()


def make_tcx(
    laps: list[tuple[float, float, int | None]] | None = None,
    sport: str = "Running",
    start: datetime = START,
    elapsed_s: float = 900,
    with_position: bool = False,
) -> bytes:
    """TCX-Aktivität. Runde: (Sekunden, Meter, durchschnittliche Herzfrequenz)."""
    laps = laps or [(600, 2000, 140), (200, 1000, 180)]
    xml = '<TrainingCenterDatabase xmlns="http://www.garmin.com/xmlschemas/'
    xml += f'TrainingCenterDatabase/v2"><Activities><Activity Sport="{sport}">'
    xml += f"<Id>{iso(start)}</Id>"
    for seconds, meters, hr in laps:
        xml += f'<Lap StartTime="{iso(start)}"><TotalTimeSeconds>{seconds}</TotalTimeSeconds>'
        xml += f"<DistanceMeters>{meters}</DistanceMeters>"
        if hr is not None:
            xml += f"<AverageHeartRateBpm><Value>{hr}</Value></AverageHeartRateBpm>"
        xml += "<Track>"
        for second in range(0, int(elapsed_s) + 1, 5):
            xml += f"<Trackpoint><Time>{iso(start + timedelta(seconds=second))}</Time>"
            if with_position:
                lat = 47 + second * 3 / _METERS_PER_DEGREE
                xml += f"<Position><LatitudeDegrees>{lat:.8f}</LatitudeDegrees>"
                xml += "<LongitudeDegrees>9</LongitudeDegrees></Position>"
                xml += f"<AltitudeMeters>400</AltitudeMeters><DistanceMeters>{second * 3}"
                xml += "</DistanceMeters><HeartRateBpm><Value>150</Value></HeartRateBpm>"
            xml += "</Trackpoint>"
        xml += "</Track></Lap>"
    xml += "</Activity></Activities></TrainingCenterDatabase>"
    return xml.encode()
