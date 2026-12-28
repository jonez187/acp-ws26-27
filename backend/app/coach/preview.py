"""Vorschau auf die restlichen Tage der Woche (US-28).

Die Vorschau nutzt dieselben Regeln wie die Empfehlung. Sie geht die Tage nacheinander durch und
nimmt an, dass jeder Tag wie empfohlen gelaufen wird. Läuft jemand so, stimmt die Empfehlung am
nächsten Tag mit der Vorschau überein.
"""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import count

from app.coach.planned import Plan, plan_kind
from app.coach.rules import Recommendation, Session, expected_session
from app.coach.training import History, Run

# Bei zu wenig Daten ergibt eine Vorschau keinen Sinn. Bei "Fühl mich nicht gut" gilt heute ein
# Ruhetag, die Tage danach rechnen wie sonst.
_WITHOUT_PREVIEW = ("too_little_data",)


@dataclass(frozen=True)
class PreviewDay:
    day: date
    session: Session
    # Selbst geplant, anders als der Coach es vorgeschlagen hatte (US-33).
    is_own: bool = False


def week_preview(
    goal: str,
    history: History,
    recommendation: Recommendation,
    last_day: date,
    decided_days: Collection[date] = (),
    plan: Plan | None = None,
) -> list[PreviewDay]:
    """Die Tage nach der Empfehlung bis last_day. Leer bei zu wenig Daten.

    recommendation: was für history.day gilt, mit Hinweis, Rückmeldung und Entscheidung.
    """
    if recommendation.rule in _WITHOUT_PREVIEW:
        return []
    # Angenommene Läufe bekommen Nummern, die es nicht gibt.
    ids = count(-1, -1)
    plan = plan or {}
    runs, session, day = list(history.runs), recommendation.session, history.day
    days = []
    while day < last_day:
        if session.kind != "rest":
            runs.append(assumed_run(next(ids), day, session, plan))
        day += timedelta(days=1)
        ahead = history.ahead(day, runs)
        session = expected_session(goal, ahead, decided_days, plan)
        days.append(PreviewDay(day, session, is_own_day(plan, day, session)))
    return days


def is_own_day(plan: Plan, day: date, session: Session) -> bool:
    """Selbst geplant, und die Planung geht noch."""
    return day in plan and plan[day].is_own and plan[day].kind == plan_kind(session.kind)


def assumed_run(id: int, day: date, session: Session, plan: Plan) -> Run:
    """Ein Lauf, so wie empfohlen: die Mitte der Minuten, hart nur bei harten Einheiten."""
    low, high = session.minutes or (0, 0)
    is_hard = session.kind == "hard"
    # Die Strecke brauchen die Regeln nicht.
    intervals = session.intervals if is_hard else None
    usual_day = plan[day].from_day if day in plan else None
    return Run(id, day, 0.0, (low + high) / 2, is_hard, intervals, usual_day=usual_day)
