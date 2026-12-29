"""Endpunkt für die Seite "Fortschritt" (US-14)."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select

from app.best_times import rank
from app.clock import get_now
from app.coach.training import (
    Intervals,
    as_sessions,
    classify_runs,
    kind_seen_after,
    session_ids,
)
from app.coach.zones import Zones, run_zone_seconds
from app.database import SessionDep
from app.models import PROFILE_ID, Activity, PlannedWorkout, Profile
from app.progress import build_weeks
from app.routers.profile import zones_data, zones_of
from app.schemas import (
    ActivityData,
    DistanceBestsData,
    ProgressData,
    ProgressRunData,
    ProgressWeekData,
)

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
    zones = zones_of(profile, activities, now)
    runs = classify_runs(activities, zones, None, planned)
    # Jede Aufzeichnung für sich, gemessen an den Einheiten wie auf "Heute" (US-32).
    sessions = as_sessions(runs, activities)
    kinds = {run.id: kind_seen_after(run, sessions) for run in runs}
    ids = session_ids(runs, activities)
    session_kinds = {run.id: kind_seen_after(run, sessions) for run in sessions}
    weeks = build_weeks(activities, now)
    return ProgressData(
        today=now.astimezone().date(),
        zones=zones_data(zones),
        best_times=[DistanceBestsData.model_validate(item) for item in rank(activities)],
        weeks=[
            ProgressWeekData(
                start=week.start,
                distance_m=week.distance_m,
                moving_time_s=week.moving_time_s,
                elevation_gain_m=week.elevation_gain_m,
                zone_seconds=_week_zone_seconds(zones, [activity for _, activity in week.runs]),
                runs=[
                    ProgressRunData(
                        day=day,
                        kind=kinds[activity.id],
                        session_kind=session_kinds[ids.get(activity.id, activity.id)],
                        activity=ActivityData.model_validate(activity).model_copy(
                            update={"session_id": ids.get(activity.id)}
                        ),
                    )
                    for day, activity in week.runs
                ],
            )
            for week in weeks
        ],
    )


def _week_zone_seconds(zones: Zones | None, activities: list[Activity]) -> list[float] | None:
    """Sekunden pro Zone aller Läufe der Woche mit Puls. None ohne Zonen oder ohne Puls."""
    found = [seconds for activity in activities if (seconds := run_zone_seconds(zones, activity))]
    if not found:
        return None
    return [sum(values) for values in zip(*found, strict=True)]
