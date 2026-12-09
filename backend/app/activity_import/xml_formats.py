"""Parser für die XML-Formate GPX und TCX."""

import re
from collections.abc import Iterator
from datetime import datetime
from xml.etree.ElementTree import Element, ParseError

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring

from app.activity_import.details import ActivityDetails, Lap, SamplePoint
from app.activity_import.track import TrackPoint, TrackSummary, pauses_from_gaps, summarize_track
from app.activity_import.types import (
    ImportFileError,
    ParsedActivity,
    build_run,
    classify_sport,
    clean_name,
    finite,
    positive,
    to_utc,
)

_TIMESTAMP = re.compile(
    r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:[.,](\d+))?(Z|[+-]\d{2}:?\d{2})?"
)


def parse_gpx(content: bytes) -> list[ParsedActivity]:
    root = _read_xml(content, "gpx")
    tracks = list(_children(root, "trk"))
    if not tracks:
        raise ImportFileError("Die GPX-Datei enthält keine Aufzeichnung.")

    points: list[TrackPoint] = []
    for track in tracks:
        for segment in _children(track, "trkseg"):
            starts_segment = bool(points)
            for element in _children(segment, "trkpt"):
                point = _gpx_point(element, starts_segment)
                if point:
                    points.append(point)
                    starts_segment = False
    if not points:
        raise ImportFileError(
            "Die GPX-Datei enthält keine Zeitangaben. "
            "Vermutlich ist es eine geplante Strecke statt eines aufgezeichneten Laufs."
        )

    sport_names = [_text(track, "type") for track in tracks]
    sport, label = classify_sport(next((name for name in sport_names if name), None))
    if sport == "other":
        return [ParsedActivity(sport=sport, start_time=points[0].time, sport_label=label)]

    summary = summarize_track(points)
    if summary is None:
        raise ImportFileError("Die GPX-Datei enthält zu wenige Punkte.")
    return [
        build_run(
            sport=sport,
            start_time=points[0].time,
            distance_m=summary.distance_m,
            moving_time_s=summary.moving_time_s,
            elapsed_time_s=summary.elapsed_time_s,
            avg_hr=summary.avg_hr,
            distance_estimated=True,
            details=_gpx_details(summary),
            name=clean_name(next((name for track in tracks if (name := _text(track, "name"))), None)),
        )
    ]


def _gpx_details(summary: TrackSummary) -> ActivityDetails:
    return ActivityDetails(
        points=[
            SamplePoint(
                seconds,
                point.lat,
                point.lon,
                point.hr,
                point.altitude_m,
                distance,
                point.cadence_spm,
            )
            for point, seconds, distance in zip(
                summary.points, summary.seconds, summary.distances_m
            )
        ],
        pauses=summary.pauses,
    )


def parse_tcx(content: bytes) -> list[ParsedActivity]:
    root = _read_xml(content, "TrainingCenterDatabase")
    activities = [
        activity
        for container in _children(root, "Activities")
        for activity in _descendants(container, "Activity")
    ]
    if not activities:
        raise ImportFileError("Die TCX-Datei enthält keine Aktivität.")
    return [_parse_tcx_activity(activity) for activity in activities]


def _parse_tcx_activity(activity: Element) -> ParsedActivity:
    laps = list(_children(activity, "Lap"))
    lap_starts = [start for lap in laps if (start := _parse_time(lap.get("StartTime")))]
    start_time = _parse_time(_text(activity, "Id")) or next(iter(lap_starts), None)
    if start_time is None:
        raise ImportFileError("Die TCX-Datei enthält keine Startzeit.")

    sport, label = classify_sport(activity.get("Sport"))
    if sport == "other":
        return ParsedActivity(sport=sport, start_time=start_time, sport_label=label)

    lap_times = [positive(_text(lap, "TotalTimeSeconds")) or 0 for lap in laps]
    distance = sum(positive(_text(lap, "DistanceMeters")) or 0 for lap in laps)
    times = [
        time
        for element in _descendants(activity, "Trackpoint")
        if (time := _parse_time(_text(element, "Time")))
    ]
    elapsed = (max(times) - start_time).total_seconds() if times else sum(lap_times)
    avg_hr = _lap_average_heart_rate(laps, lap_times)

    # Die Punkte werden nur gebraucht, wenn die Zusammenfassung unvollständig ist.
    summary = None
    if not distance or not sum(lap_times) or avg_hr is None:
        summary = summarize_track(_tcx_points(laps))
    estimated = not distance and summary is not None
    return build_run(
        sport=sport,
        start_time=start_time,
        distance_m=summary.distance_m if estimated and summary else distance,
        moving_time_s=sum(lap_times) or (summary.moving_time_s if summary else None),
        elapsed_time_s=elapsed,
        avg_hr=avg_hr or _point_average_heart_rate(activity),
        distance_estimated=estimated,
        details=_tcx_details(activity, laps, lap_times, start_time),
    )


def _tcx_details(
    activity: Element, laps: list[Element], lap_times: list[float], start_time: datetime
) -> ActivityDetails:
    points: list[SamplePoint] = []
    for element in _descendants(activity, "Trackpoint"):
        time = _parse_time(_text(element, "Time"))
        seconds = (time - start_time).total_seconds() if time else -1
        if seconds < 0 or (points and seconds <= points[-1].time_s):
            continue
        heart_rate = next(_children(element, "HeartRateBpm"), None)
        lat, lon = _tcx_position(element) or (None, None)
        points.append(
            SamplePoint(
                time_s=seconds,
                lat=lat,
                lon=lon,
                hr=positive(_text(heart_rate, "Value")) if heart_rate is not None else None,
                altitude_m=finite(_text(element, "AltitudeMeters")),
                distance_m=finite(_text(element, "DistanceMeters")),
                cadence_spm=_cadence(element, "RunCadence"),
            )
        )
    return ActivityDetails(
        points=points,
        laps=[
            Lap(
                start_s=(start - start_time).total_seconds(),
                moving_time_s=lap_time,
                distance_m=positive(_text(lap, "DistanceMeters")) or 0,
                avg_hr=_lap_average_heart_rate([lap], [lap_time]),
            )
            for lap, lap_time in zip(laps, lap_times)
            if lap_time and (start := _parse_time(lap.get("StartTime")))
        ],
        pauses=pauses_from_gaps([point.time_s for point in points]),
    )


def _lap_average_heart_rate(laps: list[Element], lap_times: list[float]) -> float | None:
    """Nach Dauer gewichteter Mittelwert, damit kurze Runden nicht überbewertet werden."""
    weighted = total_time = 0.0
    for lap, lap_time in zip(laps, lap_times):
        element = next(_children(lap, "AverageHeartRateBpm"), None)
        heart_rate = positive(_text(element, "Value")) if element is not None else None
        if heart_rate and lap_time:
            weighted += heart_rate * lap_time
            total_time += lap_time
    return weighted / total_time if total_time else None


def _point_average_heart_rate(activity: Element) -> float | None:
    values = [
        heart_rate
        for element in _descendants(activity, "HeartRateBpm")
        if (heart_rate := positive(_text(element, "Value")))
    ]
    return sum(values) / len(values) if values else None


def _tcx_points(laps: list[Element]) -> list[TrackPoint]:
    points: list[TrackPoint] = []
    for lap in laps:
        for element in _descendants(lap, "Trackpoint"):
            time = _parse_time(_text(element, "Time"))
            coordinates = _tcx_position(element)
            if time and coordinates:
                points.append(TrackPoint(time, *coordinates))
    return points


def _tcx_position(trackpoint: Element) -> tuple[float, float] | None:
    position = next(_children(trackpoint, "Position"), None)
    if position is None:
        return None
    return _coordinates(_text(position, "LatitudeDegrees"), _text(position, "LongitudeDegrees"))


def _gpx_point(element: Element, starts_segment: bool) -> TrackPoint | None:
    time = _parse_time(_text(element, "time"))
    coordinates = _coordinates(element.get("lat"), element.get("lon"))
    if time is None or coordinates is None:
        return None
    heart_rate = next(_descendants(element, "hr"), None)
    return TrackPoint(
        time,
        *coordinates,
        hr=positive(heart_rate.text) if heart_rate is not None else None,
        altitude_m=finite(_text(element, "ele")),
        cadence_spm=_cadence(element, "cad"),
        starts_segment=starts_segment,
    )


def _cadence(element: Element, name: str) -> float | None:
    """Schritte pro Minute. Garmin und andere speichern in Erweiterungen nur einen Fuß."""
    value = next(_descendants(element, name), None)
    strides = positive(value.text) if value is not None else None
    return strides * 2 if strides is not None else None


def _coordinates(lat: str | None, lon: str | None) -> tuple[float, float] | None:
    try:
        latitude, longitude = float(lat or ""), float(lon or "")
    except ValueError:
        return None
    # Der Vergleich schlägt auch bei NaN fehl, solche Punkte werden also verworfen.
    if -90 <= latitude <= 90 and -180 <= longitude <= 180:
        return latitude, longitude
    return None


def _read_xml(content: bytes, expected_root: str) -> Element:
    format_name = "GPX" if expected_root == "gpx" else "TCX"
    try:
        # Manche Exporte beginnen mit Leerzeichen, was streng genommen kein XML ist.
        root = fromstring(content.lstrip(), forbid_dtd=True)
    except (ParseError, DefusedXmlException, ValueError, LookupError) as error:
        raise ImportFileError(
            f"Die Datei ist beschädigt oder keine gültige {format_name}-Datei."
        ) from error
    if _local_name(root) != expected_root:
        raise ImportFileError(f"Die Datei ist keine gültige {format_name}-Datei.")
    return root


def _parse_time(value: str | None) -> datetime | None:
    """Liest ISO-Zeitstempel, auch mit beliebig vielen Nachkommastellen."""
    match = _TIMESTAMP.fullmatch((value or "").strip())
    if not match:
        return None
    base, fraction, zone = match.groups()
    zone = "+00:00" if zone in (None, "Z") else zone
    if ":" not in zone:
        zone = f"{zone[:3]}:{zone[3:]}"
    try:
        return to_utc(datetime.fromisoformat(f"{base}.{(fraction or '0')[:6]:0<6}{zone}"))
    except (ValueError, OverflowError):
        return None


# Die Namensräume unterscheiden sich je nach App und Version. Verglichen wird
# deshalb nur der Name des Elements.


def _local_name(element: Element) -> str:
    return str(element.tag).rsplit("}", 1)[-1]


def _children(element: Element, name: str) -> Iterator[Element]:
    return (child for child in element if _local_name(child) == name)


def _descendants(element: Element, name: str) -> Iterator[Element]:
    return (child for child in element.iter() if _local_name(child) == name)


def _text(element: Element, name: str) -> str | None:
    child = next(_children(element, name), None)
    return child.text.strip() if child is not None and child.text else None
