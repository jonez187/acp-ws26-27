"""Vorschau auf die restlichen Tage der Woche (US-28).

Die Vorschau nutzt dieselben Regeln wie die Empfehlung. Sie geht die Tage nacheinander durch und
nimmt an, dass jeder Tag wie empfohlen gelaufen wird. Läuft jemand so, stimmt die Empfehlung am
nächsten Tag mit der Vorschau überein.
"""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import count

from app.coach.rules import Recommendation, Session, recommend
from app.coach.training import History, Run

# Bei zu wenig Daten ergibt eine Vorschau keinen Sinn. Bei "Fühl mich nicht gut" gilt heute ein
# Ruhetag, die Tage danach rechnen wie sonst.
_WITHOUT_PREVIEW = ("too_little_data",)


@dataclass(frozen=True)
class PreviewDay:
    day: date
    session: Session


def week_preview(
    goal: str,
    history: History,
    recommendation: Recommendation,
    last_day: date,
    decided_days: Collection[date] = (),
) -> list[PreviewDay]:
    """Die Tage nach der Empfehlung bis last_day. Leer bei zu wenig Daten.

    recommendation: was für history.day gilt, mit Hinweis, Rückmeldung und Entscheidung.
    """
    if recommendation.rule in _WITHOUT_PREVIEW:
        return []
    # Angenommene Läufe bekommen Nummern, die es nicht gibt.
    ids = count(-1, -1)
    runs, session, day = list(history.runs), recommendation.session, history.day
    days = []
    while day < last_day:
        if session.kind != "rest":
            runs.append(_assumed_run(next(ids), day, session))
        day += timedelta(days=1)
        session = recommend(goal, History(day, runs), True, decided_days=decided_days).session
        days.append(PreviewDay(day, session))
    return days


def _assumed_run(id: int, day: date, session: Session) -> Run:
    """Ein Lauf, so wie empfohlen: die Mitte der Minuten, hart nur bei harten Einheiten."""
    low, high = session.minutes or (0, 0)
    is_hard = session.kind == "hard"
    # Die Strecke brauchen die Regeln nicht.
    return Run(id, day, 0.0, (low + high) / 2, is_hard, session.intervals if is_hard else None)
