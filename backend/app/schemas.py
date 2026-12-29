"""Ein- und Ausgabeformate der API inklusive Validierung."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

from app.activity_import.types import MAX_NAME_LENGTH
from app.best_times import BestDistance
from app.coach.choices import MAX_TEXT_LENGTH as MAX_NOTE_LENGTH
from app.coach.planned import PlanKind
from app.coach.rules import PlanLevel, ProposalChoice, ProposalKind, Reaction, RuleId, SessionKind
from app.coach.workouts import Focus
from app.coach.zones import ZoneSource, is_valid
from app.coach.training import RunKind

Goal = Literal["10k", "half_marathon", "marathon", "fitness"]
# strict: nur echte Ganzzahlen, kein stillschweigendes Umwandeln von z. B. "190".
MaxHeartRate = Annotated[int, Field(strict=True, ge=120, le=230)]


class ProfileData(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    goal: Goal
    max_hr: MaxHeartRate | None = None
    # Zum Schätzen des maximalen Pulses. Das Alter prüft der Endpunkt.
    birth_year: Annotated[int, Field(strict=True)] | None = None
    # Obergrenzen der Pulszonen 1 bis 4, aufsteigend (US-22). null: geschätzt aus dem
    # maximalen Puls.
    hr_zones: list[Annotated[int, Field(strict=True)]] | None = None
    # Nur mit hr_zones: selbst eingetragen oder von Garmin übernommen.
    hr_zones_source: Literal["custom", "garmin"] | None = None

    @model_validator(mode="after")
    def _check_zones(self) -> "ProfileData":
        if self.hr_zones is None:
            self.hr_zones_source = None
            return self
        if not is_valid(self.hr_zones, self.max_hr):
            raise ValueError("Die Zonen müssen aufsteigen und unter dem maximalen Puls liegen.")
        self.hr_zones_source = self.hr_zones_source or "custom"
        return self


class ZonesData(BaseModel):
    """Die geltenden Pulszonen, siehe app/coach/zones.py."""

    model_config = ConfigDict(from_attributes=True)

    # Obergrenzen der Zonen 1 bis 4. Zone 5 reicht bis max_hr.
    upper: list[int]
    max_hr: int
    source: ZoneSource


class ProfileView(ProfileData):
    """Das Profil mit dem, was die App daraus ableitet."""

    hr_zones_synced_at: datetime | None = None
    # Höchster gehaltener Puls aus den Läufen, wenn er deutlich über dem üblichen liegt.
    # Gilt, solange max_hr und birth_year fehlen.
    measured_max_hr: int | None = None
    # Dasselbe ohne diese Bedingung. Mit birth_year gilt der höhere Wert aus Formel und Läufen.
    highest_hr: int | None = None
    # None, wenn es weder eigene Zonen noch einen maximalen Puls gibt.
    zones: ZonesData | None = None


class ImportResult(BaseModel):
    """Ergebnis für genau eine Datei."""

    filename: str
    status: Literal["imported", "imported_with_note", "skipped", "error"]
    message: str
    start_time: datetime | None = None
    distance_m: float | None = None
    moving_time_s: float | None = None
    # Die zugehörigen gespeicherten Läufe, auch wenn sie schon vorhanden waren.
    activity_ids: list[int] = []


class ActivityData(BaseModel):
    """Ein gespeicherter Lauf ohne Messpunkte."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    source_filename: str | None
    # Selbst vergebener Name, sonst der aus der Datei.
    title: str | None
    start_time: datetime
    distance_m: float
    distance_estimated: bool
    moving_time_s: float
    elapsed_time_s: float
    avg_pace_s_per_km: float
    avg_hr: int | None
    # Höhenmeter bergauf, null ohne Höhe.
    elevation_gain_m: float | None
    # Streckenform in einem Quadrat von 100 x 100, ohne Koordinaten.
    route: list[tuple[float, float]] | None
    # Gehört die Aufzeichnung zu einer Einheit aus mehreren, etwa mit getrenntem Ein- und
    # Auslaufen: die id der wichtigsten. Sonst null (US-32).
    session_id: int | None = None


class SampleData(BaseModel):
    """Ein Punkt der Verläufe, siehe app/activity_detail.py."""

    model_config = ConfigDict(from_attributes=True)

    distance_m: float
    moving_time_s: float
    hr: float | None
    pace_s_per_km: float | None
    altitude_m: float | None
    cadence_spm: float | None
    # Lage in der Strecke, ohne Koordinaten.
    x: float | None
    y: float | None
    # Für die Karte im eigenen Browser (US-19). Das Backend schickt sie an keinen anderen Dienst.
    lat: float | None
    lon: float | None


class SegmentData(BaseModel):
    """Ein Kilometer oder ein Abschnitt nach den Runden der Uhr."""

    model_config = ConfigDict(from_attributes=True)

    distance_m: float
    moving_time_s: float
    pace_s_per_km: float
    avg_hr: float | None
    elevation_m: float | None
    avg_cadence_spm: float | None
    kind: Literal["warmup", "work", "rest", "cooldown", "lap"] | None


class PauseData(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    distance_m: float
    duration_s: float


class RunBestData(BaseModel):
    """Schnellster Abschnitt eines Laufs über eine Distanz, siehe app/best_times.py."""

    model_config = ConfigDict(from_attributes=True)

    distance: BestDistance
    seconds: int
    # Wo der Abschnitt im Lauf beginnt und wie lang er ist.
    start_m: float
    distance_m: float
    # 1 bis 3, wenn die Zeit zu den besten gehört.
    rank: int | None
    # Bei einer Bestzeit: wie viel schneller als die davor, null bei der ersten.
    improvement_s: int | None


class ActivityDetailData(BaseModel):
    """Ein Lauf im Detail (US-07). Fehlt etwas in den Messpunkten, ist es None oder leer."""

    activity: ActivityData
    kind: RunKind
    intervals: "IntervalsData | None"
    # Alle Aufzeichnungen der Einheit, die älteste zuerst. Leer, wenn der Lauf allein steht.
    session_parts: list[ActivityData]
    samples: list[SampleData]
    # Breite und Höhe der Strecke, deren längere Seite 100 ist.
    route_size: tuple[float, float] | None
    splits: list[SegmentData]
    # None, wenn die Runden der Uhr nichts anderes zeigen als die Splits.
    segments: list[SegmentData] | None
    pauses: list[PauseData]
    max_hr: int | None
    # Pulszonen und Sekunden pro Zone (US-22). None ohne Puls oder ohne Zonen.
    zones: ZonesData | None = None
    zone_seconds: list[float] | None = None
    # Schritte pro Minute.
    avg_cadence_spm: int | None
    elevation_gain_m: float | None
    elevation_loss_m: float | None
    # Die schnellsten Abschnitte dieses Laufs, die kürzeste Distanz zuerst (US-23).
    best_times: list[RunBestData]


class ActivityUpdate(BaseModel):
    # Leer: zurück zum Namen aus der Datei.
    title: Annotated[str, Field(max_length=MAX_NAME_LENGTH)]


class ProgressRunData(BaseModel):
    """Ein Lauf in einer Woche von "Fortschritt" (US-14)."""

    # Tag in Ortszeit.
    day: date
    kind: RunKind
    # Art der ganzen Einheit, wenn die Aufzeichnung zu einer gehört, sonst wie kind (US-32).
    session_kind: RunKind
    activity: ActivityData


class ProgressWeekData(BaseModel):
    """Eine Kalenderwoche, siehe app/progress.py."""

    start: date
    distance_m: float
    moving_time_s: float
    # null, wenn kein Lauf der Woche Höhenmeter hat.
    elevation_gain_m: float | None
    runs: list[ProgressRunData]
    # Sekunden pro Pulszone aller Läufe der Woche. None, wenn keiner Puls hat.
    zone_seconds: list[float] | None = None


class BestEntryData(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    activity_id: int
    start_time: datetime
    seconds: int
    # Aus GPS-Punkten geschätzt, z. B. bei GPX.
    distance_estimated: bool


class DistanceBestsData(BaseModel):
    """Bestzeiten über eine Distanz (US-23), siehe app/best_times.py."""

    model_config = ConfigDict(from_attributes=True)

    distance: BestDistance
    distance_m: float
    # Höchstens drei, die schnellste zuerst.
    best: list[BestEntryData]
    # Die Zeiten aller Läufe, der älteste zuerst.
    runs: list[BestEntryData]


class NewBestData(BaseModel):
    """Verbesserte Bestzeit im letzten Lauf, bei mehreren die über die längste Distanz."""

    model_config = ConfigDict(from_attributes=True)

    activity_id: int
    distance: BestDistance
    seconds: int
    improvement_s: int
    others: int


class ProgressData(BaseModel):
    today: date
    # Vom ersten Lauf bis zur laufenden Woche, mindestens zwölf. Die älteste zuerst.
    weeks: list[ProgressWeekData]
    zones: ZonesData | None = None
    # Nur Distanzen, die schon gelaufen wurden, die kürzeste zuerst.
    best_times: list[DistanceBestsData]


class IntervalsData(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    count: int
    work_s: int
    rest_s: int


class SessionData(BaseModel):
    """Eine Einheit, siehe app/coach/rules.py."""

    model_config = ConfigDict(from_attributes=True)

    kind: SessionKind
    # Spanne, null beim Ruhetag.
    minutes: tuple[int, int] | None
    # Nur bei harten Einheiten: Ablauf, Art und Stufe (1 bis 3).
    intervals: IntervalsData | None
    focus: Focus | None
    stage: int | None


class RecommendationData(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    rule: RuleId
    rule_text: str
    is_general: bool
    session: SessionData
    # Höchstens so belastend wie die Empfehlung, die belastendste zuerst.
    alternatives: list[SessionData]
    facts: list[str]
    # Warum die eigene Planung für diesen Tag nicht mehr geht (US-33). null, wenn sie gilt.
    plan_problem: str | None


class ProposalData(BaseModel):
    """Vorschlag: make_up holt eine ausgefallene Einheit nach, offer ist hart statt locker,
    short kurz und locker statt Pause nach einem harten oder langen Tag."""

    model_config = ConfigDict(from_attributes=True)

    kind: ProposalKind
    session: SessionData
    # null: noch nicht entschieden.
    choice: ProposalChoice | None
    # Nur beim Nachholen.
    missed_day: date | None


class ProposalDecision(BaseModel):
    day: date
    # null: Entscheidung zurücknehmen.
    choice: ProposalChoice | None


class NoteRequest(BaseModel):
    day: date
    # null oder leer: Hinweis entfernen.
    text: Annotated[str, Field(max_length=MAX_NOTE_LENGTH)] | None


class NoteData(BaseModel):
    """Hinweis zum Tag und die Wahl der KI, siehe app/coach/choices.py."""

    model_config = ConfigDict(from_attributes=True)

    text: str
    # Was die Regeln geplant hatten.
    planned: SessionData
    # Was zur Wahl oder als Vorschlag bereitstand, chosen ist der Index der Wahl.
    options: list[SessionData]
    chosen: int
    reason: str
    model: str
    # Ob der Hinweis nach Beschwerden klingt. Dann gab es nur Leichteres zur Wahl.
    complaint: bool
    # Vorschlag: lockerer Lauf statt eines nicht möglichen Wunsches (US-26) oder ein Wunsch,
    # der geht, aber nicht ideal ist (US-27). null ohne.
    alternative: SessionData | None
    # true: übernommen, dann ist die Alternative die Empfehlung. false: verworfen. null: offen.
    accepted: bool | None
    # Ob es auch um andere Tage geht, die sich planen lassen (US-36), und welcher Tag, wenn es
    # genau einer ist.
    to_plan: bool
    plan_day: date | None


class AlternativeDecision(BaseModel):
    day: date
    accept: bool


FeedbackRating = Literal["helpful", "not_helpful"]
MAX_FEEDBACK_LENGTH = 500


class FeedbackData(BaseModel):
    """Feedback zur Empfehlung des Tages (US-11)."""

    model_config = ConfigDict(from_attributes=True)

    rating: FeedbackRating
    comment: str | None


class FeedbackRequest(BaseModel):
    day: date
    # recommendation_key aus TodayContent: die Empfehlung, die zu sehen war. Hat sie sich
    # inzwischen geändert, wird nichts gespeichert.
    key: str
    rating: FeedbackRating
    # null oder leer: ohne Text.
    comment: Annotated[str, Field(max_length=MAX_FEEDBACK_LENGTH)] | None = None
    # Welche Begründung zu sehen war. null: Sie war nicht aufgeklappt.
    text_source: Literal["ai", "rules"] | None = None


class ReactionDecision(BaseModel):
    day: date
    # null: Rückmeldung zurücknehmen.
    reaction: Reaction | None


class FitDecision(BaseModel):
    """Seit wann es nach einer Pause wieder geht (US-38)."""

    # Tag der Empfehlung.
    day: date
    since: date


class PauseData(BaseModel):
    """Die letzte gemeldete Pause, siehe app/coach/today.py."""

    model_config = ConfigDict(from_attributes=True)

    start: date
    # Erster Tag, an dem es wieder ging, null in der Pause.
    fit: date | None
    latest: date
    can_change: bool


class RunSummaryData(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    day: date
    distance_m: float
    minutes: float
    kind: RunKind
    # Aufzeichnungen der Einheit, etwa mit getrenntem Ein- und Auslaufen (US-32).
    parts: int
    # Ihre ids, die älteste zuerst. Leer bei einer einzelnen Aufzeichnung.
    part_ids: list[int]


class WeekDayData(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    day: date
    runs: list[RunSummaryData]


class PreviewDayData(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    day: date
    session: SessionData
    # Selbst geplant, anders als der Coach es vorgeschlagen hatte (US-33).
    is_own: bool


class TodayContent(BaseModel):
    """Inhalt der Seite "Heute", siehe app/coach/today.py."""

    today: date
    # Tag der Empfehlung: heute, nach einem heutigen Lauf morgen.
    day: date
    headline: str
    recommendation: RecommendationData
    proposal: ProposalData | None
    # Rückmeldung zum Tag, null ohne.
    reaction: Reaction | None
    # Letzte Pause nach "Fühl mich nicht gut" (US-38), null ohne.
    pause: PauseData | None
    # Ob "weniger Zeit" etwas ändern würde. An Ruhetagen nicht.
    can_shorten: bool
    # Hinweis zum Tag, nach dem die KI gewählt hat (US-15).
    note: NoteData | None
    # Kennt die Empfehlung, die zu sehen ist. Für das Feedback (US-11).
    recommendation_key: str
    # Feedback zu diesem Tag, null ohne.
    feedback: FeedbackData | None
    used_runs: list[RunSummaryData]
    week: list[WeekDayData]
    # Voraussichtliche Einheiten nach dem Tag der Empfehlung bis Sonntag (US-28). Leer ohne
    # Rhythmus und bei zu wenig Daten.
    preview: list[PreviewDayData]
    last_run: RunSummaryData
    # Ob er eine frühere Bestzeit verbessert hat (US-23), sonst null.
    new_best: NewBestData | None
    # Ob sich die nächsten Tage planen lassen, und ob nach Sonntag schon etwas geplant ist (US-33).
    can_plan: bool
    has_later_plan: bool
    # Die Läufe aus used_runs und last_run mit Namen und Streckenform.
    activities: list[ActivityData]


class VerdictData(BaseModel):
    """Wie gut eine Planung passt (US-33), siehe app/coach/planning.py."""

    model_config = ConfigDict(from_attributes=True)

    level: PlanLevel
    reason: str | None


class PlanDayData(BaseModel):
    day: date
    kind: PlanKind
    session: SessionData
    # Was der Coach vorgeschlagen hatte. Weicht kind davon ab, ist der Tag selbst geplant.
    coach_kind: PlanKind


class PlanAfterData(BaseModel):
    """Ein Tag nach den planbaren, voraussichtlich."""

    day: date
    kind: PlanKind
    # lost: Diese übliche Einheit fällt durch die Planung aus. own: Sie wurde hierher gelegt.
    state: Literal["expected", "lost", "own"]


class PlanMoveData(BaseModel):
    """Was passiert, wenn zwei Tage ihre Einheiten tauschen."""

    model_config = ConfigDict(from_attributes=True)

    days: tuple[date, date]
    verdict: VerdictData


class PlanChangeData(BaseModel):
    """Was passiert, wenn ein Tag so geändert wird."""

    model_config = ConfigDict(from_attributes=True)

    day: date
    kind: PlanKind
    verdict: VerdictData


class PlannedLater(BaseModel):
    """Eine Einheit, die auf einen Tag nach den planbaren gelegt wurde."""

    day: date
    kind: Literal["hard", "long"]


class PlanUpdate(BaseModel):
    """Die ganze Planung. Der Client schickt immer alle Tage, zum Rückgängigmachen den Stand
    davor."""

    # Erster Tag, wie er zu sehen war.
    day: date
    kinds: Annotated[list[PlanKind], Field(min_length=7, max_length=7)]
    later: Annotated[list[PlannedLater], Field(max_length=2)] = []
    # Beim Rückgängigmachen, was der Coach damals vorgeschlagen hatte. Rechnet er inzwischen
    # anders, gälte sein alter Vorschlag sonst als eigene Änderung.
    coach_kinds: Annotated[list[PlanKind], Field(min_length=7, max_length=7)] | None = None
    # Tag, auf den etwas verschoben wurde. Geht es nicht, bleibt er bei der Lösung unverändert.
    target: date | None = None


class PlanSolutionData(BaseModel):
    """Eine zweite Einheit, die verschoben wird, damit die Planung passt."""

    kind: PlanKind
    day: date
    # Die ganze Planung damit.
    kinds: list[PlanKind]
    later: list[PlannedLater]


class PlanData(BaseModel):
    """Die nächsten 7 Tage zum Planen und die 7 danach (US-33)."""

    today: date
    days: list[PlanDayData]
    after: list[PlanAfterData]
    later: list[PlannedLater]
    verdict: VerdictData
    # Zu einem Hinweis auf eine Einheit, die ausfällt. null: keine gefunden oder nicht nötig.
    solution: PlanSolutionData | None
    # Geplante Einheiten, die inzwischen nicht mehr gehen, mit Grund.
    problems: list[PlanChangeData]
    # Ob etwas vom Vorschlag des Coaches abweicht.
    is_own: bool
    # Tage, an denen der Coach nur wegen des gestiegenen Umfangs locker statt hart oder lang plant.
    held_back: list[date]
    moves: list[PlanMoveData]
    changes: list[PlanChangeData]


class PlanResult(BaseModel):
    plan: PlanData
    # Warum die Änderung nicht geht, dann ist plan unverändert. null: übernommen.
    rejected: VerdictData | None = None
    solution: PlanSolutionData | None = None


class ExplanationData(BaseModel):
    """Erklärung der Empfehlung durch die KI (US-10)."""

    # fallback: Es gilt die Begründung der Regeln.
    source: Literal["ai", "fallback"]
    # Nur bei source "ai".
    text: str | None = None
    # Warum es keinen Text der KI gibt: kein Schlüssel, im Profil ausgeschaltet, Fehler
    # oder Zeitüberschreitung, eine Antwort, die nicht gezeigt wird, oder "Fühl mich nicht gut".
    reason: Literal["no_key", "off", "error", "invalid", "unwell"] | None = None
    model: str | None = None


class AiData(BaseModel):
    """Einstellung der KI."""

    enabled: bool
    # Ob ein Schlüssel eingerichtet ist. Ohne ihn geht nichts an die KI.
    available: bool
    model: str | None
    # Wohin die Anfragen gehen, z. B. "api.groq.com".
    host: str | None
    # Ob Hinweise zum Tag an die KI gehen dürfen (US-15).
    note_consent: bool


class GarminData(BaseModel):
    """Verbindung zu Garmin Connect. Den Schlüssel gibt die API nie zurück."""

    connected: bool
    connected_at: datetime | None
    key_expires_at: datetime | None
    last_fetch_at: datetime | None


class GarminKeyUpdate(BaseModel):
    # SecretStr: erscheint nicht in Ausgaben oder Logs des Modells.
    api_key: SecretStr
    # Laufzeit, die beim Erstellen des Schlüssels bei Garmin gewählt wurde.
    valid_days: Literal[30, 90, 180, 365] = 90


class GarminPlannedRun(BaseModel):
    """Ein neuer Lauf bei Garmin, der noch geholt werden muss."""

    activity_id: int
    start_time: datetime


class GarminPlan(BaseModel):
    """Neue Läufe bei Garmin, die ältesten zuerst. Geholt wird jeder einzeln."""

    runs: list[GarminPlannedRun]


class GarminRunData(BaseModel):
    """Ergebnis für einen geholten Lauf, wie beim Upload einer Datei."""

    results: list[ImportResult]


class AiSettingUpdate(BaseModel):
    enabled: bool


class NoteConsentUpdate(BaseModel):
    # false: widerrufen, gespeicherte Hinweise werden gelöscht.
    consent: bool


class TodayData(BaseModel):
    # Was für eine Empfehlung fehlt. null: Der Inhalt ist da.
    missing: Literal["profile", "runs"] | None = None
    content: TodayContent | None = None


class NoteResult(BaseModel):
    """Antwort auf einen Hinweis zum Tag (US-15)."""

    # chosen: Die KI hat gewählt. removed: Der Hinweis ist entfernt. error: keine Antwort der
    # KI. invalid: Die Antwort passte nicht. Bei error und invalid gilt die Empfehlung der Regeln.
    result: Literal["chosen", "removed", "error", "invalid"]
    today: TodayData
