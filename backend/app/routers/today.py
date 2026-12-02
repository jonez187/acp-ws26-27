"""Endpunkte für die Seite "Heute" mit der Empfehlung (US-09, US-16, US-08, US-17)."""

from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.coach.today import build_today
from app.database import Base, SessionDep
from app.coach.training import Intervals
from app.models import PROFILE_ID, Activity, DayChoice, DayReaction, PlannedWorkout, Profile
from app.routers.dashboard import get_now
from app.schemas import (
    ActivityData,
    ProposalDecision,
    ReactionDecision,
    TodayContent,
    TodayData,
)

router = APIRouter(prefix="/api/today", tags=["today"])

NowDep = Annotated[datetime, Depends(get_now)]
OUTDATED = "Für diesen Tag gilt inzwischen eine andere Empfehlung. Lade die Seite neu."
# Vor US-17 hießen die Entscheidungen anders.
_EARLIER_CHOICES = {"make_up": "accept", "skip": "decline"}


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
        raise HTTPException(409, OUTDATED)
    _store(session, DayChoice, decision.day, choice=decision.choice)
    return _remember_plan(session, now, decision.day)


@router.put("/reaction")
def react(decision: ReactionDecision, session: SessionDep, now: NowDep) -> TodayData:
    """Speichert die Rückmeldung zum Tag oder nimmt sie zurück."""
    content = _today(session, now).content
    if content is None or content.day != decision.day:
        raise HTTPException(409, OUTDATED)
    if decision.reaction == "less_time" and not content.can_shorten:
        raise HTTPException(409, "An einem Ruhetag gibt es nichts zu kürzen.")
    _store(session, DayReaction, decision.day, reaction=decision.reaction)
    return _remember_plan(session, now, decision.day)


def _remember_plan(session: Session, now: datetime, day: date) -> TodayData:
    """Merkt sich angenommene oder bestätigte Intervalle, sonst nichts."""
    today = _today(session, now)
    content = today.content
    stored = session.get(PlannedWorkout, day)
    if stored:
        session.delete(stored)
        session.flush()
    if content:
        intervals = content.recommendation.session.intervals
        decided = content.reaction == "fits" or (
            content.proposal is not None and content.proposal.choice == "accept"
        )
        if decided and intervals:
            session.add(PlannedWorkout(day=day, **intervals.model_dump()))
    session.commit()
    return today


def _store(session: Session, model: type[Base], day: date, **values: str | None) -> None:
    """Ersetzt den Eintrag des Tages. Ohne Wert wird er gelöscht."""
    stored = session.get(model, day)
    if stored:
        session.delete(stored)
        session.flush()
    if all(values.values()):
        session.add(model(day=day, **values))
    session.commit()


def _today(session: Session, now: datetime) -> TodayData:
    profile = session.get(Profile, PROFILE_ID)
    if profile is None:
        return TodayData(missing="profile")

    activities = {activity.id: activity for activity in session.scalars(select(Activity))}
    choices = {
        stored.day: _EARLIER_CHOICES.get(stored.choice, stored.choice)
        for stored in session.scalars(select(DayChoice))
    }
    planned = {
        stored.day: Intervals(stored.count, stored.work_s, stored.rest_s)
        for stored in session.scalars(select(PlannedWorkout))
    }
    reactions = {stored.day: stored.reaction for stored in session.scalars(select(DayReaction))}
    today = build_today(
        profile.goal,
        profile.max_hr,
        activities.values(),
        now,
        choices=choices,
        reactions=reactions,
        planned=planned,
    )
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
