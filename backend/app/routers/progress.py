"""Endpunkt für die Seite "Fortschritt" (US-14)."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select

from app.clock import get_now
from app.coach.training import Intervals, classify_runs, kind_seen_after
from app.database import SessionDep
from app.models import PROFILE_ID, Activity, PlannedWorkout, Profile
from app.progress import build_weeks
from app.schemas import ActivityData, ProgressData, ProgressRunData, ProgressWeekData

router = APIRouter(prefix="/api/progress", tags=["progress"])


@router.get("")
def read_progress(session: SessionDep, now: Annotated[datetime, Depends(get_now)]) -> ProgressData:
    """Alle Wochen vom ersten Lauf bis heute mit ihren Läufen, die älteste zuerst."""
    activities = session.scalars(select(Activity)).all()
    profile = session.get(Profile, PROFILE_ID)
    planned = {
        stored.day: Intervals(stored.count, stored.work_s, stored.rest_s)
        for stored in session.scalars(select(PlannedWorkout))
    }
    runs = classify_runs(activities, profile.max_hr if profile else None, None, planned)
    kinds = {run.id: kind_seen_after(run, runs) for run in runs}
    weeks = build_weeks(activities, now)
    return ProgressData(
        today=now.astimezone().date(),
        weeks=[
            ProgressWeekData(
                start=week.start,
                distance_m=week.distance_m,
                moving_time_s=week.moving_time_s,
                elevation_gain_m=week.elevation_gain_m,
                runs=[
                    ProgressRunData(
                        day=day,
                        kind=kinds[activity.id],
                        activity=ActivityData.model_validate(activity),
                    )
                    for day, activity in week.runs
                ],
            )
            for week in weeks
        ],
    )
