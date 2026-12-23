"""Endpunkte für das Nutzerprofil (US-01) mit Pulszonen (US-22) und Geburtsjahr (US-35)."""

from collections.abc import Sequence
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clock import get_now
from app.coach.training import estimated_max_hr, highest_hr, measured_max_hr
from app.coach.zones import Zones, current_zones
from app.database import SessionDep
from app.models import PROFILE_ID, Activity, Profile
from app.schemas import ProfileData, ProfileView, ZonesData

router = APIRouter(prefix="/api/profile", tags=["profile"])

NowDep = Annotated[datetime, Depends(get_now)]
MIN_AGE, MAX_AGE = 10, 100


@router.get("")
def read_profile(session: SessionDep, now: NowDep) -> ProfileView | None:
    """Liefert das Profil oder null, solange noch keines angelegt wurde."""
    profile = session.get(Profile, PROFILE_ID)
    return profile_view(session, profile, now) if profile else None


@router.put("")
def save_profile(data: ProfileData, session: SessionDep, now: NowDep) -> ProfileView:
    """Legt das Profil an oder überschreibt das vorhandene vollständig."""
    if data.birth_year is not None and not MIN_AGE <= _age(data.birth_year, now) <= MAX_AGE:
        raise HTTPException(422, "Das Geburtsjahr kann nicht stimmen.")
    stored = session.get(Profile, PROFILE_ID)
    # Von Garmin übernommene Zonen behalten ihr Datum, solange sie unverändert bleiben.
    synced_at = (
        stored.hr_zones_synced_at
        if stored
        and data.hr_zones_source == "garmin"
        and stored.hr_zones_source == "garmin"
        and stored.hr_zones == data.hr_zones
        else None
    )
    profile = session.merge(
        Profile(id=PROFILE_ID, **data.model_dump(), hr_zones_synced_at=synced_at)
    )
    session.commit()
    return profile_view(session, profile, now)


def profile_view(session: Session, profile: Profile, now: datetime) -> ProfileView:
    activities = list(session.scalars(select(Activity)))
    view = ProfileView.model_validate(profile)
    view.measured_max_hr = measured_max_hr(activities)
    view.highest_hr = highest_hr(activities)
    view.zones = zones_data(zones_of(profile, activities, now))
    return view


def max_hr_of(
    profile: Profile | None, activities: Sequence[Activity], now: datetime
) -> int | None:
    """Der geltende maximale Puls: aus dem Profil, sonst geschätzt (US-35)."""
    if profile is None:
        return estimated_max_hr(activities, None)
    age = None if profile.birth_year is None else _age(profile.birth_year, now)
    return profile.max_hr or estimated_max_hr(activities, age)


def zones_of(
    profile: Profile | None, activities: Sequence[Activity], now: datetime
) -> Zones | None:
    """Die geltenden Pulszonen, siehe app/coach/zones.py."""
    max_hr = max_hr_of(profile, activities, now)
    if profile is None:
        return current_zones(None, None, max_hr)
    return current_zones(profile.hr_zones, profile.hr_zones_source, max_hr)


def _age(birth_year: int, now: datetime) -> int:
    """Das Alter, das in diesem Jahr erreicht wird."""
    return now.astimezone().year - birth_year


def zones_data(zones: Zones | None) -> ZonesData | None:
    if zones is None:
        return None
    return ZonesData(upper=list(zones.upper), max_hr=zones.max_hr, source=zones.source)
