"""Endpunkt für das Dashboard (US-04, US-05)."""

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select

from app.dashboard import build_dashboard
from app.database import SessionDep
from app.models import PROFILE_ID, Activity, Profile
from app.schemas import DashboardData

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


def get_now() -> datetime:
    """Aktueller Zeitpunkt, in Tests austauschbar."""
    return datetime.now(timezone.utc)


@router.get("")
def read_dashboard(
    session: SessionDep, now: Annotated[datetime, Depends(get_now)]
) -> DashboardData:
    dashboard = build_dashboard(session.scalars(select(Activity)), now)
    profile = session.get(Profile, PROFILE_ID)
    return DashboardData(
        run_count=dashboard.run_count,
        planned_days=profile.running_days if profile else None,
        weeks=dashboard.weeks,
        comparison=dashboard.comparison,
    )
