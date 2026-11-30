"""Ein- und Ausgabeformate der API inklusive Validierung."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Goal = Literal["10k", "half_marathon", "marathon", "fitness"]
ExperienceLevel = Literal["beginner", "intermediate", "advanced"]
# strict: nur echte Ganzzahlen, kein stillschweigendes Umwandeln von z. B. "4".
RunningDays = Annotated[int, Field(strict=True, ge=2, le=6)]


class ProfileData(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    goal: Goal
    experience_level: ExperienceLevel
    running_days: RunningDays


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
    start_time: datetime
    distance_m: float
    distance_estimated: bool
    moving_time_s: float
    elapsed_time_s: float
    avg_pace_s_per_km: float
    avg_hr: int | None
