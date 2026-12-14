"""Was die KI nach einem Hinweis zum Tag wählen darf (US-15).

Zur Wahl steht, was die Regeln an diesem Tag erlauben: die geplante Einheit, ihre leichteren
Alternativen, der kurze Lauf von "Weniger Zeit" (US-08) und ein Ruhetag. Bieten die Regeln
etwas Härteres an (Angebot oder Nachholen, US-17) oder erlauben sie auf Wunsch mehr (ein
kurzer Lauf am freien Tag, hart, ein vorgezogener langer Lauf), steht auch das zur Wahl. Bei
Beschwerden nur, was leichter ist als geplant.

Was geht, aber nicht ideal ist, darf die KI nicht wählen, nur vorschlagen (US-27).
"""

import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any

from app.coach.rules import REST, Caution, Recommendation, Session, less_time_session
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
    # Was zur Wahl stand, danach was die KI nur vorschlagen durfte.
    options: tuple[Session, ...]
    chosen: int
    # Begründung der KI.
    reason: str
    model: str
    # Index des Vorschlags, über den die Person selbst entscheidet: ein lockerer Lauf statt
    # eines nicht möglichen Wunsches (US-26) oder ein Wunsch, der nicht ideal ist (US-27).
    alternative_index: int | None = None
    # None: noch offen, False: verworfen.
    accepted: bool | None = None

    @property
    def session(self) -> Session:
        if self.accepted and self.alternative is not None:
            return self.alternative
        return self.options[self.chosen]

    @property
    def alternative(self) -> Session | None:
        if self.alternative_index is None:
            return None
        return self.options[self.alternative_index]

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


def suggestions(recommendation: Recommendation, text: str) -> list[Caution]:
    """Was geht, aber nicht ideal ist. Bei Beschwerden nichts."""
    if has_complaint(text):
        return []
    found = options(recommendation, text)
    return [caution for caution in recommendation.with_caution if caution.session not in found]


def alternative(
    data: object,
    found: Sequence[Session],
    suggested: Sequence[Caution],
    chosen: int,
    text: str,
) -> int | None:
    """Index des Vorschlags aus der Antwort der KI in found und danach suggested, None wenn
    keiner passt.

    Erlaubt ist, was die Regeln dafür freigeben, und bei einem Ruhetag auch ein lockerer oder
    kurzer Lauf. So kommt nichts Hartes oder Langes durch die Hintertür, auch wenn die KI
    etwas anderes nennt. Nennt sie keinen passenden, folgt der Vorschlag aus ihrem Wunsch.
    """
    if not isinstance(data, dict) or has_complaint(text):
        return None
    number = data.get("alternative")
    # bool ist in Python auch ein int.
    if isinstance(number, int) and not isinstance(number, bool):
        if len(found) < number <= len(found) + len(suggested):
            return number - 1
        if 1 <= number <= len(found) and _easy_instead_of_rest(found, chosen, number - 1):
            return number - 1
    return _from_wish(data.get("wunsch"), found, suggested, chosen)


def _easy_instead_of_rest(found: Sequence[Session], chosen: int, index: int) -> bool:
    return found[chosen] == REST and found[index].kind in ("easy", "short")


def _from_wish(
    wish: object, found: Sequence[Session], suggested: Sequence[Caution], chosen: int
) -> int | None:
    """Der Vorschlag, der zum Wunsch gehört. Die KI vergisst ihn manchmal, dann fehlte er bei
    derselben Frage mal und mal nicht."""
    if wish not in ("hart", "lang", "laufen"):
        return None
    kind = {"hart": "hard", "lang": "long"}.get(wish)
    if kind and found[chosen].kind != kind:
        for index, caution in enumerate(suggested):
            if caution.session.kind == kind:
                return len(found) + index
    for index in range(len(found)):
        if _easy_instead_of_rest(found, chosen, index):
            return index
    return None


def is_still_valid(note: Note, recommendation: Recommendation) -> bool:
    """Gilt der Hinweis noch? Nicht mehr, wenn die Regeln inzwischen etwas anderes planen."""
    return note.planned == recommendation.session and list(note.options) == offered(
        recommendation, note.text
    )


def offered(recommendation: Recommendation, text: str) -> list[Session]:
    """Alles, was die KI nennen darf, in der Reihenfolge der Nummern."""
    cautions = suggestions(recommendation, text)
    return [*options(recommendation, text), *(caution.session for caution in cautions)]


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
