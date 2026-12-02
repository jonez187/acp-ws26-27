"""Stellt zusammen, was die Seite "Heute" zeigt."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo

from app.coach.rules import ProposalChoice, Reaction, Recommendation, SessionKind, recommend
from app.coach.training import History, Intervals, RunKind, StoredRun, classify_runs
from app.coach.wording import runs_text

_HEADLINES: dict[SessionKind, str] = {
    "rest": "ist Pause dran",
    "short": "reicht etwas Kurzes",
    "easy": "reicht es locker",
    "long": "darf es länger werden",
    "hard": "darf es schneller werden",
}


@dataclass(frozen=True)
class RunSummary:
    id: int
    day: date
    distance_m: float
    minutes: float
    kind: RunKind


@dataclass(frozen=True)
class WeekDay:
    day: date
    runs: list[RunSummary]


@dataclass(frozen=True)
class Today:
    today: date
    # Tag der Empfehlung: heute, nach einem heutigen Lauf morgen.
    day: date
    headline: str
    recommendation: Recommendation
    reaction: Reaction | None
    # Ob "weniger Zeit" etwas ändern würde. An Ruhetagen nicht.
    can_shorten: bool
    used_runs: list[RunSummary]
    # Montag bis Sonntag der laufenden Woche.
    week: list[WeekDay]
    last_run: RunSummary


def build_today(
    goal: str,
    max_hr: int | None,
    stored: Iterable[StoredRun],
    now: datetime,
    timezone: tzinfo | None = None,
    choices: Mapping[date, ProposalChoice] | None = None,
    reactions: Mapping[date, Reaction] | None = None,
    planned: Mapping[date, Intervals] | None = None,
) -> Today | None:
    """Ohne Läufe None. Ohne Zeitzone gilt die des Rechners.

    choices, reactions: Entscheidungen zu Vorschlägen und Rückmeldungen zum Tag. Sie gelten
    nur für ihren Tag. planned: an einem Tag geplante Intervalle.
    """
    # Läufe in der Zukunft entstehen durch eine falsch gestellte Uhr.
    current = [run for run in stored if run.start_time <= now]
    runs = classify_runs(current, max_hr, timezone, planned)
    if not runs:
        return None

    today = now.astimezone(timezone).date()
    is_today = runs[-1].day < today
    history = History(today if is_today else today + timedelta(days=1), runs)
    summaries = [
        RunSummary(run.id, run.day, run.distance_m, run.minutes, history.kind(run)) for run in runs
    ]
    monday = today - timedelta(days=today.weekday())
    days = [monday + timedelta(days=offset) for offset in range(7)]
    week = [WeekDay(day, [run for run in summaries if run.day == day]) for day in days]

    choice = (choices or {}).get(history.day)
    decided = set(choices or {})
    reaction = (reactions or {}).get(history.day)
    recommendation = recommend(goal, history, is_today, choice, reaction, decided)
    without_reaction = (
        recommend(goal, history, is_today, choice, decided_days=decided) if reaction else recommendation
    )
    used_ids = {run.id for run in recommendation.used_runs}
    return Today(
        today=today,
        day=history.day,
        headline=_headline(sum(len(entry.runs) for entry in week), recommendation, is_today),
        recommendation=recommendation,
        reaction=reaction,
        can_shorten=without_reaction.session.kind != "rest",
        used_runs=[run for run in summaries if run.id in used_ids],
        week=week,
        last_run=summaries[-1],
    )


def _headline(run_count: int, recommendation: Recommendation, is_today: bool) -> str:
    """Z. B. "Diese Woche zwei Läufe. Heute reicht es locker." """
    count = f"noch {runs_text(0)}" if run_count == 0 else runs_text(run_count)
    day = "Heute" if is_today else "Morgen"
    return f"Diese Woche {count}. {day} {_HEADLINES[recommendation.session.kind]}."
