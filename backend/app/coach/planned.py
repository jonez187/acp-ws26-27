"""Die eigene Planung der nächsten Tage und was sie für den Rhythmus bedeutet (US-33).

Gespeichert ist je Tag nur die Art der Einheit. Dauer und Intervalle ergeben sich am Tag selbst
aus den Regeln. Was sich damit planen lässt, steht in app/coach/planning.py.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Literal, cast

from app.coach.training import History, Run

PlanKind = Literal["rest", "easy", "long", "hard"]

# Wird eine Einheit so viele Wochen hintereinander auf denselben Tag verschoben, ist das der neue
# Rhythmus.
NEW_HABIT_WEEKS = 3


@dataclass(frozen=True)
class PlannedDay:
    kind: PlanKind
    # Was der Coach vorgeschlagen hatte.
    coach_kind: PlanKind
    # Tag, von dem die Einheit hierher verschoben wurde.
    from_day: date | None = None
    # Erster Tag der Planung, als sie zuletzt geändert wurde.
    since: date | None = None

    @property
    def is_own(self) -> bool:
        return self.kind != self.coach_kind

    @property
    def is_added(self) -> bool:
        """Kommt dieser Lauf zu denen des Coaches dazu?"""
        return self.is_own and self.kind != "rest" and self.from_day is None


# Auch vergangene Tage bleiben darin, sie erklären den Rhythmus.
Plan = Mapping[date, PlannedDay]


def plan_kind(kind: str) -> PlanKind:
    """Planen lässt sich nur "locker", ob kurz oder nicht, entscheiden die Regeln."""
    return cast(PlanKind, "easy" if kind == "short" else kind)


def single_added_run(
    history: History, plan: Plan, first: date, last: date, coming: Plan | None = None
) -> date | None:
    """Der Tag, wenn in dieser Zeit genau ein Lauf dazukam und er locker ist.

    Einer mehr ist nie zu viel, auch wenn der Umfang bei wenigen Läufen dadurch stark steigt.
    Dazu zählt auch, wenn jemand an einem freien Tag ungeplant läuft oder eine Einheit verschiebt
    und an ihrem ursprünglichen Tag trotzdem läuft.
    coming: kommende Tage, für die gilt, dass sie so gelaufen werden.
    """
    coming = coming or {}
    moved_from = {run.usual_day for run in history.runs} | {
        row.from_day for row in coming.values()
    }
    added = {day: row.kind == "easy" for day, row in plan.items() if row.is_added}
    for day, row in coming.items():
        if day in moved_from and row.kind != "rest" and row.from_day is None:
            added[day] = row.kind == "easy"
    for run in history.runs:
        if run.is_extra or (run.day in moved_from and run.usual_day is None):
            added[run.day] = matches(history, run, "easy")
    found = [(day, is_easy) for day, is_easy in added.items() if first <= day <= last]
    return found[0][0] if len(found) == 1 and found[0][1] else None


def matches(history: History, run: Run, kind: PlanKind) -> bool:
    if kind == "hard":
        return bool(run.is_hard)
    if kind == "long":
        return history.is_long(run)
    return kind == "easy" and not history.is_demanding(run)


def active_plan(plan: Plan, history: History) -> Plan:
    """Die Planung, soweit sie noch gilt.

    Lief ein Tag anders als geplant, rechnet der Coach die Tage neu, die nicht selbst geändert
    wurden. Sonst bliebe etwa nach einem ausgefallenen Lauf alles Übrige stehen.
    """
    upcoming = [row for day, row in plan.items() if day >= history.day]
    since = max((row.since for row in upcoming if row.since), default=None)
    if since is None or all(
        _was_followed(history, day, row) for day, row in plan.items() if since <= day < history.day
    ):
        return plan
    return {day: row for day, row in plan.items() if day < history.day or row.is_own}


def _was_followed(history: History, day: date, row: PlannedDay) -> bool:
    runs = history.on((history.day - day).days)
    if row.kind == "rest" or not runs:
        return row.kind == "rest" and not runs
    if row.kind == "easy":
        return all(matches(history, run, "easy") for run in runs)
    return any(matches(history, run, row.kind) for run in runs)


def with_usual_days(runs: list[Run], plan: Plan) -> list[Run]:
    """Merkt sich bei verschobenen Läufen ihren ursprünglichen Tag.

    Dort zählen sie für Rhythmus und Umfang, sonst wäre eine umgeplante Woche ein neuer Rhythmus.
    Nach NEW_HABIT_WEEKS gleichen Wochen ist sie es: Dann zählen auch die früheren Einheiten
    dieser Art am neuen Tag.
    """
    moves = [(day, row, row.from_day) for day, row in sorted(plan.items()) if row.from_day]
    if not runs or not moves:
        return runs
    history = History(runs[-1].day + timedelta(days=1), runs)
    usual: dict[int, date] = {}
    # Letzter ursprünglicher Tag und Zahl der Wochen in Folge, je Art, altem und neuem Wochentag.
    streaks: dict[tuple[PlanKind, int, int], tuple[date, int]] = {}
    for day, row, from_day in moves:
        moved = [run for run in runs if run.day == day and matches(history, run, row.kind)]
        if not moved:
            continue
        usual.update({run.id: from_day for run in moved})
        key = (row.kind, from_day.weekday(), day.weekday())
        last, weeks = streaks.get(key, (from_day, 0))
        weeks = weeks + 1 if from_day - last == timedelta(days=7) else 1
        streaks[key] = (from_day, weeks)
        if weeks < NEW_HABIT_WEEKS:
            continue
        for run in runs:
            counted = usual.get(run.id, run.day)
            if (
                counted <= from_day
                and counted.weekday() == from_day.weekday()
                and matches(history, run, row.kind)
            ):
                usual[run.id] = counted + (day - from_day)
    return [replace(run, usual_day=usual[run.id]) if run.id in usual else run for run in runs]
