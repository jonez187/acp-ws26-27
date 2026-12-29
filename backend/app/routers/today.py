"""Endpunkte für die Seite "Heute" mit der Empfehlung (US-09, US-16, US-08, US-17, US-10, US-15,
US-11)."""

import hashlib
import json
import logging
import threading
from datetime import date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.ai_client import describe_error
from app.best_times import new_best, rank
from app.coach import choices, explanation, note_ai
from app.coach.choices import Note
from app.coach.pauses import SickPause
from app.coach.planned import PlannedDay
from app.coach.planning import WINDOW
from app.coach.today import Today, build_today
from app.database import Base, SessionDep
from app.coach.training import Intervals
from app.models import (
    PROFILE_ID,
    Activity,
    AiExplanation,
    DayChoice,
    DayFeedback,
    DayNote,
    DayPlan,
    DayReaction,
    PlannedWorkout,
    Profile,
    SickLeave,
)
from app.routers.ai import AiClientDep, has_note_consent, is_enabled
from app.routers.profile import zones_of
from app.clock import get_now
from app.schemas import (
    ActivityData,
    AlternativeDecision,
    ExplanationData,
    FeedbackData,
    FeedbackRequest,
    FitDecision,
    NewBestData,
    NoteRequest,
    NoteResult,
    ProposalDecision,
    ReactionDecision,
    TodayContent,
    TodayData,
)

router = APIRouter(prefix="/api/today", tags=["today"])
logger = logging.getLogger(__name__)
# Zwei gleichzeitige Aufrufe für dieselbe Empfehlung sollen die KI nur einmal fragen.
_EXPLAIN_LOCK = threading.Lock()

NowDep = Annotated[datetime, Depends(get_now)]

OUTDATED = "Für diesen Tag gilt inzwischen eine andere Empfehlung. Lade die Seite neu."
# Vor US-17 hießen die Entscheidungen anders.
_EARLIER_CHOICES = {"make_up": "accept", "skip": "decline"}


@router.get("")
def read_today(session: SessionDep, now: NowDep) -> TodayData:
    """Empfehlung, laufende Woche und letzter Lauf. Oder die Angabe, was dafür fehlt."""
    return _today(session, now)


@router.get("/explanation")
def explain(session: SessionDep, now: NowDep, ai_client: AiClientDep) -> ExplanationData:
    """Die KI erklärt die aktuelle Empfehlung in eigenen Worten.

    Pro Empfehlung gibt es höchstens eine Anfrage, danach kommt der Text aus der Datenbank.
    Ohne Schlüssel, wenn im Profil ausgeschaltet, bei Fehlern und bei unbrauchbaren Antworten
    gilt die Begründung der Regeln. Nach einem Fehler wird es beim nächsten Aufruf erneut
    versucht.
    """
    loaded = load_today(session, now)
    if loaded is None or loaded[1] is None:
        raise HTTPException(409, "Für heute gibt es keine Empfehlung.")
    goal, today, _ = loaded
    if today.note:
        raise HTTPException(409, "Mit einem Hinweis zum Tag begründet die KI ihre Wahl selbst.")
    if ai_client is None:
        return ExplanationData(source="fallback", reason="no_key")
    if not is_enabled(session):
        return ExplanationData(source="fallback", reason="off")
    # Wie man sich fühlt, geht nicht an die KI. Gedeutet werden soll es ohnehin nicht.
    if today.recommendation.rule == "unwell":
        return ExplanationData(source="fallback", reason="unwell")

    sent = explanation.sent_lines(today, goal)
    message = "\n".join(sent)
    key = hashlib.sha256(
        "\n\n".join([ai_client.model, explanation.INSTRUCTIONS, message]).encode()
    ).hexdigest()
    with _EXPLAIN_LOCK:
        stored = session.get(AiExplanation, key)
        if stored is None:
            try:
                text = ai_client.complete(explanation.INSTRUCTIONS, message).strip()
            except Exception as error:
                # Ohne diese Zeile wäre z. B. ein falscher Schlüssel nirgends zu sehen.
                logger.warning("Keine Erklärung der KI: %s", describe_error(error))
                return ExplanationData(source="fallback", reason="error", model=ai_client.model)
            stored = AiExplanation(
                key=key,
                day=today.day,
                model=ai_client.model,
                text=text,
                is_usable=explanation.is_usable(text, sent),
                created_at=now,
            )
            session.add(stored)
            session.commit()
    if not stored.is_usable:
        return ExplanationData(source="fallback", reason="invalid", model=stored.model)
    return ExplanationData(source="ai", text=stored.text, model=stored.model)


@router.put("/choice")
def decide(decision: ProposalDecision, session: SessionDep, now: NowDep) -> TodayData:
    """Nimmt den Vorschlag an, verwirft ihn oder nimmt die Entscheidung zurück."""
    content = _today(session, now).content
    # Der Tag kann inzwischen gewechselt haben oder ein Lauf dazugekommen sein.
    if content is None or content.day != decision.day or content.proposal is None:
        raise HTTPException(409, OUTDATED)
    _store(session, DayChoice, decision.day, choice=decision.choice)
    return remember_plan(session, now, decision.day)


@router.put("/reaction")
def react(decision: ReactionDecision, session: SessionDep, now: NowDep) -> TodayData:
    """Speichert die Rückmeldung zum Tag oder nimmt sie zurück."""
    content = _today(session, now).content
    if content is None or content.day != decision.day:
        raise HTTPException(409, OUTDATED)
    if decision.reaction == "less_time" and not content.can_shorten:
        raise HTTPException(409, "An einem Ruhetag gibt es nichts zu kürzen.")
    # "Passt" ändert nichts an der Empfehlung, alles andere schon. Der Hinweis zum Tag galt
    # dann für eine andere und wird verworfen.
    if {content.reaction, decision.reaction} - {None, "fits"}:
        delete_note(session, decision.day)
    if decision.reaction == "unwell":
        start_pause(session, decision.day)
    elif content.reaction == "unwell":
        end_pause(session, decision.day)
    reaction = None if decision.reaction == "unwell" else decision.reaction
    _store(session, DayReaction, decision.day, reaction=reaction)
    return remember_plan(session, now, decision.day)


@router.put("/fit")
def fit_again(decision: FitDecision, session: SessionDep, now: NowDep) -> TodayData:
    """Beendet die Pause an einem Tag oder korrigiert, seit wann es wieder ging (US-38)."""
    content = _today(session, now).content
    if content is None or content.day != decision.day or content.pause is None:
        raise HTTPException(409, OUTDATED)
    if not content.pause.start < decision.since <= content.pause.latest:
        raise HTTPException(422, "An diesem Tag kann die Pause nicht geendet haben.")
    delete_note(session, decision.day)
    end_pause(session, decision.since)
    return remember_plan(session, now, decision.day)


@router.put("/note")
def save_note(
    request: NoteRequest, session: SessionDep, now: NowDep, ai_client: AiClientDep
) -> NoteResult:
    """Die KI wählt nach dem Hinweis zum Tag aus dem, was die Regeln erlauben (US-15).

    Ohne Text wird der Hinweis entfernt. Gibt die KI keine passende Antwort, gilt die
    Empfehlung der Regeln, und ein früherer Hinweis zum Tag wird verworfen.
    """
    loaded = load_today(session, now, with_note=False)
    today = loaded[1] if loaded else None
    if today is None or today.day != request.day:
        raise HTTPException(409, OUTDATED)
    text = (request.text or "").strip()
    if not text:
        delete_note(session, request.day)
        return NoteResult(result="removed", today=remember_plan(session, now, request.day))
    if ai_client is None or not is_enabled(session):
        raise HTTPException(409, "Die KI ist nicht eingerichtet oder im Profil ausgeschaltet.")
    if not has_note_consent(session):
        raise HTTPException(409, "Ohne Einwilligung geht kein Hinweis an die KI.")
    recommendation = today.recommendation
    if recommendation.rule == "unwell":
        raise HTTPException(409, "Wenn du dich nicht gut fühlst, geht nichts an die KI.")

    goal = loaded[0] if loaded else ""
    options = choices.options(recommendation, text)
    suggestions = choices.suggestions(recommendation, text)
    lines = note_ai.message_lines(
        explanation.sent_lines(today, goal), recommendation, text, today.today, today.day
    )
    delete_note(session, request.day)
    try:
        answer = ai_client.complete(note_ai.INSTRUCTIONS, "\n".join(lines), as_json=True)
    except Exception as error:
        logger.warning("Keine Wahl der KI: %s", describe_error(error))
        return NoteResult(result="error", today=remember_plan(session, now, request.day))
    try:
        chosen, reason = note_ai.parse(answer, len(options), lines, len(suggestions))
    except note_ai.UnusableAnswer as error:
        # Nur der Grund, siehe UnusableAnswer.
        logger.warning("Unbrauchbare Wahl der KI: %s", error)
        return NoteResult(result="invalid", today=remember_plan(session, now, request.day))
    data = _json(answer)
    alternative = choices.alternative(data, options, suggestions, chosen, text)
    offered = choices.offered(recommendation, text)
    taken = {offered[index].kind for index in (chosen, alternative) if index is not None}
    to_plan, plan_day = choices.other_days(
        data,
        text,
        reason,
        today.today,
        [today.day + timedelta(days=days) for days in range(WINDOW)],
        [move.day for move in recommendation.moves if move.kind in taken],
    )
    session.add(
        DayNote(
            day=request.day,
            text=text,
            planned=choices.session_to_json(recommendation.session),
            options=[choices.session_to_json(option) for option in offered],
            chosen=chosen,
            reason=reason,
            model=ai_client.model,
            created_at=now,
            alternative=alternative,
            to_plan=to_plan and today.can_plan,
            plan_day=plan_day if today.can_plan else None,
        )
    )
    session.commit()
    return NoteResult(result="chosen", today=remember_plan(session, now, request.day))


def _json(answer: str) -> object:
    """parse hat die Antwort schon als JSON geprüft."""
    return json.loads(answer)


@router.put("/note/alternative")
def decide_alternative(
    decision: AlternativeDecision, session: SessionDep, now: NowDep
) -> TodayData:
    """Übernimmt oder verwirft, was die KI nach einem Wunsch vorschlägt: einen lockeren Lauf
    statt eines nicht möglichen (US-26) oder den Wunsch selbst, wenn er geht, aber nicht ideal
    ist (US-27). Übernommen ist er die Empfehlung des Tages."""
    loaded = load_today(session, now)
    today = loaded[1] if loaded else None
    stored = session.get(DayNote, decision.day)
    if today is None or today.day != decision.day or today.note is None or stored is None:
        raise HTTPException(409, OUTDATED)
    if today.note.alternative is None:
        raise HTTPException(409, "Zu diesem Hinweis gibt es keine Alternative.")
    if stored.accepted not in (None, decision.accept):
        # Etwa in einem zweiten Tab schon anders entschieden.
        raise HTTPException(409, OUTDATED)
    stored.accepted = decision.accept
    session.commit()
    return remember_plan(session, now, decision.day)


@router.post("/feedback", status_code=201)
def rate(request: FeedbackRequest, session: SessionDep, now: NowDep) -> FeedbackData:
    """Speichert, ob die Empfehlung geholfen hat (US-11). Einmal pro Tag.

    Mit der Empfehlung, die beim Absenden zu sehen war. Spätere Änderungen am selben Tag
    ändern daran nichts.
    """
    loaded = load_today(session, now)
    today = loaded[1] if loaded else None
    if today is None or today.day != request.day or _key(today) != request.key:
        raise HTTPException(409, OUTDATED)
    if session.get(DayFeedback, today.day):
        raise HTTPException(409, "Zu diesem Tag gibt es schon ein Feedback.")
    recommendation = today.recommendation
    stored = DayFeedback(
        day=today.day,
        rating=request.rating,
        comment=(request.comment or "").strip() or None,
        rule=recommendation.rule,
        session=choices.session_to_json(recommendation.session),
        adjustment=_adjustment(today),
        with_note=today.note is not None,
        text_source=request.text_source,
        created_at=now,
    )
    session.add(stored)
    session.commit()
    return FeedbackData.model_validate(stored)


def _adjustment(today: Today) -> str | None:
    """Nur was die Empfehlung ändert. "Passt" bestätigt sie bloß."""
    return today.reaction if today.reaction != "fits" else None


def _key(today: Today) -> str:
    """Kennt eine Empfehlung. Damit lässt sich prüfen, ob das Feedback zu der Empfehlung
    passt, die gerade gilt."""
    recommendation = today.recommendation
    described = {
        "day": today.day.isoformat(),
        "rule": recommendation.rule,
        "session": choices.session_to_json(recommendation.session),
        "adjustment": _adjustment(today),
        "with_note": today.note is not None,
    }
    return hashlib.sha256(json.dumps(described, sort_keys=True).encode()).hexdigest()


def remember_plan(session: Session, now: datetime, day: date) -> TodayData:
    """Merkt sich angenommene oder bestätigte Intervalle, sonst nichts."""
    today = _today(session, now)
    content = today.content
    stored = session.get(PlannedWorkout, day)
    if stored:
        session.delete(stored)
        session.flush()
    if content:
        intervals = content.recommendation.session.intervals
        decided = (
            content.reaction == "fits"
            or content.note is not None
            or (content.proposal is not None and content.proposal.choice == "accept")
        )
        if decided and intervals:
            session.add(PlannedWorkout(day=day, **intervals.model_dump()))
    session.commit()
    return today


def _store(session: Session, model: type[Base], day: date, **values: str | None) -> None:
    """Ersetzt den Eintrag des Tages. Ohne Wert wird er gelöscht."""
    stored = session.get(model, day)
    if stored:
        session.delete(stored)
        session.flush()
    if all(values.values()):
        session.add(model(day=day, **values))
    session.commit()


def _last_pause(session: Session) -> SickLeave | None:
    return session.scalars(select(SickLeave).order_by(SickLeave.start.desc())).first()


def start_pause(session: Session, day: date) -> None:
    last = _last_pause(session)
    if last and last.fit is None and last.start < day:
        # Ein Lauf hatte sie beendet, sonst wäre man noch in dieser Pause.
        last.fit = _first_run_day(session, last.start)
        if last.fit is None:
            return
    if last and last.fit == day:
        # Doch noch nicht fit.
        last.fit = None
    elif last is None or last.start != day:
        session.add(SickLeave(start=day))
    session.commit()


def end_pause(session: Session, fit: date) -> None:
    """fit: erster Tag, an dem es wieder geht. Am selben Tag war es keine Pause."""
    last = _last_pause(session)
    if last is None:
        return
    if last.start >= fit:
        session.delete(last)
    else:
        last.fit = fit
    session.commit()


def _first_run_day(session: Session, start: date) -> date | None:
    days = (run.astimezone().date() for run in session.scalars(select(Activity.start_time)))
    return min((day for day in days if day >= start), default=None)


def delete_note(session: Session, day: date) -> None:
    session.execute(delete(DayNote).where(DayNote.day == day))
    session.commit()


def load_today(
    session: Session, now: datetime, with_note: bool = True
) -> tuple[str, Today | None, dict[int, Activity]] | None:
    """Ziel, Inhalt der Seite und alle Läufe. None ohne Profil, Inhalt None ohne Läufe.

    with_note: False liefert die Empfehlung der Regeln ohne den Hinweis zum Tag.
    """
    # Hinweise zum Tag werden nur für ihren Tag gebraucht. Sie können Gesundheitliches
    # enthalten und sollen nicht länger liegen bleiben.
    if session.execute(delete(DayNote).where(DayNote.day < now.astimezone().date())).rowcount:
        session.commit()
    profile = session.get(Profile, PROFILE_ID)
    if profile is None:
        return None

    activities = {activity.id: activity for activity in session.scalars(select(Activity))}
    choices = {
        stored.day: _EARLIER_CHOICES.get(stored.choice, stored.choice)
        for stored in session.scalars(select(DayChoice))
    }
    planned = {
        stored.day: Intervals(stored.count, stored.work_s, stored.rest_s)
        for stored in session.scalars(select(PlannedWorkout))
    }
    # Vor US-38 stand auch "Fühl mich nicht gut" hier.
    reactions = {
        stored.day: stored.reaction
        for stored in session.scalars(select(DayReaction))
        if stored.reaction != "unwell"
    }
    notes = (
        {stored.day: _note(stored) for stored in session.scalars(select(DayNote))}
        if with_note
        else {}
    )
    today = build_today(
        profile.goal,
        zones_of(profile, list(activities.values()), now),
        activities.values(),
        now,
        choices=choices,
        reactions=reactions,
        planned=planned,
        notes=notes,
        plan={
            stored.day: PlannedDay(
                stored.kind, stored.coach_kind, stored.from_day, stored.since  # type: ignore[arg-type]
            )
            for stored in session.scalars(select(DayPlan))
        },
        pauses=[SickPause(row.start, row.fit) for row in session.scalars(select(SickLeave))],
    )
    return profile.goal, today, activities


def _note(stored: DayNote) -> Note:
    return Note(
        text=stored.text,
        planned=choices.session_from_json(stored.planned),
        options=tuple(choices.session_from_json(option) for option in stored.options),
        chosen=stored.chosen,
        reason=stored.reason,
        model=stored.model,
        alternative_index=stored.alternative,
        accepted=stored.accepted,
        to_plan=bool(stored.to_plan),
        plan_day=stored.plan_day,
    )


def _today(session: Session, now: datetime) -> TodayData:
    loaded = load_today(session, now)
    if loaded is None:
        return TodayData(missing="profile")
    _, today, activities = loaded
    if today is None:
        return TodayData(missing="runs")

    shown = {run.id for run in (*today.used_runs, today.last_run)} | set(today.last_run.part_ids)
    feedback = session.get(DayFeedback, today.day)
    last_ids = {today.last_run.id, *today.last_run.part_ids}
    improved = new_best(rank(activities.values()), last_ids)
    return TodayData(
        content=TodayContent(
            **vars(today),
            proposal=today.recommendation.proposal,
            recommendation_key=_key(today),
            feedback=FeedbackData.model_validate(feedback) if feedback else None,
            new_best=NewBestData.model_validate(improved) if improved else None,
            # Namen und Streckenform für die Anzeige, ohne dass die Regeln sie kennen.
            activities=[ActivityData.model_validate(activities[id]) for id in sorted(shown)],
        )
    )
