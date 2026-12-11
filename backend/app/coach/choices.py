"""Was die KI nach einem Hinweis zum Tag wählen darf (US-15).

Zur Wahl steht, was die Regeln an diesem Tag erlauben: die geplante Einheit, ihre leichteren
Alternativen, der kurze Lauf von "Weniger Zeit" (US-08) und ein Ruhetag. Bieten die Regeln
etwas Härteres an (Angebot oder Nachholen, US-17) oder erlauben sie auf Wunsch mehr (ein
kurzer Lauf am freien Tag, hart, ein vorgezogener langer Lauf), steht auch das zur Wahl. Bei
Beschwerden nur, was leichter ist als geplant.
"""

import re
from dataclasses import asdict, dataclass
from typing import Any

from app.coach.rules import REST, Recommendation, Session, less_time_session
from app.coach.training import Intervals

MAX_TEXT_LENGTH = 500

# Beschwerden, auch umgangssprachlich. Lieber einmal zu vorsichtig: "keine Schmerzen mehr"
# zählt auch.
_COMPLAINT = re.compile(
    r"schmerz|weh\b|wehtu|krank|verletz|erkält|fieber|zwick|\bzieht\b|\bziept?\b|übel|"
    r"schwindel|husten|schnupfen|grippe|infekt|entzünd|geschwoll|verstauch|umgeknickt|"
    r"sticht|stechen|prell|zerr|muskelkater|blase|kreislauf|asthma|atemnot|herzrasen",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Note:
    """Hinweis zum Tag und was die KI daraufhin gewählt hat."""

    text: str
    # Was die Regeln geplant hatten.
    planned: Session
    # Was zur Wahl stand.
    options: tuple[Session, ...]
    chosen: int
    # Begründung der KI.
    reason: str
    model: str

    @property
    def session(self) -> Session:
        return self.options[self.chosen]

    @property
    def complaint(self) -> bool:
        return has_complaint(self.text)


def has_complaint(text: str) -> bool:
    return _COMPLAINT.search(text) is not None


def options(recommendation: Recommendation, text: str) -> list[Session]:
    """Was die KI wählen darf, die geplante Einheit zuerst. Leer bei "Fühl mich nicht gut"."""
    if recommendation.rule == "unwell":
        return []
    planned, proposal = recommendation.session, recommendation.proposal
    shorter = [less_time_session(planned)] if planned.kind != "rest" else []
    # Der Ruhetag ist das Leichteste und steht immer am Ende.
    lighter = [*(s for s in recommendation.alternatives if s != REST), *shorter, REST]
    if has_complaint(text):
        found = [session for session in lighter if session != planned] or [REST]
    else:
        harder = [proposal.session] if proposal and proposal.choice != "accept" else []
        harder.extend(recommendation.on_request)
        found = [planned, *harder, *lighter]
    return list(dict.fromkeys(found))


def is_still_valid(note: Note, recommendation: Recommendation) -> bool:
    """Gilt der Hinweis noch? Nicht mehr, wenn die Regeln inzwischen etwas anderes planen."""
    return note.planned == recommendation.session and list(note.options) == options(
        recommendation, note.text
    )


def session_to_json(session: Session) -> dict[str, Any]:
    return asdict(session)


def session_from_json(data: dict[str, Any]) -> Session:
    minutes, intervals = data.get("minutes"), data.get("intervals")
    return Session(
        kind=data["kind"],
        minutes=(minutes[0], minutes[1]) if minutes else None,
        intervals=Intervals(**intervals) if intervals else None,
        focus=data.get("focus"),
        stage=data.get("stage"),
    )
