"""Die Regeln der Empfehlung. Sie werden von oben geprüft, die erste passende gewinnt.

Gleiche Daten führen immer zur gleichen Empfehlung. Die Begründungen enthalten keine
Namen und Orte, damit sie später an die KI gehen dürfen. Regel 1 aus dem Wiki ("Fühl
mich nicht gut") kommt mit US-08 dazu.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from app.coach.training import LONG_MAX_MINUTES, History, Run
from app.coach.wording import day_text, days_before_text, minutes_text, runs_text

# short ist ein lockerer, kurzer Lauf.
SessionKind = Literal["rest", "short", "easy", "long", "hard"]
RuleId = Literal[
    "too_little_data",
    "running_days_reached",
    "day_after_hard_or_long",
    "volume_increased",
    "long_run_due",
    "hard_run_due",
    "easy",
]

MIN_RUNS, MIN_RUNS_DAYS = 3, 14
# Zusammen mit dem Tag der Empfehlung eine Woche.
WEEK_BEFORE = 6
VOLUME_DAYS, VOLUME_FACTOR = 7, 1.3
COMPARISON_DAYS = 28
COMPARISON_WEEKS = (COMPARISON_DAYS - VOLUME_DAYS) / 7
MIN_LONGEST_FOR_HARD = 40
GOALS_WITH_LONG_RUN = {"half_marathon": "Halbmarathon", "marathon": "Marathon"}

# Alle Dauern in Minuten.
STEP = 5
GENERAL, GENERAL_BEGINNER = (30, 45), (20, 30)
EASY_FACTORS, SHORT_FACTORS, LONG_FACTORS = (0.9, 1.1), (0.6, 0.75), (0.9, 1.05)
SHORT_MINIMUM = (20, 25)
HARD_MINUTES = (40, 45)


@dataclass(frozen=True)
class Runner:
    """Die Angaben aus dem Profil, die in die Regeln eingehen."""

    goal: str
    experience_level: str
    running_days: int

    @property
    def is_beginner(self) -> bool:
        return self.experience_level == "beginner"


@dataclass(frozen=True)
class Session:
    kind: SessionKind
    # Spanne in Minuten, None beim Ruhetag.
    minutes: tuple[int, int] | None = None


REST = Session("rest")


@dataclass(frozen=True)
class Recommendation:
    rule: RuleId
    rule_text: str
    session: Session
    # Höchstens so belastend wie die Empfehlung, die belastendste zuerst.
    alternatives: list[Session]
    facts: list[str]
    used_runs: list[Run]
    # True: zu wenig Daten für eine persönliche Empfehlung.
    is_general: bool = False


def recommend(runner: Runner, history: History, is_today: bool) -> Recommendation:
    """Empfehlung für den Tag der Rückschau. is_today: Ist das heute oder morgen?"""
    checks: list[Callable[[], Recommendation | None]] = [
        lambda: _too_little_data(runner, history),
        lambda: _running_days_reached(runner, history),
        lambda: _day_after_hard_or_long(history, "Gestern" if is_today else "Heute"),
        lambda: _volume_increased(history),
        lambda: _long_run_due(runner, history),
        lambda: _hard_run_due(runner, history),
    ]
    for check in checks:
        if recommendation := check():
            return recommendation
    return _easy(runner, history)


# --- Regeln ---


def _too_little_data(runner: Runner, history: History) -> Recommendation | None:
    runs = history.between(1, MIN_RUNS_DAYS)
    if len(runs) >= MIN_RUNS:
        return None
    return Recommendation(
        rule="too_little_data",
        rule_text="zu wenig Daten für eine persönliche Empfehlung",
        session=Session("easy", GENERAL_BEGINNER if runner.is_beginner else GENERAL),
        alternatives=[REST],
        facts=[
            f"{_since(history, MIN_RUNS_DAYS)}: {runs_text(len(runs))}",
            f"Ab {MIN_RUNS} Läufen in {MIN_RUNS_DAYS} Tagen wird die Empfehlung persönlich.",
        ],
        used_runs=runs,
        is_general=True,
    )


def _running_days_reached(runner: Runner, history: History) -> Recommendation | None:
    runs = history.between(1, WEEK_BEFORE)
    if len(_days(runs)) < runner.running_days:
        return None
    return Recommendation(
        rule="running_days_reached",
        rule_text="geplante Lauftage erreicht",
        session=REST,
        alternatives=[],
        facts=[
            _running_days_fact(runner, history),
            f"Zusammen warst du dabei {minutes_text(history.minutes(1, WEEK_BEFORE))} unterwegs.",
        ],
        used_runs=runs,
    )


def _day_after_hard_or_long(history: History, day_before: str) -> Recommendation | None:
    runs = [run for run in history.between(1, 1) if run.is_hard or history.is_long(run)]
    if not runs:
        return None
    return Recommendation(
        rule="day_after_hard_or_long",
        rule_text="am Tag davor hart oder lang gelaufen",
        session=_short_session(history),
        alternatives=[REST],
        facts=[
            *(
                f"{day_before}: {minutes_text(run.minutes)}, {'hart' if run.is_hard else 'lang'}"
                for run in runs
            ),
            _usual_fact(history),
        ],
        used_runs=runs,
    )


def _volume_increased(history: History) -> Recommendation | None:
    if history.runs[0].day > history.day - timedelta(days=COMPARISON_DAYS):
        return None
    current = history.minutes(1, VOLUME_DAYS)
    average = history.minutes(VOLUME_DAYS + 1, COMPARISON_DAYS) / COMPARISON_WEEKS
    if current <= VOLUME_FACTOR * average:
        return None
    return Recommendation(
        rule="volume_increased",
        rule_text="Umfang deutlich gestiegen",
        session=_short_session(history),
        alternatives=[REST],
        facts=[
            f"{_since(history, VOLUME_DAYS)}: {minutes_text(current)} gelaufen",
            f"In den drei Wochen davor: {minutes_text(average)} pro Woche im Schnitt",
        ],
        used_runs=history.between(1, VOLUME_DAYS),
    )


def _long_run_due(runner: Runner, history: History) -> Recommendation | None:
    if runner.goal not in GOALS_WITH_LONG_RUN:
        return None
    if any(history.is_long(run) for run in history.between(1, WEEK_BEFORE)):
        return None
    return Recommendation(
        rule="long_run_due",
        rule_text="kein langer Lauf in den 6 Tagen davor",
        session=_long_session(history),
        alternatives=[_easy_session(history), *_easier(history)],
        facts=[
            f"Dein Ziel: {GOALS_WITH_LONG_RUN[runner.goal]}",
            f"{_since(history, WEEK_BEFORE)}: kein langer Lauf",
            _longest_fact(history),
        ],
        used_runs=[history.longest],
    )


def _hard_run_due(runner: Runner, history: History) -> Recommendation | None:
    week = history.between(1, WEEK_BEFORE)
    if runner.is_beginner or history.longest.minutes < MIN_LONGEST_FOR_HARD:
        return None
    # Auch ein unklarer Lauf (None) könnte hart gewesen sein.
    if any(run.is_hard is not False for run in week):
        return None
    return Recommendation(
        rule="hard_run_due",
        rule_text="nichts Hartes in den 6 Tagen davor",
        session=Session("hard", HARD_MINUTES),
        alternatives=[_easy_session(history), *_easier(history)],
        facts=[
            _last_hard_fact(history),
            _running_days_fact(runner, history),
            _longest_fact(history),
        ],
        used_runs=_with_last_hard(week, history),
    )


def _easy(runner: Runner, history: History) -> Recommendation:
    week = history.between(1, WEEK_BEFORE)
    has_unknown = any(run.is_hard is None for run in week)
    return Recommendation(
        rule="easy",
        rule_text="lockere Läufe sind die Grundlage",
        session=_easy_session(history),
        alternatives=_easier(history),
        facts=[
            _running_days_fact(runner, history),
            "Nicht alle Läufe lassen sich einordnen, deshalb nichts Hartes."
            if has_unknown
            else _last_hard_fact(history),
            _usual_fact(history),
        ],
        used_runs=_with_last_hard(week, history),
    )


# --- Einheiten ---


def _easy_session(history: History) -> Session:
    low, high = (_rounded(factor * history.usual_minutes) for factor in EASY_FACTORS)
    return Session("easy", _span(low, high))


def _short_session(history: History) -> Session:
    low, high = (
        max(minimum, _rounded(factor * history.usual_minutes))
        for minimum, factor in zip(SHORT_MINIMUM, SHORT_FACTORS)
    )
    return Session("short", _span(low, high))


def _long_session(history: History) -> Session:
    low, high = (factor * history.long_reference for factor in LONG_FACTORS)
    # Aufgerundet, damit auch die untere Grenze danach als langer Lauf zählt.
    low = STEP * math.ceil(low / STEP)
    return Session("long", _span(low, min(_rounded(high), LONG_MAX_MINUTES)))


def _rounded(minutes: float) -> int:
    return STEP * math.floor(minutes / STEP + 0.5)


def _span(low: int, high: int) -> tuple[int, int]:
    return low, max(high, low + STEP)


def _easier(history: History) -> list[Session]:
    """Was leichter ist als der lockere Lauf."""
    short = _short_session(history)
    # Bei kurzen Läufen sind beide gleich lang, dann ist es keine Alternative.
    return [REST] if short.minutes == _easy_session(history).minutes else [short, REST]


# --- Begründungen ---


def _days(runs: list[Run]) -> set[date]:
    return {run.day for run in runs}


def _since(history: History, days: int) -> str:
    return f"Seit {day_text(history.day - timedelta(days=days))}"


def _with_last_hard(runs: list[Run], history: History) -> list[Run]:
    hard = history.last_hard
    return runs if hard is None or hard in runs else [hard, *runs]


def _running_days_fact(runner: Runner, history: History) -> str:
    count = len(_days(history.between(1, WEEK_BEFORE)))
    return f"{_since(history, WEEK_BEFORE)}: {count} von {runner.running_days} Lauftagen"


def _usual_fact(history: History) -> str:
    return f"Deine übliche Dauer in den letzten vier Wochen: {minutes_text(history.median_minutes)}"


def _longest_fact(history: History) -> str:
    longest = history.longest
    return (
        f"Dein längster Lauf in den letzten vier Wochen: {minutes_text(longest.minutes)}, "
        f"{day_text(longest.day)}"
    )


def _last_hard_fact(history: History) -> str:
    hard = history.last_hard
    if hard is None:
        return "Letzte harte Einheit: keine in den letzten vier Wochen erkannt"
    days = (history.day - hard.day).days
    return f"Letzte harte Einheit: {day_text(hard.day)}, {days_before_text(days)}"
