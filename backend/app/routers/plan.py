"""Endpunkte für die Seite "Deine nächsten 7 Tage" (US-33)."""

from collections.abc import Mapping
from datetime import date

from fastapi import APIRouter, HTTPException
from sqlalchemy import delete

from app.coach.planned import PlanKind, plan_kind
from app.coach.planning import Planner, Solution
from app.coach.today import Today
from app.database import SessionDep
from app.models import DayChoice, DayPlan, DayReaction
from app.routers.today import (
    OUTDATED,
    NowDep,
    delete_note,
    end_pause,
    load_today,
    remember_plan,
)
from app.schemas import (
    PlanAfterData,
    PlanChangeData,
    PlanData,
    PlanDayData,
    PlanMoveData,
    PlannedLater,
    PlanResult,
    PlanSolutionData,
    PlanUpdate,
    SessionData,
    VerdictData,
)

router = APIRouter(prefix="/api/plan", tags=["plan"])


@router.get("")
def read_plan(session: SessionDep, now: NowDep) -> PlanData:
    """Die nächsten 7 Tage, was sich daran ändern lässt und wie es danach weitergeht."""
    today, planner = _planner(session, now)
    return _plan_data(today, planner)


@router.put("")
def save_plan(update: PlanUpdate, session: SessionDep, now: NowDep) -> PlanResult:
    """Übernimmt die Planung, wenn sie geht. Sonst kommt der Grund zurück und, wenn es eine gibt,
    eine Lösung mit einer zweiten Verschiebung."""
    today, planner = _planner(session, now, tuple(update.coach_kinds or ()))
    if today.day != update.day:
        raise HTTPException(409, OUTDATED)
    kinds: tuple[PlanKind, ...] = tuple(update.kinds)
    later = planner.kept(kinds, {entry.day: entry.kind for entry in update.later})
    checked = planner.check(kinds, later)
    if checked.verdict.level == "impossible":
        target = planner.days.index(update.target) if update.target in planner.days else None
        solution = None if target is None else planner.solve_move(checked, target)
        return PlanResult(
            plan=_plan_data(today, planner),
            rejected=VerdictData.model_validate(checked.verdict),
            solution=_solution_data(solution),
        )

    rows = planner.rows_to_store(kinds, later)
    if kinds[0] != planner.kinds[0]:
        # Was heute neu geplant ist, gilt mehr als ein früherer Hinweis oder eine Rückmeldung.
        delete_note(session, today.day)
        if today.reaction == "unwell":
            # Wer heute laufen will, ist wieder fit.
            end_pause(session, today.day)
        for model in (DayReaction, DayChoice):
            session.execute(delete(model).where(model.day == today.day))
    session.execute(delete(DayPlan).where(DayPlan.day >= today.day))
    session.add_all(
        DayPlan(
            day=day,
            kind=row.kind,
            coach_kind=row.coach_kind,
            from_day=row.from_day,
            since=row.since,
        )
        for day, row in rows.items()
    )
    session.commit()
    remember_plan(session, now, today.day)
    return PlanResult(plan=_plan_data(*_planner(session, now)))


@router.delete("")
def reset_plan(session: SessionDep, now: NowDep) -> PlanData:
    """Zurück zum Vorschlag des Coaches."""
    today, _ = _planner(session, now)
    session.execute(delete(DayPlan).where(DayPlan.day >= today.day))
    session.commit()
    remember_plan(session, now, today.day)
    return _plan_data(*_planner(session, now))


def _planner(
    session: SessionDep, now: NowDep, coach: tuple[PlanKind, ...] = ()
) -> tuple[Today, Planner]:
    loaded = load_today(session, now)
    if loaded is None or loaded[1] is None or not loaded[1].can_plan:
        raise HTTPException(409, "Dafür gibt es noch zu wenige Läufe.")
    goal, today, _ = loaded
    planner = Planner(
        goal,
        today.history,
        today.recommendation.session,
        today.coach_session,
        today.plan,
        today.decided_days,
        coach,
    )
    return today, planner


def _plan_data(today: Today, planner: Planner) -> PlanData:
    checked = planner.current
    lost = checked.lost
    after = []
    for day, planned in planner.after_days(checked):
        kind = plan_kind(planned.kind)
        if lost and day == lost.day:
            after.append(PlanAfterData(day=day, kind=lost.kind, state="lost"))
        else:
            state = "own" if planner.later.get(day) == kind else "expected"
            after.append(PlanAfterData(day=day, kind=kind, state=state))
    return PlanData(
        today=today.today,
        days=[
            PlanDayData(
                day=day,
                kind=kind,
                session=SessionData.model_validate(planned),
                coach_kind=coach_kind,
            )
            for day, kind, planned, coach_kind in zip(
                planner.days, checked.kinds, checked.sessions, planner.coach
            )
        ],
        after=after,
        later=_later_data(planner.later),
        verdict=VerdictData.model_validate(checked.verdict),
        solution=_solution_data(planner.solve_lost(checked)),
        problems=[
            PlanChangeData(
                day=day,
                kind=plan_kind(fit.session.kind),
                verdict=VerdictData(level=fit.level, reason=fit.reason),
            )
            for day, fit in planner.problems.items()
        ],
        is_own=planner.is_own,
        held_back=planner.held_back,
        moves=[PlanMoveData.model_validate(option) for option in planner.moves()],
        changes=[PlanChangeData.model_validate(option) for option in planner.changes()],
    )


def _solution_data(solution: Solution | None) -> PlanSolutionData | None:
    if solution is None:
        return None
    return PlanSolutionData(
        kind=solution.kind,
        day=solution.day,
        kinds=list(solution.kinds),
        later=_later_data(solution.later),
    )


def _later_data(later: Mapping[date, PlanKind]) -> list[PlannedLater]:
    return [PlannedLater.model_validate({"day": day, "kind": kind}) for day, kind in later.items()]
