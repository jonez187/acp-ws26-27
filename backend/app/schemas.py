"""Ein- und Ausgabeformate der API inklusive Validierung."""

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
