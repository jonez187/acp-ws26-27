"""Welche harte Einheit als Nächstes dran ist (US-17).

Schwelle und VO2max wechseln sich ab, begonnen wird mit Schwelle. Jede Art hat drei
Stufen. Eine Stufe höher geht es, wenn die vorige Einheit dieser Art gelaufen wurde,
eine zurück nach mehr als zwei Wochen ohne harte Einheit. Eigene Intervalle auf der
höchsten Stufe bleiben, wie sie sind. Auf Wunsch geht auch die andere Art, auf ihrer eigenen
Stufe (US-29).
"""

from dataclasses import dataclass

from app.coach.training import Focus, History, Intervals, Run
from app.coach.wording import day_text

STAGES: dict[Focus, list[Intervals]] = {
    "threshold": [Intervals(3, 300, 120), Intervals(3, 360, 120), Intervals(3, 480, 120)],
    "vo2max": [Intervals(4, 120, 120), Intervals(4, 180, 180), Intervals(4, 240, 180)],
}
FOCUS_NAMES: dict[Focus, str] = {"threshold": "Schwelle", "vo2max": "VO2max"}
# Ab dieser Länge eines Abschnitts sind es Schwellen-, darunter VO2max-Intervalle, wenn es
# der Puls nicht genauer zeigt (US-34).
THRESHOLD_MIN_WORK_S = 300
# So weit zurück zählen frühere harte Einheiten.
MEMORY_DAYS = 56
# Nach so vielen Tagen ohne harte Einheit geht es eine Stufe zurück.
STEP_DOWN_AFTER_DAYS = 14
WARM_UP_AND_COOL_DOWN = 20
# Längere eigene Intervalle werden durch die höchste Stufe ersetzt.
MAX_MINUTES = 75


@dataclass(frozen=True)
class Workout:
    focus: Focus
    # 1 bis 3.
    stage: int
    intervals: Intervals
    # Zwei Begründungen ohne Namen und Orte.
    facts: list[str]
    # Die Art, die im Wechsel als Nächstes dran ist. Weicht focus davon ab, ist es ein Wunsch.
    due: Focus

    @property
    def total_minutes(self) -> float:
        return total_minutes(self.intervals)


def total_minutes(intervals: Intervals) -> float:
    seconds = intervals.count * intervals.work_s + (intervals.count - 1) * intervals.rest_s
    return WARM_UP_AND_COOL_DOWN + seconds / 60


def focus_of(intervals: Intervals) -> Focus:
    return "threshold" if intervals.work_s >= THRESHOLD_MIN_WORK_S else "vo2max"


def _focus_of_run(run: Run) -> Focus:
    assert run.intervals
    return run.focus or focus_of(run.intervals)


def stage_of(intervals: Intervals, focus: Focus | None = None) -> int:
    """Die höchste Stufe, deren Abschnitte nicht länger sind, mindestens 1."""
    works = [stage.work_s for stage in STAGES[focus or focus_of(intervals)]]
    return max(1, sum(work <= intervals.work_s for work in works))


def intervals_text(intervals: Intervals) -> str:
    """4 × 4 min, 6 × 2,5 min, 10 × 90 s"""
    work = intervals.work_s
    span = f"{work} s" if work < 120 else f"{work / 60:g} min".replace(".", ",")
    return f"{intervals.count} × {span}"


def other_focus(focus: Focus) -> Focus:
    return "vo2max" if focus == "threshold" else "threshold"


def next_workout(history: History, wished: Focus | None = None) -> Workout:
    """Die nächste harte Einheit. wished: eine Art auf Wunsch, sonst die im Wechsel."""
    hard = [run for run in history.between(1, MEMORY_DAYS) if run.is_hard]
    known = [run for run in hard if run.intervals]
    if not known:
        due: Focus = "threshold"
        focus = wished or due
        stage, facts = 1, ["Noch keine Intervalle erkannt, daher der Einstieg"]
        same_last: Run | None = None
    else:
        last = known[-1]
        assert last.intervals
        last_focus = _focus_of_run(last)
        due = other_focus(last_focus)
        focus = wished or due
        same = [run for run in known if _focus_of_run(run) == focus]
        same_last = same[-1] if same else None
        if same_last and same_last.intervals:
            previous = stage_of(same_last.intervals, focus)
            stage = min(previous + 1, len(STAGES[focus]))
            facts = [
                f"Zuletzt {FOCUS_NAMES[focus]}: {intervals_text(same_last.intervals)}, "
                f"{day_text(same_last.day)}"
            ]
        else:
            stage = stage_of(last.intervals, last_focus)
            facts = [
                f"Zuletzt {FOCUS_NAMES[last_focus]}: {intervals_text(last.intervals)}, "
                f"{day_text(last.day)}"
            ]

    stepped_down = bool(hard) and (history.day - hard[-1].day).days > STEP_DOWN_AFTER_DAYS
    if stepped_down and stage > 1:
        stage -= 1
        facts.append("Mehr als zwei Wochen ohne harte Einheit, daher etwas leichter")

    intervals = STAGES[focus][stage - 1]
    # Wer auf der höchsten Stufe eigene Intervalle läuft, behält sie.
    own = same_last.intervals if same_last else None
    if own and stage_of(own, focus) == stage == len(STAGES[focus]):
        if total_minutes(own) <= MAX_MINUTES:
            intervals = own
    level = f"Diesmal {FOCUS_NAMES[focus]}"
    if focus != due:
        level += f" auf Wunsch, im Wechsel wäre {FOCUS_NAMES[due]} dran"
    return Workout(focus, stage, intervals, [level, *facts], due)
