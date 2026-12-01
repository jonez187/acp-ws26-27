"""Endpunkt für die Seite "Heute" mit der Empfehlung (US-09)."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select

from app.coach.rules import Runner
from app.coach.today import build_today
from app.database import SessionDep
from app.models import PROFILE_ID, Activity, Profile
from app.routers.dashboard import get_now
from app.schemas import ActivityData, TodayContent, TodayData

router = APIRouter(prefix="/api/today", tags=["today"])


@router.get("")
def read_today(session: SessionDep, now: Annotated[datetime, Depends(get_now)]) -> TodayData:
    """Empfehlung, laufende Woche und letzter Lauf. Oder die Angabe, was dafür fehlt."""
    profile = session.get(Profile, PROFILE_ID)
    if profile is None:
        return TodayData(missing="profile")

    runner = Runner(profile.goal, profile.experience_level, profile.running_days)
    activities = {activity.id: activity for activity in session.scalars(select(Activity))}
    today = build_today(runner, profile.max_hr, activities.values(), now)
    if today is None:
        return TodayData(missing="runs")

    shown = {run.id for run in (*today.used_runs, today.last_run)}
    return TodayData(
        content=TodayContent(
            **vars(today),
            # Namen und Streckenform für die Anzeige, ohne dass die Regeln sie kennen.
            activities=[ActivityData.model_validate(activities[id]) for id in sorted(shown)],
        )
    )
