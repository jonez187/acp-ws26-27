"""Die Regeln der Empfehlung. Sie werden von oben geprüft, die erste passende gewinnt.

Gleiche Daten führen immer zur gleichen Empfehlung. Die Begründungen enthalten keine
Namen und Orte, damit sie später an die KI gehen dürfen. Danach passt die Rückmeldung
zum Tag die Empfehlung an (US-08).
"""

import math
from collections.abc import Callable, Collection
from dataclasses import dataclass, replace
from datetime import date, timedelta
from statistics import median_low
from typing import Literal, cast

from app.coach.rhythm import DemandingKind, Habit, Rhythm
from app.coach.workouts import Focus, Workout, next_workout
from app.coach.training import (
    LOOKBACK_DAYS,
    LOOKBACK_WEEKS,
    LONG_MAX_MINUTES,
    History,
    Intervals,
    Run,
)
from app.coach.wording import (
    dates_text,
    day_text,
    days_before_text,
    minutes_text,
    runs_text,
    weekday_text,
)

# short ist ein lockerer, kurzer Lauf.
SessionKind = Literal["rest", "short", "easy", "long", "hard"]
RuleId = Literal[
    "too_little_data",
    "rhythm_rest",
    "running_days_reached",
    "day_after_hard_or_long",
    "volume_increased",
    "moved_forward",
    "goal_long",
    "rhythm_hard",
    "rhythm_long",
    "rhythm_easy",
    "long_run_due",
    "hard_run_due",
    "hard_limit",
    "easy",
    "make_up",
    "hard_offer",
    "unwell",
    "less_time",
]
ProposalKind = Literal["make_up", "offer"]
ProposalChoice = Literal["accept", "decline"]
# Rückmeldung zur Empfehlung eines Tages. fits: Die Empfehlung passt so.
Reaction = Literal["fits", "less_time", "unwell"]

MIN_RUNS, MIN_RUNS_DAYS = 3, 14
# Zusammen mit dem Tag der Empfehlung eine Woche.
WEEK_BEFORE = 6
VOLUME_FACTOR = 1.3
MIN_LONGEST_FOR_HARD = 40
# Höchstens so viele harte Einheiten in 7 Tagen, auch wenn der Rhythmus mehr hat.
MAX_HARD_PER_WEEK = 2
# Harte Einheiten ohne erkannten Rhythmus gibt es erst nach regelmäßigen Wochen.
REGULAR_RUN_DAYS, REGULAR_WEEKS = 2, 3
GOALS_WITH_LONG_RUN = {"half_marathon": "Halbmarathon", "marathon": "Marathon"}
# Harte Einheiten bietet der Coach an, wenn der Rhythmus keine hat: bei diesen Zielen
# jede Woche, sonst alle zwei Wochen. Gezählt wird ab dem Tag davor.
OFFER_GOALS = {"10k", "half_marathon", "marathon"}
OFFER_EVERY_DAYS, OFFER_EVERY_DAYS_OTHERWISE = 6, 13
OFFER_MIN_RUN_DAYS = 3

# Alle Dauern in Minuten.
STEP = 5
GENERAL, GENERAL_SHORT, GENERAL_MIN_LONGEST = (30, 45), (20, 30), 30
EASY_FACTORS, SHORT_FACTORS = (0.9, 1.1), (0.6, 0.75)
SHORT_MINIMUM = (20, 25)
# Um so viel wird der lange Lauf länger als der letzte.
LONG_INCREASE = 5
# Der erste lange Lauf, bezogen auf die Grenze, ab der ein Lauf lang ist.
FIRST_LONG_FACTOR = 1.1
# Bei weniger Zeit ein lockerer Lauf dieser Länge, aber nie länger als geplant.
LESS_TIME = (20, 30)

_KIND_NAMES: dict[SessionKind, str] = {
    "rest": "Ruhetag",
    "short": "kurz und locker",
    "easy": "locker",
    "long": "lang",
    "hard": "hart",
}


@dataclass(frozen=True)
class Session:
    kind: SessionKind
    # Spanne in Minuten, None beim Ruhetag.
    minutes: tuple[int, int] | None = None
    # Nur bei harten Einheiten: Ablauf, Art und Stufe (1 bis 3).
    intervals: Intervals | None = None
    focus: Focus | None = None
    stage: int | None = None


REST = Session("rest")


@dataclass(frozen=True)
class Proposal:
    """Vorschlag, über den in der App entschieden wird.

    make_up: eine ausgefallene Einheit nachholen. offer: heute hart statt locker laufen.
    """

    kind: ProposalKind
    session: Session
    choice: ProposalChoice | None
    # Nur beim Nachholen.
    missed_day: date | None = None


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
    proposal: Proposal | None = None
    # Was statt eines freien Tages im Rhythmus auf Wunsch gelaufen werden darf. Wählen kann
    # es nur die KI nach einem Hinweis zum Tag (US-15).
    on_request: Session | None = None


@dataclass(frozen=True)
class Situation:
    goal: str
    history: History
    rhythm: Rhythm
    # Gilt die Empfehlung für heute oder für morgen?
    is_today: bool

    @property
    def needs_long_run(self) -> bool:
        return self.goal in GOALS_WITH_LONG_RUN

    @property
    def habit(self) -> Habit | None:
        """Gewohnheit an diesem Wochentag, None ohne Rhythmus."""
        return self.rhythm.today if self.rhythm.exists else None

    def has_habit(self, kind: Habit) -> bool:
        return self.rhythm.exists and kind in self.rhythm.habits.values()


def recommend(
    goal: str,
    history: History,
    is_today: bool,
    choice: ProposalChoice | None = None,
    reaction: Reaction | None = None,
    decided_days: Collection[date] = (),
) -> Recommendation:
    """Empfehlung für den Tag der Rückschau.

    choice: Entscheidung zum Vorschlag dieses Tages. reaction: Rückmeldung zum Tag.
    decided_days: Tage, an denen über einen Vorschlag entschieden wurde.
    """
    if reaction == "unwell":
        # Das Befinden geht vor, auch bei zu wenig Daten. Vorgeschlagen wird nichts.
        return _unwell()
    situation = Situation(goal, history, Rhythm(history), is_today)
    recommendation = next(
        found for rule in _RULES if (found := rule(situation)) is not None
    )
    proposal = _proposal(situation, recommendation, choice) or _offer(
        situation, recommendation, choice, decided_days
    )
    if proposal and proposal.choice == "accept":
        recommendation = (_make_up if proposal.kind == "make_up" else _hard_offer)(
            situation, proposal
        )
    elif proposal:
        recommendation = replace(recommendation, proposal=proposal)
    if reaction == "less_time" and recommendation.session.kind != "rest":
        return _less_time(recommendation, situation.is_today)
    return recommendation


# --- Rückmeldung zum Tag ---


def _unwell() -> Recommendation:
    return Recommendation(
        rule="unwell",
        rule_text="dein Befinden geht vor",
        session=REST,
        alternatives=[],
        facts=[
            "Du fühlst dich nicht gut.",
            "Das Training läuft dir nicht weg. Danach geht es wie gewohnt weiter.",
        ],
        used_runs=[],
    )


def less_time_session(planned: Session) -> Session:
    """Was bei weniger Zeit statt der geplanten Einheit gilt. Nicht für Ruhetage."""
    _, planned_high = planned.minutes or LESS_TIME
    # Geplant ist immer mindestens 25 Minuten, die Spanne bleibt also erhalten.
    return Session("short", (LESS_TIME[0], min(LESS_TIME[1], planned_high)))


def _less_time(planned: Recommendation, is_today: bool) -> Recommendation:
    """Ein kurzer lockerer Lauf statt der geplanten Einheit."""
    planned_low, planned_high = planned.session.minutes or LESS_TIME
    return Recommendation(
        rule="less_time",
        rule_text="weniger Zeit",
        session=less_time_session(planned.session),
        alternatives=[REST],
        facts=[
            f"Du hast {'heute' if is_today else 'morgen'} weniger Zeit.",
            f"Geplant war: {_KIND_NAMES[planned.session.kind]}, {planned_low}–{planned_high} min",
        ],
        used_runs=planned.used_runs,
        is_general=planned.is_general,
    )


# --- Regeln ---


def _too_little_data(situation: Situation) -> Recommendation | None:
    history = situation.history
    runs = history.between(1, MIN_RUNS_DAYS)
    if len(runs) >= MIN_RUNS:
        return None
    has_longer_run = any(run.minutes >= GENERAL_MIN_LONGEST for run in history.recent)
    return Recommendation(
        rule="too_little_data",
        rule_text="zu wenig Daten für eine persönliche Empfehlung",
        session=Session("easy", GENERAL if has_longer_run else GENERAL_SHORT),
        alternatives=[REST],
        facts=[
            f"{_since(history, MIN_RUNS_DAYS)}: {runs_text(len(runs))}",
            f"Ab {MIN_RUNS} Läufen in {MIN_RUNS_DAYS} Tagen wird die Empfehlung persönlich.",
        ],
        used_runs=runs,
        is_general=True,
    )


def _rhythm_rest(situation: Situation) -> Recommendation | None:
    if situation.habit != "off":
        return None
    history, habits = situation.history, situation.rhythm.habits
    days = [weekday_text(day) for day in sorted(habits) if habits[day] not in ("off", "mixed")]
    # Frei ist der Tag nur aus Gewohnheit. Nach einem harten oder langen Tag und bei deutlich
    # mehr Umfang braucht es die Pause aber wirklich.
    needs_rest = (
        any(history.is_demanding(run) for run in history.on(1)) or _has_volume_increased(history)
    )
    return Recommendation(
        rule="rhythm_rest",
        rule_text="in deinem Rhythmus ein freier Tag",
        session=REST,
        alternatives=[],
        facts=[
            f"{weekday_text(history.day.weekday())}s läufst du meist nicht.",
            f"Deine üblichen Lauftage: {', '.join(days)}",
        ],
        used_runs=history.between(1, WEEK_BEFORE),
        on_request=None if needs_rest else _short_session(history),
    )


def _running_days_reached(situation: Situation) -> Recommendation | None:
    history = situation.history
    runs = history.between(1, WEEK_BEFORE)
    if situation.habit not in (None, "mixed") or len(_days(runs)) < history.usual_days:
        return None
    return Recommendation(
        rule="running_days_reached",
        rule_text="übliche Lauftage erreicht",
        session=REST,
        alternatives=[],
        facts=[
            _running_days_fact(history),
            f"Zusammen warst du dabei {minutes_text(history.minutes(1, WEEK_BEFORE))} unterwegs.",
        ],
        used_runs=runs,
    )


def _day_after_hard_or_long(situation: Situation) -> Recommendation | None:
    history = situation.history
    runs = [run for run in history.on(1) if history.is_demanding(run)]
    if not runs:
        return None
    # Hart am Samstag, lang am Sonntag: Wer das gewohnt ist, behält es.
    was_long = any(history.is_long(run) for run in runs)
    if situation.habit == "long" and situation.rhythm.after(-1) == "hard" and not was_long:
        return None
    day_before = "Gestern" if situation.is_today else "Heute"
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


def _volume_increased(situation: Situation) -> Recommendation | None:
    history = situation.history
    if not _has_volume_increased(history):
        return None
    return Recommendation(
        rule="volume_increased",
        rule_text="Umfang deutlich gestiegen",
        session=_short_session(history),
        alternatives=[REST],
        facts=[
            f"{_since(history, 7)}: {minutes_text(history.minutes(1, 7))} gelaufen",
            f"In den drei Wochen davor höchstens {minutes_text(_strongest_week(history))} "
            "pro Woche",
        ],
        used_runs=history.between(1, 7),
    )


def _moved_forward(situation: Situation) -> Recommendation | None:
    history, habit = situation.history, situation.habit
    if habit not in ("hard", "long") or not situation.rhythm.was_moved_forward(habit):
        return None
    names = {"hard": "harte", "long": "lange"}
    return Recommendation(
        rule="moved_forward",
        rule_text="diese Einheit hast du schon vorgezogen",
        session=_easy_session(history),
        alternatives=_easier(history),
        facts=[
            f"Deine {names[habit]} Einheit bist du diesmal schon früher gelaufen.",
            _usual_fact(history),
        ],
        used_runs=[run for run in history.between(1, 3) if history.is_demanding(run)],
    )


def _goal_long(situation: Situation) -> Recommendation | None:
    """Das Ziel ergänzt den Rhythmus um einen langen Lauf."""
    history, rhythm = situation.history, situation.rhythm
    if not rhythm.exists or not situation.needs_long_run or situation.has_habit("long"):
        return None
    if rhythm.long_run_weekday() != history.day.weekday() or _has_long_run(history):
        return None
    return Recommendation(
        rule="goal_long",
        rule_text="dein Ziel braucht einen langen Lauf",
        session=_long_session(history),
        alternatives=[_easy_session(history), *_easier(history)],
        facts=[
            f"Dein Ziel: {GOALS_WITH_LONG_RUN[situation.goal]}",
            "In deinem Rhythmus gibt es noch keinen langen Lauf.",
            _usual_fact(history),
        ],
        used_runs=[history.longest],
    )


def _rhythm_hard(situation: Situation) -> Recommendation | None:
    if situation.habit != "hard":
        return None
    history = situation.history
    if _hard_limit_reached(history):
        return _hard_limit(situation)
    workout = next_workout(history)
    return Recommendation(
        rule="rhythm_hard",
        rule_text="in deinem Rhythmus ein harter Tag",
        session=_hard_session(workout),
        alternatives=[_easy_session(history), *_easier(history)],
        facts=[_habit_fact(situation, "hard"), *workout.facts],
        used_runs=_habit_runs(situation, "hard"),
    )


def _hard_limit(situation: Situation) -> Recommendation:
    """Ein harter Tag im Rhythmus, aber die Woche hatte schon genug harte Einheiten."""
    history = situation.history
    hard = [run for run in history.between(1, WEEK_BEFORE) if run.is_hard]
    return Recommendation(
        rule="hard_limit",
        rule_text=f"schon {MAX_HARD_PER_WEEK} harte Einheiten in den 6 Tagen davor",
        session=_easy_session(history),
        alternatives=_easier(history),
        facts=[
            _habit_fact(situation, "hard"),
            f"{_since(history, WEEK_BEFORE)}: {len(hard)} harte Einheiten",
            f"Mehr als {MAX_HARD_PER_WEEK} in 7 Tagen lassen zu wenig Zeit zur Erholung.",
        ],
        used_runs=hard,
    )


def _rhythm_long(situation: Situation) -> Recommendation | None:
    if situation.habit != "long":
        return None
    history = situation.history
    return Recommendation(
        rule="rhythm_long",
        rule_text="in deinem Rhythmus ein langer Tag",
        session=_long_session(history),
        alternatives=[_easy_session(history), *_easier(history)],
        facts=[_habit_fact(situation, "long"), _long_runs_fact(history)],
        used_runs=_habit_runs(situation, "long"),
    )


def _rhythm_easy(situation: Situation) -> Recommendation | None:
    if situation.habit != "easy":
        return None
    history = situation.history
    return Recommendation(
        rule="rhythm_easy",
        rule_text="in deinem Rhythmus ein lockerer Tag",
        session=_easy_session(history),
        alternatives=_easier(history),
        facts=[_habit_fact(situation, "easy"), _usual_fact(history)],
        used_runs=_habit_runs(situation, "easy"),
    )


def _long_run_due(situation: Situation) -> Recommendation | None:
    """Ohne Rhythmus, oder an Tagen ohne feste Art."""
    history = situation.history
    if not situation.needs_long_run or situation.rhythm.exists or _has_long_run(history):
        return None
    return Recommendation(
        rule="long_run_due",
        rule_text="kein langer Lauf in den 6 Tagen davor",
        session=_long_session(history),
        alternatives=[_easy_session(history), *_easier(history)],
        facts=[
            f"Dein Ziel: {GOALS_WITH_LONG_RUN[situation.goal]}",
            f"{_since(history, WEEK_BEFORE)}: kein langer Lauf",
            _long_runs_fact(history) if history.last_long_runs else _usual_fact(history),
        ],
        used_runs=history.last_long_runs or [history.longest],
    )


def _hard_run_due(situation: Situation) -> Recommendation | None:
    """Ohne Rhythmus, oder an Tagen ohne feste Art."""
    history = situation.history
    week = history.between(1, WEEK_BEFORE)
    if situation.has_habit("hard") or history.longest.minutes < MIN_LONGEST_FOR_HARD:
        return None
    regular = _regular_weeks(history)
    if len(regular) < REGULAR_WEEKS:
        return None
    # Auch ein unklarer Lauf (None) könnte hart gewesen sein.
    if any(run.is_hard is not False for run in week):
        return None
    # Vor einem harten oder langen Tag im Rhythmus ist kein Platz.
    if situation.rhythm.exists and situation.rhythm.after(1) in ("hard", "long"):
        return None
    workout = next_workout(history)
    return Recommendation(
        rule="hard_run_due",
        rule_text="nichts Hartes in den 6 Tagen davor",
        session=_hard_session(workout),
        alternatives=[_easy_session(history), *_easier(history)],
        facts=[
            _last_hard_fact(history),
            f"Regelmäßige Wochen: {len(regular)} von {LOOKBACK_WEEKS}",
            *workout.facts,
        ],
        used_runs=_with_last_hard(week, history),
    )


def _easy(situation: Situation) -> Recommendation:
    history = situation.history
    week = history.between(1, WEEK_BEFORE)
    has_unknown = any(run.is_hard is None for run in week)
    return Recommendation(
        rule="easy",
        rule_text="lockere Läufe sind die Grundlage",
        session=_easy_session(history),
        alternatives=_easier(history),
        facts=[
            _running_days_fact(history),
            "Nicht alle Läufe lassen sich einordnen, deshalb nichts Hartes."
            if has_unknown
            else _last_hard_fact(history),
            _usual_fact(history),
        ],
        used_runs=_with_last_hard(week, history),
    )


_RULES: list[Callable[[Situation], Recommendation | None]] = [
    _too_little_data,
    _rhythm_rest,
    _running_days_reached,
    _day_after_hard_or_long,
    _volume_increased,
    _moved_forward,
    _goal_long,
    _rhythm_hard,
    _rhythm_long,
    _rhythm_easy,
    _long_run_due,
    _hard_run_due,
    _easy,
]


# --- Vorschläge: ausgefallene Einheiten nachholen, harte Einheit statt locker ---


def _proposal(
    situation: Situation, recommendation: Recommendation, choice: ProposalChoice | None
) -> Proposal | None:
    """Nachholen passt nur an freien oder lockeren Tagen und mit genug Abstand."""
    history, rhythm = situation.history, situation.rhythm
    if recommendation.rule not in ("rhythm_rest", "rhythm_easy") or rhythm.missed is None:
        return None
    if rhythm.after(1) in ("hard", "long"):
        return None
    if any(history.is_demanding(run) for run in history.on(1)) or _has_volume_increased(history):
        return None
    if rhythm.missed.kind == "hard" and _hard_limit_reached(history):
        return None
    return Proposal(
        kind="make_up",
        session=_session_of_kind(history, rhythm.missed.kind),
        choice=choice,
        missed_day=history.day - timedelta(days=rhythm.missed.days_before),
    )


def _offer(
    situation: Situation,
    recommendation: Recommendation,
    choice: ProposalChoice | None,
    decided_days: Collection[date],
) -> Proposal | None:
    """Eine harte Einheit an einem lockeren Tag, wenn der Rhythmus keine hat."""
    history, rhythm = situation.history, situation.rhythm
    if recommendation.rule != "rhythm_easy" or situation.has_habit("hard"):
        return None
    if history.usual_days < OFFER_MIN_RUN_DAYS or len(_regular_weeks(history)) < REGULAR_WEEKS:
        return None
    if history.longest.minutes < MIN_LONGEST_FOR_HARD:
        return None
    # Nicht direkt neben einem harten oder langen Tag.
    if rhythm.after(-1) in ("hard", "long") or rhythm.after(1) in ("hard", "long"):
        return None
    every = OFFER_EVERY_DAYS if situation.goal in OFFER_GOALS else OFFER_EVERY_DAYS_OTHERWISE
    # Nach einer harten Einheit oder einer Entscheidung erst wieder nach dieser Zeit.
    if any(run.is_hard is not False for run in history.between(1, every)):
        return None
    if any(1 <= (history.day - day).days <= every for day in decided_days):
        return None
    return Proposal(kind="offer", session=_hard_session(next_workout(history)), choice=choice)


def _hard_offer(situation: Situation, proposal: Proposal) -> Recommendation:
    history = situation.history
    workout = next_workout(history)
    every = "jede Woche" if situation.goal in OFFER_GOALS else "alle zwei Wochen"
    return Recommendation(
        rule="hard_offer",
        rule_text="Angebot angenommen: hart statt locker",
        session=proposal.session,
        alternatives=[_easy_session(history), *_easier(history)],
        facts=[
            f"In deinem Rhythmus gibt es keinen harten Tag, daher das Angebot {every}.",
            _last_hard_fact(history),
            *workout.facts,
        ],
        used_runs=_with_last_hard([], history),
        proposal=proposal,
    )


def _make_up(situation: Situation, proposal: Proposal) -> Recommendation:
    history = situation.history
    kind = proposal.session.kind
    missed_day = cast(date, proposal.missed_day)
    facts = [
        f"Ausgefallen: {day_text(missed_day)}, {'hart' if kind == 'hard' else 'lang'}",
        "Am Tag danach steht nichts Hartes oder Langes an.",
    ]
    facts += next_workout(history).facts if kind == "hard" else [_long_runs_fact(history)]
    return Recommendation(
        rule="make_up",
        rule_text="ausgefallene Einheit nachholen",
        session=proposal.session,
        alternatives=[_easy_session(history), *_easier(history)],
        facts=facts,
        used_runs=situation.rhythm.runs_behind(
            missed_day.weekday(), "hard" if kind == "hard" else "long"
        ),
        proposal=proposal,
    )


# --- Einheiten ---


def _session_of_kind(history: History, kind: DemandingKind) -> Session:
    return _hard_session(next_workout(history)) if kind == "hard" else _long_session(history)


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
    threshold = history.long_threshold
    if history.last_long_runs:
        # Vom letzten langen Lauf aus wächst er um LONG_INCREASE. Ein Ausreißer nach oben, etwa
        # ein Wettkampf, zählt höchstens so viel wie der mittlere der letzten plus LONG_INCREASE.
        middle = median_low(run.minutes for run in history.last_long_runs)
        base = min(history.last_long_runs[-1].minutes, middle + LONG_INCREASE)
        low, high = max(base, threshold), base + LONG_INCREASE
    else:
        low, high = threshold, FIRST_LONG_FACTOR * threshold
    # Aufgerundet, damit auch die untere Grenze danach als langer Lauf zählt.
    first = min(STEP * math.ceil(low / STEP), LONG_MAX_MINUTES - STEP)
    return Session("long", _span(first, min(_rounded(high), LONG_MAX_MINUTES)))


def _hard_session(workout: Workout) -> Session:
    low = STEP * math.floor(workout.total_minutes / STEP)
    return Session("hard", _span(low, low), workout.intervals, workout.focus, workout.stage)


def _rounded(minutes: float) -> int:
    return STEP * math.floor(minutes / STEP + 0.5)


def _span(low: int, high: int) -> tuple[int, int]:
    return low, max(high, low + STEP)


def _easier(history: History) -> list[Session]:
    """Was leichter ist als der lockere Lauf."""
    short = _short_session(history)
    # Bei kurzen Läufen sind beide gleich lang, dann ist es keine Alternative.
    return [REST] if short.minutes == _easy_session(history).minutes else [short, REST]


# --- Prüfungen und Begründungen ---


def _days(runs: list[Run]) -> set[date]:
    return {run.day for run in runs}


def _regular_weeks(history: History) -> list[set[date]]:
    return [days for days in map(_days, history.weeks) if len(days) >= REGULAR_RUN_DAYS]


def _hard_limit_reached(history: History) -> bool:
    """Mit einer harten Einheit heute wären es mehr als MAX_HARD_PER_WEEK in 7 Tagen."""
    return sum(1 for run in history.between(1, WEEK_BEFORE) if run.is_hard) >= MAX_HARD_PER_WEEK


def _has_long_run(history: History) -> bool:
    return any(history.is_long(run) for run in history.between(1, WEEK_BEFORE))


def _strongest_week(history: History) -> float:
    """Die meisten Minuten in einer der drei Wochen vor der letzten."""
    return max(sum(run.minutes for run in week) for week in history.weeks[1:])


def _has_volume_increased(history: History) -> bool:
    if history.runs[0].day > history.day - timedelta(days=LOOKBACK_DAYS):
        return False
    return history.minutes(1, 7) > VOLUME_FACTOR * _strongest_week(history)


def _since(history: History, days: int) -> str:
    return f"Seit {day_text(history.day - timedelta(days=days))}"


def _with_last_hard(runs: list[Run], history: History) -> list[Run]:
    hard = history.last_hard
    return runs if hard is None or hard in runs else [hard, *runs]


def _running_days_fact(history: History) -> str:
    count = len(_days(history.between(1, WEEK_BEFORE)))
    return f"{_since(history, WEEK_BEFORE)}: {count} von üblicherweise {history.usual_days} Lauftagen"


def _usual_fact(history: History) -> str:
    return f"Deine übliche Dauer in den letzten vier Wochen: {minutes_text(history.typical_minutes)}"


def _long_runs_fact(history: History) -> str:
    durations = [minutes_text(run.minutes) for run in history.last_long_runs]
    return f"Deine letzten langen Läufe: {', '.join(durations)}"


def _habit_runs(situation: Situation, kind: Habit) -> list[Run]:
    return situation.rhythm.runs_behind(situation.history.day.weekday(), kind)


def _habit_fact(situation: Situation, kind: Habit) -> str:
    names = {"hard": "hart", "long": "lang", "easy": "locker"}
    weekday = weekday_text(situation.history.day.weekday())
    days = sorted(_days(_habit_runs(situation, kind)))
    return f"{weekday}s meist {names[kind]}: {dates_text(days)}"


def _last_hard_fact(history: History) -> str:
    hard = history.last_hard
    if hard is None:
        return "Letzte harte Einheit: keine in den letzten vier Wochen erkannt"
    days = (history.day - hard.day).days
    return f"Letzte harte Einheit: {day_text(hard.day)}, {days_before_text(days)}"
