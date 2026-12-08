"""Einstellung der KI-Erklärung im Profil (US-10)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.ai_client import ChatClient
from app.database import SessionDep
from app.models import AiSetting
from app.schemas import AiData, AiSettingUpdate

router = APIRouter(prefix="/api/ai", tags=["ai"])

SETTING_ID = 1


def get_ai_client(request: Request) -> ChatClient | None:
    return request.app.state.ai_client


AiClientDep = Annotated[ChatClient | None, Depends(get_ai_client)]


def is_enabled(session: Session) -> bool:
    """Ohne Einstellung ist die KI-Erklärung eingeschaltet."""
    setting = session.get(AiSetting, SETTING_ID)
    return setting is None or setting.enabled


@router.get("")
def read_ai(session: SessionDep, ai_client: AiClientDep) -> AiData:
    """Ob die KI erklären darf und wohin die Angaben gehen."""
    return _data(session, ai_client)


@router.put("")
def save_ai(update: AiSettingUpdate, session: SessionDep, ai_client: AiClientDep) -> AiData:
    session.merge(AiSetting(id=SETTING_ID, enabled=update.enabled))
    session.commit()
    return _data(session, ai_client)


def _data(session: Session, ai_client: ChatClient | None) -> AiData:
    return AiData(
        enabled=is_enabled(session),
        available=ai_client is not None,
        model=ai_client.model if ai_client else None,
        host=ai_client.host if ai_client else None,
    )
