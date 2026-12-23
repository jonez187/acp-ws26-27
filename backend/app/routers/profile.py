"""Endpunkte für das Nutzerprofil (US-01) mit Pulszonen (US-22)."""

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.coach.training import measured_max_hr
from app.coach.zones import Zones, current_zones
from app.database import SessionDep
from app.models import PROFILE_ID, Activity, Profile
from app.schemas import ProfileData, ProfileView, ZonesData

router = APIRouter(prefix="/api/profile", tags=["profile"])


@router.get("")
def read_profile(session: SessionDep) -> ProfileView | None:
    """Liefert das Profil oder null, solange noch keines angelegt wurde."""
    profile = session.get(Profile, PROFILE_ID)
    return profile_view(session, profile) if profile else None


@router.put("")
def save_profile(data: ProfileData, session: SessionDep) -> ProfileView:
    """Legt das Profil an oder überschreibt das vorhandene vollständig."""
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
    return profile_view(session, profile)


def profile_view(session: Session, profile: Profile) -> ProfileView:
    activities = list(session.scalars(select(Activity)))
    view = ProfileView.model_validate(profile)
    view.measured_max_hr = measured_max_hr(activities)
    view.zones = zones_data(zones_of(profile, activities))
    return view


def zones_of(profile: Profile | None, activities: list[Activity]) -> Zones | None:
    """Die geltenden Pulszonen, siehe app/coach/zones.py."""
    if profile is None:
        return current_zones(None, None, None, activities)
    return current_zones(profile.hr_zones, profile.hr_zones_source, profile.max_hr, activities)


def zones_data(zones: Zones | None) -> ZonesData | None:
    if zones is None:
        return None
    return ZonesData(upper=list(zones.upper), max_hr=zones.max_hr, source=zones.source)
