"""Endpunkte für die Seite "Heute" mit der Empfehlung (US-09, US-16)."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.coach.today import build_today
from app.database import SessionDep
from app.models import PROFILE_ID, Activity, DayChoice, Profile
from app.routers.dashboard import get_now
from app.schemas import ActivityData, ProposalDecision, TodayContent, TodayData

router = APIRouter(prefix="/api/today", tags=["today"])

NowDep = Annotated[datetime, Depends(get_now)]


@router.get("")
def read_today(session: SessionDep, now: NowDep) -> TodayData:
    """Empfehlung, laufende Woche und letzter Lauf. Oder die Angabe, was dafür fehlt."""
    return _today(session, now)


@router.put("/choice")
def decide(decision: ProposalDecision, session: SessionDep, now: NowDep) -> TodayData:
    """Nimmt den Vorschlag an, verwirft ihn oder nimmt die Entscheidung zurück."""
    content = _today(session, now).content
    # Der Tag kann inzwischen gewechselt haben oder ein Lauf dazugekommen sein.
    if content is None or content.day != decision.day or content.proposal is None:
        raise HTTPException(409, "Für diesen Tag gibt es keinen Vorschlag mehr.")
    stored = session.get(DayChoice, decision.day)
    if stored:
        session.delete(stored)
        session.flush()
    if decision.choice:
        session.add(DayChoice(day=decision.day, choice=decision.choice))
    session.commit()
    return _today(session, now)


def _today(session: Session, now: datetime) -> TodayData:
    profile = session.get(Profile, PROFILE_ID)
    if profile is None:
        return TodayData(missing="profile")

    activities = {activity.id: activity for activity in session.scalars(select(Activity))}
    choices = {stored.day: stored.choice for stored in session.scalars(select(DayChoice))}
    today = build_today(profile.goal, profile.max_hr, activities.values(), now, choices=choices)
    if today is None:
        return TodayData(missing="runs")

    shown = {run.id for run in (*today.used_runs, today.last_run)}
    return TodayData(
        content=TodayContent(
            **vars(today),
            proposal=today.recommendation.proposal,
            # Namen und Streckenform für die Anzeige, ohne dass die Regeln sie kennen.
            activities=[ActivityData.model_validate(activities[id]) for id in sorted(shown)],
        )
    )
