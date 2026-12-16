"""Import über die API: Status pro Datei, Duplikate, Archive (US-02, US-03)."""

import gzip
import io
import zipfile
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from activity_files import START, make_fit, make_gpx, make_tcx
from app.activity_import import archive, service
from app.activity_import.xml_formats import parse_gpx
from app.main import create_app
from app.models import Activity, ActivityDetailsRecord
from app.routers import activities as activities_router


@pytest.fixture
def app(tmp_path: Path) -> FastAPI:
    return create_app(tmp_path / "test.db")


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def upload(client: TestClient, filename: str, content: bytes) -> list[dict]:
    response = client.post(
        "/api/activities/import",
        params={"filename": filename},
        content=content,
        headers={"Content-Type": "application/octet-stream"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def upload_one(client: TestClient, filename: str, content: bytes) -> dict:
    results = upload(client, filename, content)
    assert len(results) == 1
    return results[0]


def stored(app: FastAPI) -> list[Activity]:
    with Session(app.state.engine) as session:
        return list(session.scalars(select(Activity).order_by(Activity.start_time)))


def make_zip(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as file:
        for name, content in files.items():
            file.writestr(name, content)
    return buffer.getvalue()


def test_all_fields_are_stored(app: FastAPI, client: TestClient) -> None:
    result = upload_one(client, "lauf.fit", make_fit())

    assert result["status"] == "imported"
    [run] = stored(app)
    assert run.start_time == START
    assert run.distance_m == 10_000
    assert (run.moving_time_s, run.elapsed_time_s) == (3000, 3120)
    assert run.avg_pace_s_per_km == 300
    assert run.avg_hr == 150


@pytest.mark.parametrize(
    ("filename", "content", "status", "message"),
    [
        ("a.fit", make_fit(), "imported", "Lauf erkannt"),
        ("a.gpx", make_gpx(), "imported_with_note", "Distanz aus GPS-Punkten geschätzt"),
        ("a.gpx", make_gpx(sport=None), "imported_with_note", "Sportart nicht angegeben"),
        ("a.fit", make_fit(avg_hr=None), "imported_with_note", "Keine Herzfrequenz"),
        ("a.fit", make_fit(sport="cycling"), "skipped", "Keine Laufaktivität (Radfahren)"),
        ("a.fit", b"kaputt", "error", "beschädigt oder keine gültige FIT-Datei"),
        ("a.pdf", b"%PDF", "error", "Dateiformat wird nicht unterstützt"),
    ],
)
def test_status_per_file(
    app: FastAPI, client: TestClient, filename: str, content: bytes, status: str, message: str
) -> None:
    result = upload_one(client, filename, content)

    assert result["filename"] == filename
    assert result["status"] == status
    assert message in result["message"]
    assert len(stored(app)) == (1 if status.startswith("imported") else 0)


def test_same_file_twice_is_skipped(app: FastAPI, client: TestClient) -> None:
    upload(client, "a.fit", make_fit())

    result = upload_one(client, "kopie.fit", make_fit())

    assert (result["status"], result["message"]) == ("skipped", "Bereits importiert")
    assert len(stored(app)) == 1


@pytest.mark.parametrize(
    ("offset_s", "status"),
    [(5, "skipped")],
)
def test_duplicate_tolerance(client: TestClient, offset_s: int, status: str) -> None:
    upload(client, "a.fit", make_fit())

    other = make_tcx(start=START + timedelta(seconds=offset_s))

    assert upload_one(client, "a.tcx", other)["status"] == status


def test_broken_file_does_not_stop_the_others(app: FastAPI, client: TestClient) -> None:
    content = make_zip(
        {
            "1.fit": make_fit(start=START),
            "2.fit": b"kaputt",
            "3.gpx": make_gpx(start=START + timedelta(days=1)),
            "4.fit": make_fit(start=START + timedelta(days=2), sport="cycling"),
            "5.fit": make_fit(start=START),
        }
    )

    results = upload(client, "export.zip", content)

    assert [result["status"] for result in results] == [
        "imported",
        "error",
        "imported_with_note",
        "skipped",
        "skipped",
    ]
    assert len(stored(app)) == 2


def test_unexpected_error_gives_friendly_message(
    app: FastAPI, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def crash(content: bytes) -> list:
        raise RuntimeError("geheime interne Details")

    monkeypatch.setitem(service._PARSERS, ".fit", crash)

    result = upload_one(client, "a.fit", make_fit())

    assert result["status"] == "error"
    assert result["message"] == "Die Datei konnte nicht verarbeitet werden."
    monkeypatch.undo()
    assert upload_one(client, "a.fit", make_fit())["status"] == "imported"


def test_file_with_several_runs(app: FastAPI, client: TestClient) -> None:
    result = upload_one(client, "a.fit", make_fit(sessions=2))

    assert result["status"] == "imported_with_note"
    assert "2 von 2 Aktivitäten" in result["message"]
    assert len(stored(app)) == 2


# --- Archive ---


def test_gzip(client: TestClient) -> None:
    result = upload_one(client, "a.fit.gz", gzip.compress(make_fit()))

    assert (result["filename"], result["status"]) == ("a.fit", "imported")


def test_zip_with_gzip_and_unrelated_files(client: TestClient) -> None:
    content = make_zip(
        {
            "profile.csv": b"x",
            "activities/1.fit.gz": gzip.compress(make_fit()),
            "__MACOSX/activities/._1.fit": b"x",
        }
    )

    [result] = upload(client, "strava.zip", content)

    assert (result["filename"], result["status"]) == ("strava.zip › 1.fit", "imported")


@pytest.mark.parametrize(
    ("filename", "content", "message"),
    [
        ("a.zip", b"kein zip", "ZIP-Datei ist beschädigt"),
        ("a.zip", make_zip({"a.txt": b"x"}), "keine FIT-, GPX- oder TCX-Dateien"),
        ("a.fit.gz", b"", "beschädigt"),
    ],
)
def test_damaged_archives(client: TestClient, filename: str, content: bytes, message: str) -> None:
    result = upload_one(client, filename, content)

    assert result["status"] == "error"
    assert message in result["message"]


def test_too_many_files_in_archive(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(archive, "MAX_FILES_PER_ARCHIVE", 1)

    result = upload_one(client, "a.zip", make_zip({"1.fit": b"", "2.fit": b""}))

    assert result["status"] == "error"
    assert "höchstens 1" in result["message"]


@pytest.mark.parametrize(
    ("filename", "content"),
    [
        ("a.zip", make_zip({"a.fit": bytes(2000)})),
    ],
)
def test_unpacked_size_is_limited(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, filename: str, content: bytes
) -> None:
    monkeypatch.setattr(archive, "MAX_FILE_BYTES", 1000)

    assert "zu groß" in upload_one(client, filename, content)["message"]


# --- Upload ---


def test_upload_size_is_limited(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(activities_router, "MAX_UPLOAD_BYTES", 10)

    response = client.post(
        "/api/activities/import?filename=a.fit",
        content=b"x" * 11,
        headers={"Content-Type": "application/octet-stream"},
    )

    assert response.status_code == 413


@pytest.mark.parametrize("content_type", ["text/plain"])
def test_other_content_types_are_rejected(client: TestClient, content_type: str) -> None:
    response = client.post(
        "/api/activities/import?filename=a.fit",
        content=make_fit(),
        headers={"Content-Type": content_type},
    )

    assert response.status_code == 415


def test_uploaded_file_is_not_kept(tmp_path: Path, client: TestClient) -> None:
    upload(client, "a.fit", make_fit())
    upload(client, "a.zip", make_zip({"b.gpx": make_gpx(start=START + timedelta(days=1))}))

    assert [path.name for path in tmp_path.rglob("*") if path.is_file()] == ["test.db"]
    assert b".FIT" not in (tmp_path / "test.db").read_bytes()


def test_activity_list(client: TestClient) -> None:
    assert client.get("/api/activities").json() == []

    older = upload_one(client, "b.fit", make_fit(start=START, avg_hr=None))
    newer = upload_one(client, "a.fit", make_fit(start=START + timedelta(days=1)))

    runs = client.get("/api/activities").json()
    assert [run["id"] for run in runs] == newer["activity_ids"] + older["activity_ids"]
    assert runs[1] == {
        "id": older["activity_ids"][0],
        "source_filename": "b.fit",
        "title": None,
        "route": None,
        "start_time": "2026-10-01T08:00:00Z",
        "distance_m": 10_000,
        "distance_estimated": False,
        "moving_time_s": 3000,
        "elapsed_time_s": 3120,
        "avg_pace_s_per_km": 300,
        "avg_hr": None,
        "elevation_gain_m": None,
        "session_id": None,
    }


def test_runs_close_together_form_one_session(client: TestClient) -> None:
    """Getrennt aufgezeichnetes Ein- und Auslaufen (US-32)."""
    warm_up = upload_one(client, "a.fit", make_fit(timer_s=600, elapsed_s=600))
    main = upload_one(client, "b.fit", make_fit(start=START + timedelta(minutes=15)))
    evening = upload_one(client, "c.fit", make_fit(start=START + timedelta(hours=10)))
    [warm_up_id], [main_id], [evening_id] = (
        result["activity_ids"] for result in (warm_up, main, evening)
    )

    listed = {run["id"]: run["session_id"] for run in client.get("/api/activities").json()}
    detail = client.get(f"/api/activities/{warm_up_id}").json()

    assert listed == {warm_up_id: main_id, main_id: main_id, evening_id: None}
    assert [part["id"] for part in detail["session_parts"]] == [warm_up_id, main_id]
    assert client.get(f"/api/activities/{evening_id}").json()["session_parts"] == []


def test_result_names_the_stored_runs(app: FastAPI, client: TestClient) -> None:
    first = upload_one(client, "a.fit", make_fit())
    again = upload_one(client, "a.fit", make_fit())
    two = upload_one(client, "b.fit", make_fit(start=START + timedelta(days=1), sessions=2))
    skipped = upload_one(client, "c.fit", make_fit(sport="cycling"))

    ids = [run.id for run in stored(app)]
    assert first["activity_ids"] == again["activity_ids"] == ids[:1]
    assert two["activity_ids"] == ids[1:]
    assert skipped["activity_ids"] == []


# --- Messpunkte, Runden und Pausen ---


def details(app: FastAPI) -> list[dict]:
    with Session(app.state.engine) as session:
        return [record.data for record in session.scalars(select(ActivityDetailsRecord))]


@pytest.mark.parametrize(
    ("filename", "content"),
    [
        ("a.tcx", make_tcx(with_position=True)),
    ],
)
def test_details_are_stored(
    app: FastAPI, client: TestClient, filename: str, content: bytes
) -> None:
    upload(client, filename, content)

    [data] = details(app)
    columns = ("time_s", "lat", "lon", "hr", "altitude_m", "distance_m")
    assert len({len(data[column]) for column in columns}) == 1
    assert len(data["time_s"]) >= 3


def test_run_without_points_has_no_details(app: FastAPI, client: TestClient) -> None:
    assert upload_one(client, "a.fit", make_fit())["status"] == "imported"
    assert details(app) == []


def test_missing_details_are_added_on_reimport(app: FastAPI, client: TestClient) -> None:
    """Betrifft Läufe, die vor dieser Funktion importiert wurden."""
    upload(client, "a.gpx", make_gpx())
    with Session(app.state.engine) as session:
        session.execute(delete(ActivityDetailsRecord))
        session.commit()

    result = upload_one(client, "a.gpx", make_gpx())

    assert result["status"] == "skipped"
    assert result["message"] == "Bereits importiert · Messpunkte ergänzt"
    assert len(details(app)) == len(stored(app)) == 1
    assert upload_one(client, "a.gpx", make_gpx())["message"] == "Bereits importiert"



def test_new_values_are_added_on_reimport(app: FastAPI, client: TestClient) -> None:
    """Läufe, die vor der Kadenz importiert wurden, bekommen sie beim erneuten Import."""
    content = make_fit(record_hrs=(140, 150), cadence=(85, 0), ascent_m=(12, 10))
    upload(client, "a.fit", content)
    with Session(app.state.engine) as session:
        record = session.scalars(select(ActivityDetailsRecord)).one()
        old = dict(record.data)
        for key in ("cadence_spm", "ascent_m", "descent_m"):
            del old[key]
        record.data = old
        session.commit()

    result = upload_one(client, "a.fit", content)

    assert result["message"] == "Bereits importiert · Messpunkte ergänzt"
    [data] = details(app)
    assert (data["cadence_spm"], data["ascent_m"]) == ([170, 170], 12)


def test_reimport_without_new_values_keeps_details(app: FastAPI, client: TestClient) -> None:
    """Eine GPX-Datei ohne Kadenz ergänzt nichts, auch wenn der Schlüssel fehlt."""
    upload(client, "a.gpx", make_gpx())
    with Session(app.state.engine) as session:
        record = session.scalars(select(ActivityDetailsRecord)).one()
        record.data = {key: value for key, value in record.data.items() if key != "cadence_spm"}
        session.commit()

    assert upload_one(client, "a.gpx", make_gpx())["message"] == "Bereits importiert"


def test_filename_is_stored(client: TestClient) -> None:
    upload(client, "a.fit.gz", gzip.compress(make_fit()))
    upload(client, "b.zip", make_zip({"x/c.fit": make_fit(start=START + timedelta(days=1))}))

    names = [run["source_filename"] for run in client.get("/api/activities").json()]
    assert names == ["b.zip › c.fit", "a.fit"]


def test_filename_of_first_import_is_kept(client: TestClient) -> None:
    upload(client, "original.fit", make_fit())
    upload(client, "kopie.fit", make_fit())

    [run] = client.get("/api/activities").json()
    assert run["source_filename"] == "original.fit"


def test_missing_column_is_added_to_existing_database(tmp_path: Path) -> None:
    """Datenbank aus der Zeit vor source_filename: Läufe bleiben, der Name wird ergänzt."""
    app = create_app(tmp_path / "old.db")
    with TestClient(app) as client:
        upload(client, "a.fit", make_fit())
        [before] = client.get("/api/activities").json()
        with app.state.engine.begin() as connection:
            connection.execute(text("ALTER TABLE activity DROP COLUMN source_filename"))

    for _ in range(2):  # Der zweite Start darf nicht an der vorhandenen Spalte scheitern.
        with TestClient(create_app(tmp_path / "old.db")) as client:
            [after] = client.get("/api/activities").json()
            assert after == {**before, "source_filename": None}

    with TestClient(create_app(tmp_path / "old.db")) as client:
        assert upload_one(client, "neu.fit", make_fit())["status"] == "skipped"
        assert client.get("/api/activities").json() == [{**before, "source_filename": "neu.fit"}]


def test_existing_details_are_not_replaced(app: FastAPI, client: TestClient) -> None:
    upload(client, "a.gpx", make_gpx())
    before = details(app)

    upload(client, "a.tcx", make_tcx(with_position=True))

    assert details(app) == before


def test_database_from_before_details_is_extended(tmp_path: Path) -> None:
    """Neue Tabellen kommen beim Start dazu, vorhandene Läufe bleiben erhalten."""
    app = create_app(tmp_path / "old.db")
    with TestClient(app) as client:
        upload(client, "a.gpx", make_gpx())
        with app.state.engine.begin() as connection:
            connection.execute(text("DROP TABLE activity_details"))

    with TestClient(create_app(tmp_path / "old.db")) as client:
        assert len(client.get("/api/activities").json()) == 1
        assert "ergänzt" in upload_one(client, "a.gpx", make_gpx())["message"]


def test_details_survive_storage_unchanged(app: FastAPI, client: TestClient) -> None:
    content = make_gpx([(0, 0, 140), (5, 15, None), (10, 30, 150)])
    upload(client, "a.gpx", content)

    [run] = parse_gpx(content)
    assert run.details is not None
    assert details(app) == [run.details.to_json()]


def test_profile_and_activities_survive_restart(tmp_path: Path) -> None:
    db_path = tmp_path / "restart.db"
    with TestClient(create_app(db_path)) as client:
        upload(client, "a.fit", make_fit())

    with TestClient(create_app(db_path)) as restarted:
        assert len(restarted.get("/api/activities").json()) == 1
        assert upload_one(restarted, "a.fit", make_fit())["status"] == "skipped"
