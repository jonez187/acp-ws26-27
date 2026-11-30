"""Endpunkte für das Nutzerprofil (US-01)."""

from fastapi import APIRouter

from app.database import SessionDep
from app.models import PROFILE_ID, Profile
from app.schemas import ProfileData

router = APIRouter(prefix="/api/profile", tags=["profile"])


@router.get("")
def read_profile(session: SessionDep) -> ProfileData | None:
    """Liefert das Profil oder null, solange noch keines angelegt wurde."""
    profile = session.get(Profile, PROFILE_ID)
    return ProfileData.model_validate(profile) if profile else None


@router.put("")
def save_profile(data: ProfileData, session: SessionDep) -> ProfileData:
    """Legt das Profil an oder überschreibt das vorhandene vollständig."""
    session.merge(Profile(id=PROFILE_ID, **data.model_dump()))
    session.commit()
    return data
