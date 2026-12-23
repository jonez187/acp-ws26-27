"""Stellt zusammen, was die Seite "Heute" zeigt."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, tzinfo

from app.coach.choices import Note, is_still_valid
from app.coach.preview import PreviewDay, week_preview
from app.coach.rules import (
    ProposalChoice,
    Reaction,
    Recommendation,
    SessionKind,
    for_wish,
    recommend,
)
from app.coach.training import (
    History,
    Intervals,
    RunKind,
    StoredRun,
    as_sessions,
    classify_runs,
)
from app.coach.wording import runs_text
from app.coach.zones import Zones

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
    # Aufzeichnungen der Einheit, die älteste zuerst. id ist die wichtigste (US-32).
    part_ids: tuple[int, ...] = ()

    @property
    def parts(self) -> int:
        return max(len(self.part_ids), 1)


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
    # Hinweis zum Tag, nach dem die KI gewählt hat (US-15). None ohne oder wenn er nicht
    # mehr zur Empfehlung der Regeln passt.
    note: Note | None
    used_runs: list[RunSummary]
    # Montag bis Sonntag der laufenden Woche.
    week: list[WeekDay]
    # Voraussichtliche Einheiten nach dem Tag der Empfehlung bis Sonntag (US-28).
    preview: list[PreviewDay]
    last_run: RunSummary


def build_today(
    goal: str,
    zones: Zones | None,
    stored: Iterable[StoredRun],
    now: datetime,
    timezone: tzinfo | None = None,
    choices: Mapping[date, ProposalChoice] | None = None,
    reactions: Mapping[date, Reaction] | None = None,
    planned: Mapping[date, Intervals] | None = None,
    notes: Mapping[date, Note] | None = None,
) -> Today | None:
    """Ohne Läufe None. Ohne Zeitzone gilt die des Rechners.

    choices, reactions, notes: Entscheidungen zu Vorschlägen, Rückmeldungen und Hinweise
    zum Tag. Sie gelten nur für ihren Tag. planned: an einem Tag geplante Intervalle.
    """
    # Läufe in der Zukunft entstehen durch eine falsch gestellte Uhr.
    current = [run for run in stored if run.start_time <= now]
    # Für den Coach zählen Läufe kurz nacheinander als eine Einheit (US-32).
    runs = as_sessions(classify_runs(current, zones, timezone, planned), current)
    if not runs:
        return None

    today = now.astimezone(timezone).date()
    is_today = runs[-1].day < today
    history = History(today if is_today else today + timedelta(days=1), runs)
    summaries = [
        RunSummary(run.id, run.day, run.distance_m, run.minutes, history.kind(run), run.part_ids)
        for run in runs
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
    note = (notes or {}).get(history.day)
    if note and not is_still_valid(note, recommendation):
        note = None
    if note:
        proposal = recommendation.proposal
        if proposal and note.session == proposal.session and note.session != note.planned:
            # Die KI hat das Angebot der Regeln gewählt. Begründet wird es wie angenommen.
            recommendation = recommend(goal, history, is_today, "accept", reaction, decided)
        elif note.session != recommendation.session:
            recommendation = for_wish(recommendation, history, note.session)
        # Entschieden ist mit dem Hinweis, ein offener Vorschlag stünde nur im Weg.
        recommendation = replace(recommendation, proposal=None)
    used_ids = {run.id for run in recommendation.used_runs}
    return Today(
        today=today,
        day=history.day,
        headline=_headline(sum(len(entry.runs) for entry in week), recommendation, is_today),
        recommendation=recommendation,
        reaction=reaction,
        # Hat die KI nach dem Hinweis einen Ruhetag gewählt, gibt es auch nichts zu kürzen.
        can_shorten=without_reaction.session.kind != "rest"
        and (note is None or note.session.kind != "rest"),
        note=note,
        used_runs=[run for run in summaries if run.id in used_ids],
        week=week,
        preview=week_preview(goal, history, recommendation, days[-1], decided),
        last_run=summaries[-1],
    )


def _headline(run_count: int, recommendation: Recommendation, is_today: bool) -> str:
    """Z. B. "Diese Woche zwei Läufe. Heute reicht es locker." """
    count = f"noch {runs_text(0)}" if run_count == 0 else runs_text(run_count)
    day = "Heute" if is_today else "Morgen"
    return f"Diese Woche {count}. {day} {_HEADLINES[recommendation.session.kind]}."
