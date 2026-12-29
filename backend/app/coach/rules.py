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

from app.coach.planned import (
    Plan,
    PlanKind,
    PlannedDay,
    matches,
    plan_kind,
    single_added_run,
)
from app.coach.pauses import (
    COMEBACK_DAYS,
    EASY_RUNS,
    LONGEST_SHORT_PAUSE,
    ONE_DAY,
    PAUSE_DAYS,
    Break,
)
from app.coach.rhythm import BREAK_DAYS, DemandingKind, Habit, Rhythm
from app.coach.workouts import FOCUS_NAMES, Focus, Workout, next_workout, other_focus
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
    "comeback",
    "too_little_data",
    "after_pause",
    "rhythm_rest",
    "free_day_after_break",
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
    "planned",
    "unwell",
    "less_time",
]
ProposalKind = Literal["make_up", "offer", "short"]
ProposalChoice = Literal["accept", "decline"]
PlanLevel = Literal["fits", "not_ideal", "impossible"]
# Rückmeldung zur Empfehlung eines Tages. fits: Die Empfehlung passt so.
Reaction = Literal["fits", "less_time", "unwell"]

MIN_RUNS, MIN_RUNS_DAYS = 3, 14
# Zusammen mit dem Tag der Empfehlung eine Woche.
WEEK_BEFORE = 6
# So viele Läufe zeigt "Warum gerade das?" für eine Gewohnheit, die neuesten zuerst gezählt.
HABIT_RUNS_SHOWN = 4
VOLUME_FACTOR = 1.3
MIN_LONGEST_FOR_HARD = 40
# Höchstens so viele harte Einheiten in 7 Tagen, auch wenn der Rhythmus mehr hat.
MAX_HARD_PER_WEEK = 2
# Hart auf Wunsch frühestens so viele Tage nach der letzten harten Einheit.
WISH_HARD_GAP = 3
# Ein langer Lauf auf Wunsch: höchstens so viele Tage vor dem langen Tag und frühestens so
# viele Tage nach dem letzten langen Lauf.
WISH_LONG_AHEAD, WISH_LONG_GAP = 2, 5
# Wären mit einer zweiten harten Einheit in 7 Tagen mehr als dieser Anteil der Läufe hart, geht
# sie auf Wunsch, ist aber nicht ideal.
WISH_HARD_SHARE = 1 / 3
# Nach einer langen Pause dauert der Wiedereinstieg drei Wochen ab dem ersten Lauf danach, mit
# diesem Anteil der Dauer von vor der Pause je Woche. Nach kürzeren gemeldeten Pausen gilt der
# erste Anteil in der ersten Hälfte (US-38), siehe app/coach/pauses.py.
COMEBACK_SHARES = (2 / 3, 5 / 6, 1.0)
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
# Um so viel wird der lange Lauf länger als der letzte, solange er höchstens dieses Vielfache
# der üblichen Dauer erreicht. Länger wird er erst, wenn die lockeren Läufe mitwachsen.
LONG_INCREASE = 5
LONG_MAX_FACTOR = 2.5
# Für Halbmarathon und Marathon werden die lockeren Läufe um so viel länger, wenn die übliche
# Dauer in den GROWTH_DAYS davor nicht schon so viel gewachsen ist, höchstens bis GROWTH_MAX.
EASY_GROWTH, GROWTH_DAYS, GROWTH_MAX = 5, 21, 70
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

_PLAN_NAMES: dict[PlanKind, str] = {
    "rest": "Pause",
    "easy": "ein lockerer Lauf",
    "long": "ein langer Lauf",
    "hard": "eine harte Einheit",
}
_MOVED_NAMES: dict[PlanKind, str] = {
    "rest": "die Pause",
    "easy": "den lockeren Lauf",
    "long": "den langen Lauf",
    "hard": "die harte Einheit",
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
    short: nach einem harten oder langen Tag kurz und locker statt Pause (US-30).
    """

    kind: ProposalKind
    session: Session
    choice: ProposalChoice | None
    # Nur beim Nachholen.
    missed_day: date | None = None


@dataclass(frozen=True)
class Caution:
    """Geht auf Wunsch, ist aber nicht ideal. Die Einheit bleibt ein Vorschlag (US-27)."""

    session: Session
    # Was dagegen spricht, für die KI.
    reason: str


@dataclass(frozen=True)
class Limit:
    """Geht auch auf Wunsch nicht, mit dem Grund für die KI. short: ein Lauf am freien Tag."""

    kind: Literal["short", "long", "hard"]
    reason: str


@dataclass(frozen=True)
class Move:
    """Ein Wunsch, der die nächste Einheit dieser Art vorzieht. An ihrem Tag empfehlen die Regeln
    danach Pause oder locker (siehe _day_after_hard_or_long und _moved_forward)."""

    kind: Literal["long", "hard"]
    day: date


@dataclass(frozen=True)
class PlanFit:
    """Wie gut eine Einheit an einen Tag passt (US-33)."""

    session: Session
    level: PlanLevel = "fits"
    # Was dagegen spricht. None, wenn sie passt.
    reason: str | None = None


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
    # Wünsche an den Coach in drei Stufen (US-15, US-27). Was passt, darf die KI nach einem
    # Hinweis zum Tag wählen: an einem freien Tag ein kurzer Lauf, hart oder ein vorgezogener
    # langer Lauf.
    on_request: tuple[Session, ...] = ()
    # Geht, ist aber nicht ideal. Das darf sie nur vorschlagen.
    with_caution: tuple[Caution, ...] = ()
    # Geht nicht.
    wish_limits: tuple[Limit, ...] = ()
    # Welcher Wunsch eine Einheit vorzieht, und von welchem Tag.
    moves: tuple[Move, ...] = ()
    # Welche Art Intervalle im Wechsel als Nächstes dran ist. Auf Wunsch geht auch die andere.
    due_focus: Focus | None = None
    # Warum die eigene Planung für diesen Tag nicht mehr geht (US-33). None, wenn sie gilt oder
    # es keine gibt.
    plan_problem: str | None = None


@dataclass(frozen=True)
class Situation:
    goal: str
    history: History
    rhythm: Rhythm
    # Gilt die Empfehlung für heute oder für morgen?
    is_today: bool

    @property
    def planned(self) -> PlannedDay | None:
        """Eigene Planung für diesen Tag."""
        return self.rhythm.plan.get(self.history.day)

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
    plan: Plan | None = None,
) -> Recommendation:
    """Empfehlung für den Tag der Rückschau.

    choice: Entscheidung zum Vorschlag dieses Tages. reaction: Rückmeldung zum Tag.
    decided_days: Tage, an denen über einen Vorschlag entschieden wurde. plan: eigene Planung,
    siehe planned.active_plan.
    """
    if reaction == "unwell":
        # Das Befinden geht vor, auch bei zu wenig Daten. Vorgeschlagen wird nichts.
        return _unwell(history)
    situation = Situation(goal, history, Rhythm(history, plan or {}), is_today)
    situation, recommendation = _decide(situation, choice, decided_days)
    recommendation = _with_wishes(situation, recommendation)
    if recommendation.rule == "day_after_hard_or_long" and recommendation.session == REST:
        recommendation = _short_after(situation, recommendation, choice)
    if reaction == "less_time" and recommendation.session.kind != "rest":
        return _less_time(recommendation, situation.is_today)
    return recommendation


def expected_session(
    goal: str, history: History, decided_days: Collection[date], plan: Plan
) -> Session:
    """Was recommend für einen kommenden Tag empfiehlt, ohne Wünsche abzuwägen."""
    situation = Situation(goal, history, Rhythm(history, plan), True)
    return _decide(situation, None, decided_days)[1].session


def _decide(
    situation: Situation, choice: ProposalChoice | None, decided_days: Collection[date]
) -> tuple[Situation, Recommendation]:
    """Die Regel des Tages mit Vorschlag und eigener Planung. Geht die Planung für diesen Tag
    nicht mehr, fehlt sie in der Situation danach."""
    recommendation = _with_growth(situation, _first_rule(situation))
    fit = None
    if situation.planned:
        fit = _fit(situation, recommendation, situation.planned)
        if fit.level == "impossible":
            return _without_plan(situation, choice, decided_days, fit)
    proposal = None
    # Einen selbst geplanten Tag stellt kein Vorschlag infrage.
    if not (situation.planned and situation.planned.is_own):
        proposal = _proposal(situation, recommendation, choice) or _offer(
            situation, recommendation, choice, decided_days
        )
    if proposal and proposal.choice == "accept":
        recommendation = (_make_up if proposal.kind == "make_up" else _hard_offer)(
            situation, proposal
        )
    elif proposal:
        recommendation = replace(recommendation, proposal=proposal)
    if fit and not (proposal and proposal.choice == "accept"):
        recommendation = _with_plan(situation, recommendation, fit)
    return situation, _with_high_pulse(situation, recommendation)


def _first_rule(situation: Situation) -> Recommendation:
    return next(found for rule in _RULES if (found := rule(situation)) is not None)


def _short_after(
    situation: Situation, recommendation: Recommendation, choice: ProposalChoice | None
) -> Recommendation:
    """Nach einem harten oder langen Tag erst einmal Pause, ein kurzer Lauf geht auf Wunsch.
    Läuft die Person an diesem Wochentag sonst, lässt er sich direkt wählen (US-30).
    Das gilt auch ohne festen Wochenrhythmus, es zählt nur dieser Wochentag."""
    short = next((s for s in recommendation.on_request if s.kind == "short"), None)
    if short is None:
        return recommendation
    can_choose = situation.rhythm.today != "off"
    proposal = Proposal(kind="short", session=short, choice=choice) if can_choose else None
    if proposal is None or choice != "accept":
        fact = "Wenn du trotzdem laufen möchtest, geht ein kurzer lockerer Lauf."
        return replace(recommendation, facts=[*recommendation.facts, fact], proposal=proposal)
    weekday = weekday_text(situation.history.day.weekday())
    accepted = replace(
        recommendation,
        rule_text="am Tag davor hart oder lang gelaufen, kurzer Lauf gewählt",
        session=short,
        alternatives=[REST],
        facts=[*recommendation.facts, f"{weekday}s läufst du meist, deshalb kurz und locker."],
        proposal=proposal,
    )
    # Was auf Wunsch noch geht, richtet sich jetzt nach dem kurzen Lauf.
    return _with_wishes(situation, accepted)


# --- Steigerung für Halbmarathon und Marathon ---


def _with_growth(situation: Situation, recommendation: Recommendation) -> Recommendation:
    """Lockere Läufe etwas länger, wenn die übliche Dauer in den GROWTH_DAYS davor nicht
    gewachsen ist."""
    history = situation.history
    if situation.goal not in GOALS_WITH_LONG_RUN or recommendation.session.kind != "easy":
        return recommendation
    if recommendation.rule in ("comeback", "too_little_data", "after_pause") or not history.runs:
        return recommendation
    earlier_day = history.day - timedelta(days=GROWTH_DAYS)
    # In einer Pause wächst nichts, das holt der Coach danach nicht sofort auf.
    if any(found.until > earlier_day for found in history.breaks):
        return recommendation
    earlier = [run for run in history.runs if run.day < earlier_day]
    # Ohne genug Daten von damals ist kein Vergleich möglich.
    if not earlier or history.runs[0].day > earlier_day - timedelta(days=LOOKBACK_DAYS):
        return recommendation
    usual = history.usual_minutes
    if usual + EASY_GROWTH > GROWTH_MAX:
        return recommendation
    if usual - History(earlier_day, earlier).usual_minutes >= EASY_GROWTH:
        return recommendation
    low, high = recommendation.session.minutes or (0, 0)
    session = replace(recommendation.session, minutes=(low + EASY_GROWTH, high + EASY_GROWTH))
    fact = f"Für dein Ziel {EASY_GROWTH} Minuten länger als üblich"
    # Höchstens vier Punkte.
    facts = [*recommendation.facts, fact][:4]
    return replace(recommendation, session=session, facts=facts)


# --- Eigene Planung (US-33) ---


def plan_fit(goal: str, history: History, plan: Plan) -> PlanFit:
    """Wie gut die Planung für den Tag der Rückschau passt. Er muss in plan stehen."""
    situation = Situation(goal, history, Rhythm(history, plan), True)
    assert situation.planned
    recommendation = _with_growth(situation, _first_rule(situation))
    return _fit(situation, recommendation, situation.planned)


def nominal_minutes(history: History) -> dict[PlanKind, float]:
    """Übliche Minuten je Art, um den Umfang mehrerer Tage zu vergleichen."""
    sessions = {
        "easy": _easy_session(history),
        "long": _long_session(history),
        "hard": _hard_session(next_workout(history)),
    }
    return {
        "rest": 0.0,
        **{kind: sum(session.minutes or ()) / 2 for kind, session in sessions.items()},
    }


def _fit(situation: Situation, recommendation: Recommendation, planned: PlannedDay) -> PlanFit:
    """Was die Regeln selbst empfehlen, passt immer. Ob der Umfang aller geplanten Tage passt,
    prüft app/coach/planning.py."""
    history, kind = situation.history, planned.kind
    if kind == "rest":
        return PlanFit(REST)
    if kind == plan_kind(recommendation.session.kind):
        return PlanFit(recommendation.session)
    session = _session_for(situation, recommendation, kind)
    problem = _plan_problem(situation, recommendation, kind)
    if problem:
        return PlanFit(session, "impossible", problem)
    if kind == "hard" and _has_added_hard(situation) and _hard_share_concern(history):
        weekday = weekday_text(history.day.weekday())
        text = f"Mit der harten Einheit am {weekday} wäre mehr als ein Drittel deiner Läufe hart."
        return PlanFit(session, "not_ideal", text)
    return PlanFit(session)


def _has_added_hard(situation: Situation) -> bool:
    """Ob an dem Tag oder kurz davor eine harte Einheit dazukam. Eine vom Coach vorgeschlagene oder
    verschobene ist keine zusätzliche."""
    days = (situation.history.day - timedelta(days=ago) for ago in range(WEEK_BEFORE + 1))
    rows = (situation.rhythm.plan.get(day) for day in days)
    return any(
        row and row.kind == "hard" and row.coach_kind != "hard" and not row.from_day for row in rows
    )


def _session_for(
    situation: Situation, recommendation: Recommendation, kind: PlanKind
) -> Session:
    history = situation.history
    if kind == "hard":
        return _hard_session(next_workout(history))
    if kind == "long":
        return _long_session(history)
    if any(history.is_demanding(run) for run in history.on(1)):
        return _short_session(history)
    if easing := _easing(history):
        return _easing_session(history, easing)
    easy = replace(recommendation, session=_easy_session(history))
    return _with_growth(situation, easy).session


def _plan_problem(
    situation: Situation, recommendation: Recommendation, kind: PlanKind
) -> str | None:
    """Warum ein Lauf dieser Art an diesem Tag nicht geht. Dieselben Grenzen wie bei Wünschen,
    aber gemessen an den geplanten Tagen statt am üblichen Rhythmus. Die Gründe nennen die Tage,
    denn liegen kann es auch an einem anderen als dem, der geändert wurde."""
    history, rule = situation.history, recommendation.rule
    weekday = weekday_text(history.day.weekday())
    if rule == "too_little_data":
        return f"Dafür sind es noch zu wenige Läufe in den {MIN_RUNS_DAYS} Tagen davor."
    if rule == "comeback":
        if recommendation.session == REST:
            return recommendation.facts[-1]
        return "Nach deiner Pause sind die ersten drei Wochen nur locker."
    if easing := _easing(history):
        if kind in ("hard", "long"):
            return _easing_limit(easing)
        if problem := _easing_rest(history, easing):
            return problem
    if (
        recommendation.session == REST
        and len(_days(history.between(1, WEEK_BEFORE))) == WEEK_BEFORE
    ):
        return f"Am {weekday} wäre es der siebte Lauftag in Folge."
    if kind == "hard":
        if _hard_limit_reached(history):
            return f"Am {weekday} wäre es die dritte harte Einheit in 7 Tagen."
        if problem := _hard_problem(history):
            return _clash(history, kind) or problem
        # Was am nächsten Tag nur üblich ist, passt sich an. Fällt es dadurch aus, sagt es
        # app/coach/planning.py.
        tomorrow_day = history.day + timedelta(days=1)
        tomorrow = situation.rhythm.plan.get(tomorrow_day)
        if tomorrow and tomorrow.kind == "long":
            return _clash_text("hard", history.day, "long", tomorrow_day)
    if kind == "long":
        problem = _recent_hard_problem(history, 1) or _recent_long_problem(history)
        return problem and (_clash(history, kind) or problem)
    return None


def _clash(history: History, kind: PlanKind) -> str | None:
    """Welche harte oder lange Einheit davor zu nah an dem Tag liegt."""
    # Zwischen hart und lang fehlt nur dann etwas, wenn sie direkt aufeinander folgen.
    gaps = {"hard": 2, "long": 2, kind: WISH_HARD_GAP if kind == "hard" else WISH_LONG_GAP}
    for run in reversed(history.between(1, WEEK_BEFORE)):
        days = (history.day - run.day).days
        if run.is_hard and days < gaps["hard"]:
            return _clash_text("hard", run.day, kind, history.day)
        if history.is_long(run) and days < gaps["long"]:
            return _clash_text("long", run.day, kind, history.day)
        if run.is_hard is None and days < gaps["hard"]:
            weekday = weekday_text(run.day.weekday())
            return f"Dein Lauf am {weekday} könnte hart gewesen sein, das ist zu nah."
    return None


def _clash_text(first: PlanKind, first_day: date, second: PlanKind, second_day: date) -> str:
    before, after = weekday_text(first_day.weekday()), weekday_text(second_day.weekday())
    if first == second:
        name = "harten Einheiten" if first == "hard" else "langen Läufe"
        return f"Deine {name} am {before} und {after} liegen zu nah beieinander."
    names = {"hard": "der harten Einheit", "long": "dem langen Lauf"}
    return (
        f"Zwischen {names[first]} am {before} und {names[second]} am {after} "
        "fehlt ein Tag Pause."
    )


def _without_plan(
    situation: Situation,
    choice: ProposalChoice | None,
    decided_days: Collection[date],
    fit: PlanFit,
) -> tuple[Situation, Recommendation]:
    """Die normale Empfehlung, mit einem Satz, warum die Planung nicht mehr geht."""
    rhythm = situation.rhythm
    others = {day: row for day, row in rhythm.plan.items() if day != situation.history.day}
    situation = replace(situation, rhythm=Rhythm(situation.history, others))
    situation, recommendation = _decide(situation, choice, decided_days)
    problem = f"Geplant war {_PLAN_NAMES[plan_kind(fit.session.kind)]}, das passt nicht mehr."
    problem = f"{problem} {fit.reason}"
    # Höchstens vier Punkte.
    facts = [problem, *recommendation.facts][:4]
    return situation, replace(recommendation, facts=facts, plan_problem=problem)


def _with_plan(
    situation: Situation, recommendation: Recommendation, fit: PlanFit
) -> Recommendation:
    """Die geplante Einheit als Empfehlung. Empfehlen die Regeln an einem Tag, der nicht geändert
    wurde, dasselbe, bleibt ihre Begründung."""
    history, planned, session = situation.history, situation.planned, fit.session
    assert planned
    if not planned.is_own and session == recommendation.session:
        return recommendation
    weekday = weekday_text(history.day.weekday())
    moved_to = next(
        (day for day, row in situation.rhythm.plan.items() if row.from_day == history.day), None
    )
    if not planned.is_own:
        facts = ["So stand der Tag in deiner Woche, als du sie geplant hast."]
    elif planned.from_day:
        name = _MOVED_NAMES[planned.kind]
        origin = weekday_text(planned.from_day.weekday())
        facts = [f"Du hast {name} von {origin} auf {weekday} gelegt."]
    elif planned.kind == "rest" and moved_to:
        name = _MOVED_NAMES[planned.coach_kind]
        facts = [f"Du hast {name} auf {weekday_text(moved_to.weekday())} gelegt."]
    else:
        own, coach = _PLAN_NAMES[planned.kind], _PLAN_NAMES[planned.coach_kind]
        facts = [f"Du hast für {weekday} {own} geplant, der Vorschlag war {coach}."]
    if fit.reason:
        facts.append(f"Dagegen spricht: {fit.reason}")
    used_runs: list[Run] = []
    if session.kind == "hard":
        facts.extend(next_workout(history).facts)
        used_runs = [history.last_hard] if history.last_hard else []
    elif session.kind == "long":
        facts.append(_long_runs_fact(history) if history.last_long_runs else _usual_fact(history))
        used_runs = history.last_long_runs
    elif session.kind == "short":
        facts.append("Am Tag nach einem harten oder langen Lauf kurz und locker.")
        used_runs = [run for run in history.on(1) if history.is_demanding(run)]
    elif session.kind == "easy":
        facts.append(_usual_fact(history))
    lighter = _easier(history)
    alternatives = {
        "rest": [],
        "short": [REST],
        "easy": lighter,
        "long": [_easy_session(history), *lighter],
        "hard": [_easy_session(history), *lighter],
    }[session.kind]
    return Recommendation(
        rule="planned",
        rule_text="von dir so geplant" if planned.is_own else "aus deiner geplanten Woche",
        session=session,
        alternatives=alternatives,
        # Höchstens vier Punkte.
        facts=facts[:4],
        used_runs=used_runs,
    )


# --- Hoher Puls beim gewöhnlichen Laufen (US-34) ---


def _with_high_pulse(situation: Situation, recommendation: Recommendation) -> Recommendation:
    """Ein Rat, wenn die meisten Läufe hart waren, ohne sich von den übrigen abzuheben."""
    if recommendation.session.kind not in ("short", "easy", "long"):
        return recommendation
    runs = situation.history.recent
    strenuous = [run for run in runs if run.is_hard and not run.is_hard_training]
    if len(strenuous) * 2 <= len(runs):
        return recommendation
    fact = "Dein Puls ist bei den meisten Läufen hoch. Lauf langsamer oder mach Gehpausen."
    # Höchstens vier Punkte.
    return replace(recommendation, facts=[*recommendation.facts[:3], fact])


# --- Auf Wunsch (US-15, US-27) ---


def _with_wishes(situation: Situation, recommendation: Recommendation) -> Recommendation:
    """Ordnet ein, was jemand stattdessen wollen könnte: passt, geht mit Einschränkung oder
    geht nicht. Für alles, was nicht geht, steht der Grund dabei."""
    history, proposal = situation.history, recommendation.proposal
    planned = recommendation.session.kind
    # Ein offener Vorschlag steht ohnehin zur Wahl.
    covered = {planned, proposal.session.kind if proposal else planned}
    blocked = _nothing_on_request(situation, recommendation)
    easing = _easing(history)
    # Nach einer Pause geht ein lockerer Lauf eher als etwas Hartes oder Langes.
    demanding_blocked = blocked or (_easing_limit(easing) if easing else None)
    # Auf Wunsch nie der siebte Lauftag in Folge. Den langen Lauf vorzuziehen geht trotzdem, er
    # kommt nicht dazu, sondern tauscht den Tag.
    extra_blocked = blocked
    if planned == "rest" and len(_days(history.between(1, WEEK_BEFORE))) == WEEK_BEFORE:
        extra_blocked = blocked or f"In den {WEEK_BEFORE} Tagen davor warst du jeden Tag laufen."
    wishes: list[Session] = []
    cautions: list[Caution] = []
    limits: list[Limit] = []
    moves: list[Move] = []

    # Ist schon eine harte Einheit geplant oder angeboten, geht auch die andere Art (US-29).
    planned_hard = next(
        (s for s in (recommendation.session, proposal and proposal.session) if s and s.kind == "hard"),
        None,
    )
    if planned_hard and planned_hard.focus and not demanding_blocked:
        wishes.append(_hard_session(next_workout(history, other_focus(planned_hard.focus))))
    if planned == "rest":
        if extra_blocked:
            limits.append(Limit("short", extra_blocked))
        else:
            wishes.append(_short_session(history))
    if "hard" not in covered:
        problem = demanding_blocked or extra_blocked or _hard_wish_problem(situation, planned)
        # Die Art im Wechsel zuerst, dann die andere.
        due = next_workout(history)
        sessions = [_hard_session(due), _hard_session(next_workout(history, other_focus(due.focus)))]
        moved = _moved_day(situation, "hard")
        if problem:
            limits.append(Limit("hard", problem))
        elif concern := _hard_wish_concern(history, planned, moved is not None):
            cautions.extend(Caution(session, concern) for session in sessions)
        else:
            wishes.extend(sessions)
        if not problem and moved:
            moves.append(Move("hard", moved))
    if "long" not in covered:
        problem = demanding_blocked or _long_wish_problem(situation)
        session = _long_session(history)
        if problem:
            limits.append(Limit("long", problem))
        elif planned == "hard":
            cautions.append(Caution(session, "Die harte Einheit fällt dafür an diesem Tag aus."))
        else:
            wishes.append(session)
        if not problem and (moved := _moved_day(situation, "long")):
            moves.append(Move("long", moved))
    return replace(
        recommendation,
        on_request=tuple(wishes),
        with_caution=tuple(cautions),
        wish_limits=tuple(limits),
        moves=tuple(moves),
        due_focus=next_workout(history).due,
    )


def _nothing_on_request(situation: Situation, recommendation: Recommendation) -> str | None:
    """Warum heute gar nichts Zusätzliches oder Anstrengendes geht, None wenn doch."""
    history, rule = situation.history, recommendation.rule
    if rule == "comeback":
        if recommendation.session.kind == "rest":
            return recommendation.facts[-1]
        return "Nach deiner Pause sind die ersten drei Wochen nur locker."
    if rule == "too_little_data":
        return f"Dafür sind es noch zu wenige Läufe in den {MIN_RUNS_DAYS} Tagen davor."
    if (easing := _easing(history)) and (reason := _easing_rest(history, easing)):
        return reason
    if has_volume_increased(history, situation.rhythm.plan):
        return "Du bist in den 7 Tagen davor deutlich mehr gelaufen als in den Wochen davor."
    if recommendation.session.kind != "rest":
        return None
    # An freien Tagen kommt ein Lauf dazu, höchstens einer mehr als die Lauftage der Wochen
    # davor. Die laufende Woche zählt dafür nicht, sonst höbe jeder Wunsch die Grenze an.
    days = len(_days(history.between(1, WEEK_BEFORE)))
    ran = f"In den {WEEK_BEFORE} Tagen davor warst du schon an {days} Tagen laufen, "
    weeks = range(1, LOOKBACK_WEEKS)
    if days > max(history.most_days(7 * week + 1, 7 * week + 7) for week in weeks):
        return f"{ran}öfter als sonst in einer Woche."
    if rule == "running_days_reached":
        return f"{ran}das ist so oft wie üblich."
    return None


def _hard_wish_problem(situation: Situation, planned: SessionKind) -> str | None:
    """Hart auf Wunsch: genug Grundlage, Abstand zur letzten und zur nächsten harten Einheit,
    höchstens MAX_HARD_PER_WEEK in 7 Tagen, kein langer Lauf am Tag davor oder danach. Für
    Halbmarathon und Marathon nicht statt des langen Laufs."""
    if problem := _hard_problem(situation.history):
        return problem
    if planned == "long" and situation.needs_long_run:
        goal = GOALS_WITH_LONG_RUN[situation.goal]
        return f"Für dein Ziel {goal} ist der lange Lauf wichtiger, und der steht an diesem Tag an."
    if situation.rhythm.tomorrow == "long":
        return "Sie käme direkt vor deinem langen Lauf."
    # Steht die nächste harte Einheit kurz danach an, wird sie vorgezogen (_moved_day).
    return None


def _hard_problem(history: History) -> str | None:
    """Was an den Tagen davor gegen eine harte Einheit spricht, ob gewünscht oder geplant."""
    if history.longest.minutes < MIN_LONGEST_FOR_HARD:
        return (
            "Für harte Einheiten fehlt noch die Grundlage, "
            f"dein längster Lauf ist kürzer als {MIN_LONGEST_FOR_HARD} min."
        )
    if _hard_limit_reached(history):
        return f"In den 7 Tagen davor waren schon {MAX_HARD_PER_WEEK} harte Einheiten."
    if problem := _recent_hard_problem(history, WISH_HARD_GAP - 1):
        return problem
    if any(history.is_long(run) for run in history.on(1)):
        return "Am Tag davor war ein langer Lauf."
    return None


def _hard_wish_concern(history: History, planned: SessionKind, moved: bool) -> str | None:
    """Was gegen eine harte Einheit spricht, die sonst möglich ist. Wird sie nur vorgezogen,
    kommt keine harte Einheit dazu."""
    concerns = []
    if planned == "long" and not _has_long_run(history):
        concerns.append("Der lange Lauf fehlt dann in dieser Woche.")
    if not moved and (concern := _hard_share_concern(history)):
        concerns.append(concern)
    return " ".join(concerns) or None


def _hard_share_concern(history: History) -> str | None:
    week = history.between(1, WEEK_BEFORE)
    hard = 1 + sum(1 for run in week if run.is_hard)
    if hard == 1 or hard <= WISH_HARD_SHARE * (len(week) + 1):
        return None
    return (
        f"In den {WEEK_BEFORE} Tagen davor war schon eine harte Einheit. Mit einer zweiten "
        "wäre mehr als ein Drittel deiner Läufe hart."
    )


def _long_wish_problem(situation: Situation) -> str | None:
    """Den langen Lauf vorziehen: Der lange Tag kommt in den nächsten WISH_LONG_AHEAD Tagen,
    der Tag davor war nicht hart, und der letzte lange Lauf liegt mindestens WISH_LONG_GAP Tage
    zurück. Was am langen Tag selbst dran ist, entscheiden danach die Regeln."""
    history, rhythm = situation.history, situation.rhythm
    if problem := _recent_hard_problem(history, 1):
        return problem
    if problem := _recent_long_problem(history):
        return problem
    if _moved_day(situation, "long"):
        return None
    if not rhythm.exists:
        return "Deine Läufe haben noch keinen festen Wochenrhythmus mit einem Tag dafür."
    if not _long_days(situation):
        return "In deinem Wochenrhythmus gibt es keinen langen Lauf."
    return f"Dein langer Lauf steht erst in mehr als {WISH_LONG_AHEAD} Tagen an."


def _recent_long_problem(history: History) -> str | None:
    if any(history.is_long(run) for run in history.between(1, WISH_LONG_GAP - 1)):
        return f"Der letzte lange Lauf ist noch keine {WISH_LONG_GAP} Tage her."
    return None


def _long_days(situation: Situation) -> set[int]:
    """Wochentage für den langen Lauf: im Rhythmus oder für das Ziel."""
    rhythm = situation.rhythm
    if situation.has_habit("long"):
        return {weekday for weekday, habit in rhythm.habits.items() if habit == "long"}
    goal_day = rhythm.long_run_weekday() if situation.needs_long_run else None
    return set() if goal_day is None else {goal_day}


def _moved_day(situation: Situation, kind: Literal["long", "hard"]) -> date | None:
    """Tag der nächsten Einheit dieser Art in der Planung oder im Rhythmus, wenn ein Wunsch sie
    vorzieht."""
    rhythm = situation.rhythm
    ahead = WISH_LONG_AHEAD if kind == "long" else WISH_HARD_GAP - 1
    weekdays: set[int] = set()
    if rhythm.exists:
        weekdays = (
            _long_days(situation)
            if kind == "long"
            else {weekday for weekday, habit in rhythm.habits.items() if habit == "hard"}
        )
    for days in range(1, ahead + 1):
        day = situation.history.day + timedelta(days=days)
        planned = rhythm.plan.get(day)
        if planned.kind == kind if planned else day.weekday() in weekdays:
            return day
    return None


def _recent_hard_problem(history: History, days: int) -> str | None:
    """Ob in so vielen Tagen davor hart gelaufen wurde. Auch ein unklarer Lauf könnte hart
    gewesen sein."""
    recent = [run for run in history.between(1, days) if run.is_hard is not False]
    if not recent:
        return None
    hard = [run for run in recent if run.is_hard]
    before = _days_text((history.day - (hard or recent)[-1].day).days)
    if hard:
        return f"Die letzte harte Einheit war erst {before} davor."
    return f"Dein Lauf {before} davor lässt sich nicht einordnen, er könnte hart gewesen sein."


def _days_text(days: int) -> str:
    return "einen Tag" if days == 1 else f"{days} Tage"


# --- Rückmeldung zum Tag ---


def _unwell(history: History) -> Recommendation:
    """Pause, bis es wieder geht (US-38)."""
    facts = ["Du fühlst dich nicht gut."]
    easing = _easing(history)
    if easing is None:
        facts.append("Das Training läuft dir nicht weg. Danach geht es wie gewohnt weiter.")
    else:
        facts += [
            f"Pause seit {day_text(easing.start)}",
            "Das Training läuft dir nicht weg. Danach geht es erst einmal locker weiter.",
        ]
    return Recommendation(
        rule="unwell",
        rule_text="dein Befinden geht vor",
        session=REST,
        alternatives=[],
        facts=facts,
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
        wish_limits=(
            Limit("hard", "Du hast weniger Zeit angegeben."),
            Limit("long", "Du hast weniger Zeit angegeben."),
        ),
    )


# --- Regeln ---


def _too_little_data(situation: Situation) -> Recommendation | None:
    history = situation.history
    # Eine Pause macht die Daten davor nicht wertlos.
    if len(history.counted(1, MIN_RUNS_DAYS)) >= MIN_RUNS:
        return None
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
    # Nach einem harten oder langen Tag und bei deutlich mehr Umfang braucht es die Pause
    # wirklich, sonst ist der Tag nur aus Gewohnheit frei.
    needs_rest = any(
        history.is_demanding(run) for run in history.on(1)
    ) or has_volume_increased(history, situation.rhythm.plan)
    if not needs_rest and not history.between(1, BREAK_DAYS):
        return _free_day_after_break(situation)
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
    )


def _free_day_after_break(situation: Situation) -> Recommendation:
    """Ein freier Tag im Rhythmus, aber schon BREAK_DAYS Tage ohne Lauf."""
    history = situation.history
    last = history.recent[-1] if history.recent else None
    return Recommendation(
        rule="free_day_after_break",
        rule_text=f"seit {BREAK_DAYS} Tagen oder länger kein Lauf",
        session=_easy_session(history),
        alternatives=_easier(history),
        facts=[
            f"{weekday_text(history.day.weekday())}s läufst du meist nicht.",
            f"Dein letzter Lauf: {day_text(last.day)}" if last else "Zuletzt kein Lauf",
            _usual_fact(history),
        ],
        used_runs=[last] if last else [],
    )


def _comeback(situation: Situation) -> Recommendation | None:
    """Nach mindestens PAUSE_DAYS ohne Lauf: einige Wochen locker und erst etwas kürzer.

    Maßstab ist das Training vor der Pause. Die Wochen der Pause würden sonst die üblichen
    Lauftage und den Umfang so drücken, dass schon wenige Läufe zu viel wären.
    """
    history = situation.history
    pause = _last_pause(history)
    if pause is None:
        return None
    pause_start, restart = pause
    earlier = [run for run in history.runs if run.day <= pause_start]
    before = History(pause_start + timedelta(days=1), earlier)
    if len(before.between(1, MIN_RUNS_DAYS)) < MIN_RUNS:
        return None
    since = (history.day - restart).days if restart else 0
    share = COMEBACK_SHARES[min(since // 7, len(COMEBACK_SHARES) - 1)]
    runs = history.between(1, WEEK_BEFORE)
    facts = [
        f"Vor deinem Lauf am {day_text(restart)}: {(restart - pause_start).days - 1} Tage ohne Lauf"
        if restart
        else f"Seit {day_text(pause_start)} kein Lauf",
        f"Vor der Pause üblich: {minutes_text(before.typical_minutes)} an "
        f"{before.usual_days} Tagen pro Woche",
    ]
    common = {"rule": "comeback", "rule_text": "Wiedereinstieg nach einer Pause", "used_runs": runs}
    if history.on(1) or len(_days(runs)) >= before.usual_days:
        reason = (
            "Nach der Pause nicht an zwei Tagen hintereinander."
            if history.on(1)
            else f"Diese Woche schon {len(_days(runs))} Lauftage, so viele wie vor der Pause."
        )
        return Recommendation(session=REST, alternatives=[], facts=[*facts, reason], **common)
    return Recommendation(
        session=_shorter_easy(before, share),
        alternatives=[REST],
        facts=[*facts, "Die ersten drei Wochen nur locker, anfangs etwas kürzer."],
        **common,
    )


def _last_pause(history: History) -> tuple[date, date | None] | None:
    """Letzter Lauf vor der Pause und erster danach (None: noch keiner), wenn der
    Wiedereinstieg noch läuft."""
    runs = history.runs
    if not runs:
        return None
    # Eine lange gemeldete Pause zählt auch, wenn der Abstand zwischen den Läufen kürzer war.
    reported = _reported_break(history)
    if reported and reported.days > LONGEST_SHORT_PAUSE:
        before = [run.day for run in runs if run.day < reported.start]
        after = [run.day for run in runs if run.day >= reported.restart]
        if before:
            return before[-1], after[0] if after else None
    if (history.day - runs[-1].day).days > PAUSE_DAYS:
        return runs[-1].day, None
    for earlier, later in zip(reversed(runs[:-1]), reversed(runs)):
        if (history.day - later.day).days >= COMEBACK_DAYS:
            return None
        if (later.day - earlier.day).days > PAUSE_DAYS:
            return earlier.day, later.day
    return None


def _reported_break(history: History) -> Break | None:
    """Die gemeldete Pause, wenn der Tag in ihrem Wiedereinstieg liegt."""
    reported = [found for found in history.breaks if found.is_reported]
    return next((found for found in reported if found.restart <= history.day < found.until), None)


def _easing(history: History) -> Break | None:
    """Die Pause, nach der dieser Tag noch locker sein soll (US-38)."""
    return _reported_break(history) or next(
        (found for found in history.breaks if found.restart <= history.day < found.until), None
    )


def _is_early(history: History, easing: Break) -> bool:
    """In der ersten Hälfte nach einer gemeldeten Pause sind die Läufe kürzer."""
    since = (history.day - easing.restart).days
    return easing.is_reported and 2 * since < (easing.until - easing.restart).days


def _easing_limit(easing: Break) -> str:
    if easing.is_reported:
        return f"Nach deiner Pause ist bis {day_text(easing.until - ONE_DAY)} nur Lockeres dran."
    return "Nach deiner Pause sind die ersten beiden Läufe nur locker."


def _easing_rest(history: History, easing: Break) -> str | None:
    """Warum nach einer Pause an diesem Tag auch kein lockerer Lauf dran ist."""
    if any(history.is_demanding(run) for run in history.on(1)):
        return "Nach der Pause nicht am Tag nach einem harten oder langen Lauf."
    # Wer schon lange wieder fit ist, aber nicht lief, fängt trotzdem gerade erst an.
    without_runs = any(
        not found.is_reported and found.restart <= history.day < found.until
        for found in history.breaks
    )
    if (without_runs or _is_early(history, easing)) and history.on(1):
        return "Am Anfang nach der Pause nicht an zwei Tagen hintereinander."
    return None


def _easing_session(history: History, easing: Break) -> Session:
    if not _is_early(history, easing):
        return _easy_session(history)
    return _shorter_easy(history, COMEBACK_SHARES[0])


def _shorter_easy(history: History, share: float) -> Session:
    low, high = (_rounded(factor * share * history.usual_minutes) for factor in EASY_FACTORS)
    return Session("easy", _span(max(low, SHORT_MINIMUM[0]), max(high, SHORT_MINIMUM[1])))


def _after_pause(situation: Situation) -> Recommendation | None:
    """Nach einer Pause erst einmal nur locker, an den üblichen Lauftagen (US-38).

    Die Gründe nennen nur die Pause, nicht das Befinden, denn sie gehen auch an die KI."""
    history = situation.history
    easing = _easing(history)
    if easing is None:
        return None
    runs = history.between(1, WEEK_BEFORE)
    if easing.is_reported:
        shorter = ", anfangs etwas kürzer" if _is_early(history, easing) else ""
        last_day = day_text(easing.until - ONE_DAY)
        facts = [
            f"Deine Pause bis {day_text(easing.restart - ONE_DAY)}: {easing.days} Tage",
            f"Bis {last_day} nur locker{shorter}",
        ]
    else:
        facts = [
            f"Vor deinem Lauf am {day_text(easing.restart)}: {easing.days} Tage ohne Lauf"
            if easing.restart < history.day
            else f"Seit {day_text(easing.start - ONE_DAY)} kein Lauf",
            f"Die ersten {EASY_RUNS} Läufe nach der Pause nur locker",
        ]
    rest = _easing_rest(history, easing)
    if not rest and situation.habit == "off":
        # Nach einer Pause ohne Meldung geht es auch an einem freien Tag los.
        if easing.is_reported or history.between(1, BREAK_DAYS):
            rest = f"{weekday_text(history.day.weekday())}s läufst du meist nicht."
    if not rest and situation.habit in (None, "mixed") and len(_days(runs)) >= history.usual_days:
        rest = f"Diese Woche schon {len(_days(runs))} Lauftage, so viele wie üblich."
    session = REST if rest else _easing_session(history, easing)
    return Recommendation(
        rule="after_pause",
        rule_text="Wiedereinstieg nach einer Pause",
        session=session,
        alternatives=[] if rest else [REST],
        facts=[*facts, rest or _usual_fact(history)],
        used_runs=runs,
    )


def _running_days_reached(situation: Situation) -> Recommendation | None:
    history = situation.history.at_usual_days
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
    facts = [
        f"{day_before}: {minutes_text(run.minutes)}, {'hart' if run.is_hard else 'lang'}"
        for run in runs
    ]
    # Erst einmal Pause, ein kurzer Lauf geht auf Wunsch (_with_wishes).
    return Recommendation(
        rule="day_after_hard_or_long",
        rule_text="am Tag davor hart oder lang gelaufen",
        session=REST,
        alternatives=[],
        facts=facts,
        used_runs=runs,
    )


def _volume_increased(situation: Situation) -> Recommendation | None:
    history = situation.history
    if not has_volume_increased(history, situation.rhythm.plan):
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
    history, runs = situation.history, _habit_runs(situation, "easy")
    # Als hart markierte Läufe passen nicht zu "locker" (US-34).
    day = "gewöhnlicher Lauftag" if any(run.is_hard for run in runs) else "lockerer Tag"
    return Recommendation(
        rule="rhythm_easy",
        rule_text=f"in deinem Rhythmus ein {day}",
        session=_easy_session(history),
        alternatives=_easier(history),
        facts=[_habit_fact(situation, "easy"), _usual_fact(history)],
        used_runs=runs,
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
    if situation.rhythm.tomorrow in ("hard", "long"):
        return None
    workout = next_workout(history)
    regular_fact = f"Regelmäßige Wochen: {len(regular)} von {LOOKBACK_WEEKS}"
    return Recommendation(
        rule="hard_run_due",
        rule_text="nichts Hartes in den 6 Tagen davor",
        session=_hard_session(workout),
        alternatives=[_easy_session(history), *_easier(history)],
        # Höchstens vier Punkte. Hat die Einheit drei, fehlen die regelmäßigen Wochen.
        facts=[
            _last_hard_fact(history),
            *([regular_fact] if len(workout.facts) < 3 else []),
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
    _comeback,
    _too_little_data,
    _after_pause,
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
    free_or_easy = ("rhythm_rest", "free_day_after_break", "rhythm_easy")
    if recommendation.rule not in free_or_easy or rhythm.missed is None:
        return None
    if rhythm.after(1) in ("hard", "long"):
        return None
    if any(history.is_demanding(run) for run in history.on(1)):
        return None
    if has_volume_increased(history, rhythm.plan):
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
    # Über den kurzen Lauf nach einem harten oder langen Tag zu entscheiden zählt nicht (US-30).
    if any(
        1 <= (days := (history.day - day).days) <= every
        and not any(history.is_demanding(run) for run in history.on(days + 1))
        for day in decided_days
    ):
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
            # Höchstens vier Punkte. Wird die Einheit leichter, steht dort schon, warum.
            *([_last_hard_fact(history)] if len(workout.facts) < 3 else []),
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
        # Nach einer Pause erst einmal so lang wie davor.
        paused = any(found.start > history.last_long_runs[-1].day for found in history.breaks)
        if not paused and base + LONG_INCREASE <= LONG_MAX_FACTOR * history.usual_minutes:
            low, high = max(base, threshold), base + LONG_INCREASE
        else:
            # Nicht länger als zuletzt.
            low, high = max(base - LONG_INCREASE, threshold), base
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
    return max(
        history.most_minutes(7 * week + 1, 7 * week + 7) for week in range(1, LOOKBACK_WEEKS)
    )


def has_volume_increased(history: History, plan: Plan) -> bool:
    usual = history.at_usual_days
    if usual.runs[0].day > history.day - timedelta(days=LOOKBACK_DAYS):
        return False
    minutes = usual.minutes(1, 7)
    # Ein einzelner lockerer Lauf mehr kostet keine andere Einheit.
    added = single_added_run(
        history, plan, history.day - timedelta(days=7), history.day - timedelta(days=1)
    )
    if added:
        minutes -= sum(
            run.minutes
            for run in history.on((history.day - added).days)
            if run.usual_day is None and matches(history, run, "easy")
        )
    return minutes > VOLUME_FACTOR * _strongest_week(usual)


def is_held_back(goal: str, history: History, plan: Plan) -> bool:
    """Ob eine harte oder lange Einheit an diesem Tag nur wegen des Umfangs ausfällt."""
    situation = Situation(goal, history, Rhythm(history, plan), True)
    if _first_rule(situation).rule != "volume_increased":
        return False
    others = (rule for rule in _RULES if rule is not _volume_increased)
    found = next(found for rule in others if (found := rule(situation)) is not None)
    return found.session.kind in ("hard", "long")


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
    """Die letzten Läufe, die eine Gewohnheit zeigen. Alle aus acht Wochen wären zu viele."""
    return situation.rhythm.runs_behind(situation.history.day.weekday(), kind)[-HABIT_RUNS_SHOWN:]


def for_wish(recommendation: Recommendation, history: History, session: Session) -> Recommendation:
    """Die Empfehlung, nachdem ein Hinweis an den Coach die Einheit geändert hat.

    "Warum gerade das?" begründet dann den Wunsch und nennt, was geplant war. Die Regel des Tages
    und ihre Läufe passen nicht mehr zur Einheit.
    """
    planned = recommendation.session
    span = f", {planned.minutes[0]}–{planned.minutes[1]} min" if planned.minutes else ""
    facts = [f"Geplant war: {_KIND_NAMES[planned.kind]}{span} ({recommendation.rule_text})"]
    if move := next((move for move in recommendation.moves if move.kind == session.kind), None):
        name, pronoun = ("die harte Einheit", "sie") if move.kind == "hard" else ("den langen Lauf", "er")
        facts.append(
            f"Du ziehst {name} vom {weekday_text(move.day.weekday())} vor. Dort fällt {pronoun} "
            "dann aus."
        )
    if caution := next((item for item in recommendation.with_caution if item.session == session), None):
        facts.append(f"Dagegen spricht: {caution.reason}")
    used_runs: list[Run] = []
    if session.kind == "hard":
        due = recommendation.due_focus
        if session.focus and due and session.focus != due:
            wished, planned_focus = FOCUS_NAMES[session.focus], FOCUS_NAMES[due]
            facts.append(f"{wished} auf Wunsch, im Wechsel wäre {planned_focus} dran")
        facts.append(_last_hard_fact(history))
        used_runs = [history.last_hard] if history.last_hard else []
    elif session.kind == "long":
        facts.append(_long_runs_fact(history))
        used_runs = history.last_long_runs
    elif session.kind != "rest":
        facts.append(_usual_fact(history))
    return replace(
        recommendation,
        rule_text="auf deinen Hinweis an den Coach geändert",
        session=session,
        alternatives=[item for item in recommendation.alternatives if item != session],
        facts=facts,
        used_runs=used_runs,
    )


def _habit_fact(situation: Situation, kind: Habit) -> str:
    names = {"hard": "hart", "long": "lang", "easy": "locker"}
    weekday = weekday_text(situation.history.day.weekday())
    runs = _habit_runs(situation, kind)
    name = names[kind]
    if kind == "easy" and any(run.is_hard for run in runs):
        # Wie in _rhythm_easy.
        name = "ein gewöhnlicher Lauf"
    return f"{weekday}s meist {name}: {dates_text(sorted(_days(runs)))}"


def _last_hard_fact(history: History) -> str:
    hard = history.last_hard
    if hard is None:
        return "Letzte harte Einheit: keine in den letzten vier Wochen erkannt"
    days = (history.day - hard.day).days
    return f"Letzte harte Einheit: {day_text(hard.day)}, {days_before_text(days)}"
