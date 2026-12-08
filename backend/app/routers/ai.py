"""Einstellung der KI im Profil (US-10, US-15)."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.ai_client import ChatClient
from app.database import SessionDep
from app.models import AiSetting, DayNote
from app.routers.dashboard import get_now
from app.schemas import AiData, AiSettingUpdate, NoteConsentUpdate

router = APIRouter(prefix="/api/ai", tags=["ai"])

SETTING_ID = 1


def get_ai_client(request: Request) -> ChatClient | None:
    return request.app.state.ai_client


AiClientDep = Annotated[ChatClient | None, Depends(get_ai_client)]


def is_enabled(session: Session) -> bool:
    """Ohne Einstellung ist die KI eingeschaltet."""
    setting = session.get(AiSetting, SETTING_ID)
    return setting is None or setting.enabled


def has_note_consent(session: Session) -> bool:
    """Ob Hinweise zum Tag an die KI gehen dürfen. Ohne Einstellung nicht."""
    setting = session.get(AiSetting, SETTING_ID)
    return setting is not None and setting.note_consent_at is not None


@router.get("")
def read_ai(session: SessionDep, ai_client: AiClientDep) -> AiData:
    """Ob die KI genutzt werden darf und wohin die Angaben gehen."""
    return _data(session, ai_client)


@router.put("")
def save_ai(update: AiSettingUpdate, session: SessionDep, ai_client: AiClientDep) -> AiData:
    _setting(session).enabled = update.enabled
    session.commit()
    return _data(session, ai_client)


@router.put("/note-consent")
def save_note_consent(
    update: NoteConsentUpdate,
    session: SessionDep,
    ai_client: AiClientDep,
    now: Annotated[datetime, Depends(get_now)],
) -> AiData:
    """Einwilligung für Hinweise zum Tag. Beim Widerruf werden gespeicherte Hinweise gelöscht."""
    setting = _setting(session)
    if not update.consent:
        setting.note_consent_at = None
        session.execute(delete(DayNote))
    elif setting.note_consent_at is None:
        setting.note_consent_at = now
    session.commit()
    return _data(session, ai_client)


def _setting(session: Session) -> AiSetting:
    setting = session.get(AiSetting, SETTING_ID)
    if setting is None:
        setting = AiSetting(id=SETTING_ID, enabled=True)
        session.add(setting)
    return setting


def _data(session: Session, ai_client: ChatClient | None) -> AiData:
    return AiData(
        enabled=is_enabled(session),
        available=ai_client is not None,
        model=ai_client.model if ai_client else None,
        host=ai_client.host if ai_client else None,
        note_consent=has_note_consent(session),
    )
