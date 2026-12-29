"""ORM-Modelle (Tabellen der SQLite-Datenbank)."""

import json
import zlib
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import JSON, DateTime, Dialect, ForeignKey, LargeBinary
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

from app.database import Base

# Der MVP kennt genau eine lokale Person, daher gibt es nur diese eine Zeile.
PROFILE_ID = 1


class UtcDateTime(TypeDecorator[datetime]):
    """Zeitpunkt in UTC. SQLite kennt keine Zeitzonen, deshalb die Umwandlung."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return value.astimezone(timezone.utc).replace(tzinfo=None) if value else None

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return value.replace(tzinfo=timezone.utc) if value else None


class CompressedJson(TypeDecorator[dict[str, Any]]):
    """JSON, komprimiert gespeichert. Messpunkte brauchen so nur einen Bruchteil des Platzes."""

    impl = LargeBinary
    cache_ok = True

    def process_bind_param(self, value: dict[str, Any] | None, dialect: Dialect) -> bytes | None:
        if value is None:
            return None
        return zlib.compress(json.dumps(value, separators=(",", ":"), allow_nan=False).encode())

    def process_result_value(
        self, value: bytes | None, dialect: Dialect
    ) -> dict[str, Any] | None:
        return json.loads(zlib.decompress(value)) if value is not None else None


class Profile(Base):
    __tablename__ = "profile"

    id: Mapped[int] = mapped_column(primary_key=True)
    goal: Mapped[str]
    # Werden nicht mehr verwendet, der Coach erkennt beides aus den Läufen (US-16). Die
    # Spalten bleiben, weil sie in vorhandenen Datenbanken ausgefüllt sein müssen.
    experience_level: Mapped[str] = mapped_column(default="intermediate")
    running_days: Mapped[int] = mapped_column(default=4)
    # None: geschätzt aus Geburtsjahr und Läufen.
    max_hr: Mapped[int | None]
    # Freiwillig, nur zum Schätzen des maximalen Pulses (US-35).
    birth_year: Mapped[int | None] = mapped_column(default=None)
    # Obergrenzen der Pulszonen 1 bis 4 (US-22). None: geschätzt aus dem maximalen Puls.
    hr_zones: Mapped[list[int] | None] = mapped_column(JSON(none_as_null=True), default=None)
    # custom: selbst eingetragen, garmin: von Garmin übernommen.
    hr_zones_source: Mapped[str | None] = mapped_column(default=None)
    hr_zones_synced_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)


class Activity(Base):
    """Ein importierter Lauf."""

    __tablename__ = "activity"

    id: Mapped[int] = mapped_column(primary_key=True)
    start_time: Mapped[datetime] = mapped_column(UtcDateTime, unique=True)
    distance_m: Mapped[float]
    # Zeit ohne Pausen und Gesamtzeit inklusive Pausen.
    moving_time_s: Mapped[float]
    elapsed_time_s: Mapped[float]
    # Pace ohne Pausen.
    avg_pace_s_per_km: Mapped[float]
    avg_hr: Mapped[int | None]
    distance_estimated: Mapped[bool]
    # None bei Läufen, die vor Einführung dieser Spalte importiert wurden.
    source_filename: Mapped[str | None]
    # Name aus der Datei und der selbst vergebene, der Vorrang hat.
    name: Mapped[str | None]
    custom_name: Mapped[str | None]
    # Streckenform, siehe app/activity_import/route.py. None: noch nicht berechnet oder
    # keine Messpunkte. Leer: Messpunkte ohne GPS.
    route: Mapped[list[tuple[float, float]] | None] = mapped_column(JSON(none_as_null=True))

    # Höhenmeter bergauf, von der Uhr oder aus der Höhe der Messpunkte (US-14). None: noch
    # nicht berechnet, keine Messpunkte oder keine Höhe.
    elevation_gain_m: Mapped[float | None] = mapped_column(default=None)

    # Werte für die Einordnung als hart, siehe app/activity_import/effort.py. None: noch
    # nicht berechnet oder keine Messpunkte.
    effort: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))

    # Schnellste Abschnitte über feste Distanzen, siehe app/best_times.py (US-23). None: noch
    # nicht berechnet oder keine Messpunkte.
    best_times: Mapped[dict[str, Any] | None] = mapped_column(
        JSON(none_as_null=True), default=None
    )

    @property
    def title(self) -> str | None:
        return self.custom_name or self.name


class DayChoice(Base):
    """Was man zum Vorschlag eines Tages entschieden hat, siehe app/coach/today.py."""

    __tablename__ = "day_choice"

    day: Mapped[date] = mapped_column(primary_key=True)
    choice: Mapped[str]


class DayReaction(Base):
    """Rückmeldung zur Empfehlung eines Tages, z. B. "weniger Zeit" (US-08). "Fühl mich nicht
    gut" gilt länger und steht in SickLeave."""

    __tablename__ = "day_reaction"

    day: Mapped[date] = mapped_column(primary_key=True)
    reaction: Mapped[str]


class SickLeave(Base):
    """Pause von "Fühl mich nicht gut" bis "Wieder fit" (US-38), siehe app/coach/pauses.py.

    Ein Grund wird nicht gespeichert. Die Tage bleiben, damit der Coach den Rhythmus von davor
    behält.
    """

    __tablename__ = "sick_leave"

    start: Mapped[date] = mapped_column(primary_key=True)
    # Erster Tag, an dem es wieder ging. None: noch nicht, oder ein Lauf hat die Pause beendet.
    fit: Mapped[date | None]


class DayPlan(Base):
    """Selbst geplanter Tag (US-33), siehe app/coach/planned.py.

    Bleibt gespeichert, weil verschobene Läufe für den Rhythmus an ihrem ursprünglichen Tag zählen.
    """

    __tablename__ = "day_plan"

    day: Mapped[date] = mapped_column(primary_key=True)
    # rest, easy, long oder hard.
    kind: Mapped[str]
    coach_kind: Mapped[str]
    from_day: Mapped[date | None]
    since: Mapped[date]


class PlannedWorkout(Base):
    """Intervalle, die an einem Tag angenommen oder bestätigt wurden (US-17).

    Läuft man sie ohne aufgezeichnete Runden, zählen sie trotzdem für die nächste Stufe.
    """

    __tablename__ = "planned_workout"

    day: Mapped[date] = mapped_column(primary_key=True)
    count: Mapped[int]
    work_s: Mapped[int]
    rest_s: Mapped[int]


class AiExplanation(Base):
    """Erklärung der KI zu einer Empfehlung (US-10). Pro Empfehlung gibt es eine Anfrage.

    key: Prüfsumme aus Modell, Anweisung und allem, was gesendet wurde. Ändert sich die
    Empfehlung, ändert sich auch der Schlüssel.
    """

    __tablename__ = "ai_explanation"

    key: Mapped[str] = mapped_column(primary_key=True)
    day: Mapped[date]
    model: Mapped[str]
    text: Mapped[str]
    # False: Der Text wurde nicht gezeigt, z. B. wegen Zahlen, die nicht übergeben wurden.
    is_usable: Mapped[bool]
    created_at: Mapped[datetime] = mapped_column(UtcDateTime)


class AiSetting(Base):
    """Ob die KI genutzt werden darf (US-10, US-15). Ohne Zeile: ja, aber ohne Einwilligung."""

    __tablename__ = "ai_setting"

    id: Mapped[int] = mapped_column(primary_key=True)
    enabled: Mapped[bool]
    # Wann eingewilligt wurde, dass Hinweise zum Tag an die KI gehen. None: nicht.
    note_consent_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)


class DayNote(Base):
    """Hinweis zum Tag und was die KI daraufhin gewählt hat (US-15).

    Nur für seinen Tag gespeichert, danach gelöscht. Einheiten wie in app/coach/choices.py.
    """

    __tablename__ = "day_note"

    day: Mapped[date] = mapped_column(primary_key=True)
    text: Mapped[str]
    planned: Mapped[dict[str, Any]] = mapped_column(JSON)
    options: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    chosen: Mapped[int]
    reason: Mapped[str]
    model: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(UtcDateTime)
    # Index des Vorschlags der KI nach einem Wunsch (US-26, US-27), siehe choices.Note.
    # accepted: übernommen, verworfen oder (None) noch offen.
    alternative: Mapped[int | None]
    accepted: Mapped[bool | None]
    # Ob es auch um andere Tage geht und um welchen (US-36).
    to_plan: Mapped[bool | None]
    plan_day: Mapped[date | None]


class DayFeedback(Base):
    """Ob die Empfehlung eines Tages geholfen hat (US-11). Einmal pro Tag, nicht änderbar.

    Gespeichert wird die Empfehlung, die beim Absenden zu sehen war. Der Text eines
    Hinweises zum Tag wird nicht gespeichert, nur ob es einen gab.
    """

    __tablename__ = "day_feedback"

    day: Mapped[date] = mapped_column(primary_key=True)
    # helpful oder not_helpful.
    rating: Mapped[str]
    comment: Mapped[str | None]
    rule: Mapped[str]
    # Einheit wie in app/coach/choices.py.
    session: Mapped[dict[str, Any]] = mapped_column(JSON)
    # less_time oder unwell. "Passt" ändert die Empfehlung nicht und zählt nicht.
    adjustment: Mapped[str | None]
    with_note: Mapped[bool]
    # Welche Begründung zu sehen war: ai oder rules. None: Die Begründung war zu.
    text_source: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(UtcDateTime)


class ActivityDetailsRecord(Base):
    """Messpunkte, Runden und Pausen eines Laufs, siehe app/activity_import/details.py.

    Eigene Tabelle, damit Listen und Kennzahlen diese großen Daten nicht laden.
    """

    __tablename__ = "activity_details"

    activity_id: Mapped[int] = mapped_column(ForeignKey("activity.id"), primary_key=True)
    data: Mapped[dict[str, Any]] = mapped_column(CompressedJson)


class GarminConnection(Base):
    """Verbindung zu Garmin Connect (US-20). Höchstens eine Zeile.

    Der Schlüssel liegt nur verschlüsselt hier, siehe app/secret_box.py.
    """

    __tablename__ = "garmin_connection"

    id: Mapped[int] = mapped_column(primary_key=True)
    sealed_key: Mapped[str]
    connected_at: Mapped[datetime] = mapped_column(UtcDateTime)
    # Aus der Laufzeit, die beim Erstellen des Schlüssels bei Garmin gewählt wurde.
    key_expires_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    # Wann zuletzt vollständig abgerufen wurde. None: noch nie.
    last_fetch_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)


class GarminFetched(Base):
    """Aktivitäten bei Garmin, aus denen beim Abruf kein Lauf wurde (US-20).

    Nur die Nummer, keine Daten. So werden sie nicht bei jedem Abruf neu geladen. Ob ein
    Lauf schon da ist, zeigt seine Startzeit. Gelöschte Läufe kommen deshalb wieder.
    """

    __tablename__ = "garmin_fetched"

    activity_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
