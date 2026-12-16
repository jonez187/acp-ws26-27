"""Was die KI für ihre Erklärung bekommt und wann ihr Text gezeigt wird (US-10).

Die KI bekommt nur zusammengefasste Angaben: die Empfehlung, die Begründung der Regeln
und den Umfang der Woche. Keine Dateien, Messpunkte, Orte oder Namen. Die Empfehlung
legen allein die Regeln fest, die KI formuliert sie nur aus.
"""

import re
from collections.abc import Collection

from app.coach.rules import Session
from app.coach.today import RunSummary, Today
from app.coach.training import Intervals
from app.coach.wording import day_text, minutes_text, runs_text
from app.coach.workouts import intervals_text

GOAL_NAMES = {
    "10k": "10 km",
    "half_marathon": "Halbmarathon",
    "marathon": "Marathon",
    "fitness": "allgemein fitter werden",
}
_FOCUS_NAMES = {"threshold": "Schwellenintervalle", "vo2max": "VO2max-Intervalle"}
# Längere Antworten passen nicht zu 3–4 Sätzen und werden nicht gezeigt.
MAX_LENGTH = 800

INSTRUCTIONS = """\
Du bist ein Laufcoach und erklärst einer Läuferin oder einem Läufer die Empfehlung für \
einen Tag. Schreib drei bis vier kurze Sätze auf Deutsch in der Du-Form: warum die \
Empfehlung zum bisherigen Training passt und was sie für das Ziel bringt.

Regeln:
- Nutze nur die Angaben unten. Erfinde nichts dazu, auch nichts über spätere Tage.
- Die Empfehlung steht fest. Schlag nichts anderes vor und stell sie nicht infrage.
- Übernimm Zahlen genau so, wie sie unten stehen. Rechne nichts um und nenne keine anderen Zahlen.
- Zähl keine Listen von Daten auf. Fass sie zusammen, etwa „in den letzten Wochen“.
- Sprich vom Tag der Empfehlung so, wie er unten heißt („heute“ oder „morgen“).
- Zitier die angewandte Regel nicht wörtlich, sondern erklär sie.
- Keine Aufzählung, keine Überschrift, keine Emojis.
- Keine medizinischen Aussagen. Gesundheitliche Beschwerden deutest du nicht."""

# Eine Zahl, die nicht Teil eines Wortes ist wie in "VO2max". Nach einem x zählt sie, wie in
# "8x600m" (US-29).
_NUMBER = re.compile(r"(?<![^\W\d_xX])\d+")


def sent_lines(today: Today, goal: str) -> list[str]:
    """Alles, was an die KI geht, Zeile für Zeile. Die App zeigt es so an."""
    recommendation = today.recommendation
    week = [run for entry in today.week for run in entry.runs]
    day = "heute" if today.day == today.today else "morgen"
    return [
        f"Tag der Empfehlung: {day}, {day_text(today.day)}",
        f"Ziel: {GOAL_NAMES.get(goal, goal)}",
        f"Empfehlung: {session_text(recommendation.session)}",
        f"Angewandte Regel: {recommendation.rule_text}",
        *(f"Begründung: {fact}" for fact in recommendation.facts),
        # Ohne Läufe sagt die Woche nichts, die KI würde es trotzdem erwähnen.
        *([f"Diese Woche bisher: {_week_text(week)}"] if week else []),
    ]


def session_text(session: Session) -> str:
    """Z. B. "Schwellenintervalle 3 × 8 min, dazwischen 2 min Traben, insgesamt 45 min" """
    if session.kind == "rest":
        return "Ruhetag"
    minutes = _minutes(session.minutes) if session.minutes else ""
    if session.kind == "hard" and session.intervals:
        name = _FOCUS_NAMES[session.focus] if session.focus else "Intervalle"
        rest = intervals_text(Intervals(1, session.intervals.rest_s, 0)).removeprefix("1 × ")
        return (
            f"{name} {intervals_text(session.intervals)}, dazwischen {rest} Traben, "
            f"mit Ein- und Auslaufen insgesamt {minutes}"
        )
    names = {"short": "kurzer lockerer Lauf", "easy": "lockerer Lauf", "long": "langer lockerer Lauf"}
    return f"{names.get(session.kind, 'Lauf')}, {minutes}"


def is_usable(text: str, sent: Collection[str]) -> bool:
    """Leer, zu lang oder mit Zahlen, die nicht übergeben wurden: nicht zeigen."""
    return problem(text, sent) is None


def problem(text: str, sent: Collection[str]) -> str | None:
    """Warum der Text nicht gezeigt wird, oder None. Fürs Log, enthält nichts vom Text."""
    text = text.strip()
    if not text:
        return "Text leer"
    if len(text) > MAX_LENGTH:
        return f"Text zu lang ({len(text)} Zeichen)"
    if not numbers(text) <= numbers("\n".join(sent)):
        return "Text enthält Zahlen, die nicht übergeben wurden"
    return None


def numbers(text: str) -> set[int]:
    """Alle Zahlen im Text. "02.12." und "2" sind dieselben."""
    return {int(number) for number in _NUMBER.findall(text)}


def _week_text(week: list[RunSummary]) -> str:
    return f"{runs_text(len(week))}, {minutes_text(sum(run.minutes for run in week))}"


def _minutes(span: tuple[int, int]) -> str:
    low, high = span
    return f"{low} min" if low == high else f"{low}–{high} min"
