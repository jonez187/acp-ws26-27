"""Die nächsten 7 Tage planen: Was geht wo, und was folgt daraus? (US-33)

Der Coach plant vor, die Person ändert, der Coach prüft mit. Geprüft wird immer die ganze
Planung, unter der Annahme, dass jeder Tag so gelaufen wird. Dazu kommen die 7 Tage danach: Fällt
dort durch die Planung eine harte oder lange Einheit aus, soll das niemand erst merken, wenn es so
weit ist.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from app.coach.planned import (
    Plan,
    PlanKind,
    PlannedDay,
    matches,
    plan_kind,
    single_added_run,
)
from app.coach.preview import assumed_run, is_own_day
from app.coach.rules import (
    REST,
    PlanFit,
    PlanLevel,
    Session,
    expected_session,
    has_volume_increased,
    is_held_back,
    nominal_minutes,
    plan_fit,
)
from app.coach.training import LOOKBACK_DAYS, History, Run
from app.coach.wording import weekday_text

LEVELS: list[PlanLevel] = ["fits", "not_ideal", "impossible"]
KINDS: list[PlanKind] = ["rest", "easy", "hard", "long"]

# So viele Tage lassen sich planen, und so viele danach werden mit geprüft.
WINDOW, AHEAD = 7, 7
# Minuten aller geplanten Tage, verglichen mit der stärksten der letzten drei Wochen.
VOLUME_NOT_IDEAL, VOLUME_IMPOSSIBLE = 1.3, 1.5
VOLUME_WEEKS = 3
# Höchstens so weit liegen der alte und der neue Tag einer verschobenen Einheit auseinander.
MAX_MOVE_DAYS = 6
# So kurz vor dem üblichen Tag gilt eine Einheit als vorgezogen und fällt nicht aus.
MOVED_BEFORE_DAYS = 3
# Um höchstens so viele Tage verschiebt der Coach selbst etwas, um ein Problem zu lösen.
SOLUTION_DAYS = 2

_LOST_NAMES: dict[PlanKind, str] = {"long": "Dein langer Lauf", "hard": "Deine harte Einheit"}
_BEFORE = {"long": "der lange Lauf", "hard": "die harte Einheit"}
_TOO_MUCH = "du davor deutlich mehr läufst als zuletzt"


@dataclass(frozen=True)
class Verdict:
    """Wie gut eine Planung passt."""

    level: PlanLevel = "fits"
    reason: str | None = None

    @property
    def rank(self) -> int:
        return LEVELS.index(self.level)


@dataclass(frozen=True)
class Lost:
    """Eine übliche Einheit nach den geplanten Tagen, die durch die Planung ausfällt."""

    kind: PlanKind
    day: date
    # Warum, als Nebensatz mit "weil".
    reason: str | None = None


@dataclass(frozen=True)
class Checked:
    kinds: tuple[PlanKind, ...]
    later: Mapping[date, PlanKind]
    sessions: tuple[Session, ...]
    after: tuple[Session, ...]
    lost: Lost | None
    # Ohne und mit den Tagen danach.
    within: Verdict
    verdict: Verdict


@dataclass(frozen=True)
class DayOption:
    """Was passiert, wenn ein Tag so geändert wird."""

    day: date
    kind: PlanKind
    verdict: Verdict


@dataclass(frozen=True)
class MoveOption:
    """Was passiert, wenn zwei Tage ihre Einheiten tauschen."""

    days: tuple[date, date]
    verdict: Verdict


@dataclass(frozen=True)
class Solution:
    """Eine zweite Einheit, die mitverschoben wird, damit die Planung geht."""

    kind: PlanKind
    day: date
    # Die ganze Planung damit.
    kinds: tuple[PlanKind, ...]
    later: Mapping[date, PlanKind]


@dataclass
class Planner:
    """Prüft Planungen ab dem Tag der Empfehlung.

    first: was für diesen Tag gilt, mit Hinweis, Rückmeldung und Entscheidung. first_coach: was die
    Regeln ohne diese vorschlagen. plan: von planned.active_plan.
    """

    goal: str
    history: History
    first: Session
    first_coach: Session
    plan: Plan
    decided_days: Collection[date] = ()
    # Die Vorschläge des Coaches. Beim Rückgängigmachen die von damals, sonst berechnet.
    coach: tuple[PlanKind, ...] = ()
    # Was geplant war, aber nicht mehr geht.
    problems: dict[date, PlanFit] = field(default_factory=dict)
    # Tage, an denen der Coach nur wegen des Umfangs nichts Hartes oder Langes vorschlägt.
    held_back: list[date] = field(default_factory=list)
    # Die geltende Planung und Einheiten nach den 7 Tagen.
    kinds: tuple[PlanKind, ...] = ()
    later: dict[date, PlanKind] = field(default_factory=dict)
    _fits: dict[object, PlanFit] = field(default_factory=dict)
    _checked: dict[object, Checked] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.days = [self.history.day + timedelta(days=offset) for offset in range(WINDOW)]
        self._settle()
        self._nominal = nominal_minutes(self.history)
        coach_rows = self._rows(self.coach, {})
        self._coach_after = self._after(self.coach, coach_rows)
        self._coach_minutes = self._minutes(coach_rows)
        weeks = self.history.at_usual_days
        self._strongest_weeks = [
            max(
                weeks.most_minutes(back + 7 * week + 1, back + 7 * week + 7)
                for week in range(VOLUME_WEEKS)
            )
            for back in range(WINDOW)
        ]
        self._now_minutes = self._minutes(self._rows(self.kinds, self.later))
        self.later = self._pinned(self.kinds, self.later) if self.later else {}

    # --- Was gerade gilt ---

    def _settle(self) -> None:
        """Geht die geltende Planung durch. Was nicht mehr geht, ersetzt der Vorschlag des Coaches,
        so wie am Tag selbst. Tage ohne Planung füllt er auch."""
        plan = dict(self.plan)
        kinds: list[PlanKind] = []
        coach: list[PlanKind] = []
        runs = list(self.history.runs)
        for offset, day in enumerate(self.days):
            ahead, row = self.history.ahead(day, runs), plan.get(day)
            if offset == 0:
                session = self.first
            elif row and (fit := plan_fit(self.goal, ahead, plan)).level != "impossible":
                session = fit.session
            else:
                if row:
                    self.problems[day] = fit
                    del plan[day]
                session = expected_session(self.goal, ahead, self.decided_days, plan)
            kind = plan_kind(session.kind)
            if row and row.kind != kind:
                plan.pop(day, None)
            expected = plan_kind(self.first_coach.kind) if offset == 0 else kind
            kinds.append(kind)
            coach.append(row.coach_kind if row else expected)
            if kind == coach[-1] == "easy" and is_held_back(self.goal, ahead, plan):
                self.held_back.append(day)
            if session != REST:
                runs.append(assumed_run(-1 - offset, day, session, plan))
        self.kinds, self.coach = tuple(kinds), self.coach or tuple(coach)
        self.later = {
            day: row.kind
            for day, row in plan.items()
            if day > self.days[-1] and row.kind != "rest"
        }

    @property
    def current(self) -> Checked:
        return self.check(self.kinds, self.later)

    def after_days(self, checked: Checked) -> list[tuple[date, Session]]:
        first = self.history.day + timedelta(days=WINDOW)
        return [(first + timedelta(days=n), session) for n, session in enumerate(checked.after)]

    @property
    def is_own(self) -> bool:
        return self.kinds != self.coach or bool(self.later)

    # --- Eine Planung prüfen ---

    def check(self, kinds: Sequence[PlanKind], later: Mapping[date, PlanKind]) -> Checked:
        """Prüft die 7 Tage und die 7 danach."""
        kinds = tuple(kinds)
        key = (kinds, tuple(sorted(later.items())))
        if key not in self._checked:
            self._checked[key] = self._check(kinds, later)
        return self._checked[key]

    def _check(self, kinds: tuple[PlanKind, ...], later: Mapping[date, PlanKind]) -> Checked:
        rows = self._rows(kinds, later)
        fits = self._walk(kinds, rows)
        sessions = tuple(fit.session for fit in fits)
        volume = self._volume(rows)
        verdicts = [Verdict(fit.level, fit.reason) for fit in fits]
        # Der erste schwerste Grund zählt, der Umfang nach den Tagen.
        within = max([*verdicts, volume], key=lambda verdict: verdict.rank)
        if within.level == "fits":
            within = Verdict()
        if within.level == "impossible":
            # Wie es danach weitergeht, ist dann ohne Bedeutung.
            return Checked(kinds, later, sessions, (), None, within, within)
        after = self._after(kinds, rows)
        lost = self._lost(kinds, sessions, after, rows)
        verdict = within
        if lost:
            # Was ausfällt zuerst, dafür gibt es oft eine Lösung.
            reasons = [_lost_text(lost), None if lost.reason == _TOO_MUCH else within.reason]
            verdict = Verdict("not_ideal", " ".join(reason for reason in reasons if reason))
        return Checked(kinds, later, sessions, after, lost, within, verdict)

    def _walk(self, kinds: Sequence[PlanKind], rows: Plan) -> list[PlanFit]:
        fits: list[PlanFit] = []
        runs = list(self.history.runs)
        for offset, day in enumerate(self.days):
            if offset == 0 and kinds[0] == plan_kind(self.first.kind):
                # Das gilt schon, mit allem, was für den Tag entschieden wurde.
                fit = PlanFit(self.first)
            else:
                # Was für einen Tag gilt, hängt an den Tagen davor und am nächsten.
                until = [rows[known] for known in self.days[: offset + 1]]
                seen = [(row.kind, row.from_day) for row in until]
                next_day = rows.get(day + timedelta(days=1))
                key = (*seen, next_day.kind if next_day else None)
                if key not in self._fits:
                    self._fits[key] = plan_fit(self.goal, self.history.ahead(day, runs), rows)
                fit = self._fits[key]
            fits.append(fit)
            if fit.session != REST:
                runs.append(assumed_run(-1 - offset, day, fit.session, rows))
        return fits

    def _after(self, kinds: Sequence[PlanKind], rows: Plan) -> tuple[Session, ...]:
        runs = list(self.history.runs)
        for offset, (day, fit) in enumerate(zip(self.days, self._walk(kinds, rows))):
            if fit.session != REST:
                runs.append(assumed_run(-1 - offset, day, fit.session, rows))
        sessions = []
        for offset in range(WINDOW, WINDOW + AHEAD):
            day = self.history.day + timedelta(days=offset)
            ahead = self.history.ahead(day, runs)
            session = expected_session(self.goal, ahead, self.decided_days, rows)
            sessions.append(session)
            if session != REST:
                runs.append(assumed_run(-1 - offset, day, session, rows))
        return tuple(sessions)

    def _minutes(self, rows: Plan) -> list[float]:
        """Minuten von je 7 Tagen: ab heute, ab gestern und so weiter.

        Was in den Tagen davor schon dazukam, zählt so mit. Sonst ginge jeden Tag einer mehr.
        Verschobenes zählt an seinem ursprünglichen Tag.
        """
        past = self.history.at_usual_days
        planned = [(rows[day].from_day or day, self._nominal[rows[day].kind]) for day in self.days]
        found = []
        for back in range(WINDOW):
            first, last = self._period(back)
            found.append(
                (past.minutes(1, back) if back else 0.0)
                + sum(minutes for day, minutes in planned if first <= day <= last)
            )
        return found

    def _period(self, back: int) -> tuple[date, date]:
        first = self.history.day - timedelta(days=back)
        return first, first + timedelta(days=WINDOW - 1)

    def _volume(self, rows: Plan) -> Verdict:
        """Für alle Tage zusammen: An welchem ein zusätzlicher Lauf liegt, ändert daran nichts."""
        if self.history.runs[0].day > self.history.day - timedelta(days=LOOKBACK_DAYS):
            return Verdict()
        found = Verdict()
        coming = {day: row for day, row in rows.items() if day >= self.history.day}
        for back, minutes in enumerate(self._minutes(rows)):
            strongest = self._strongest_weeks[back]
            # Was der Coach selbst vorschlägt und ein einzelner lockerer Lauf mehr sind nie zu viel.
            if minutes <= self._coach_minutes[back] or single_added_run(
                self.history, rows, *self._period(back), coming
            ):
                continue
            # Eine Planung, die schon gilt, lässt sich weiter umstellen.
            if minutes > max(VOLUME_IMPOSSIBLE * strongest, self._now_minutes[back]):
                return Verdict("impossible", "Das wäre viel mehr, als du zuletzt gelaufen bist.")
            if minutes > VOLUME_NOT_IDEAL * strongest:
                found = Verdict("not_ideal", "Das ist mehr, als du zuletzt gelaufen bist.")
        return found

    def _lost(
        self,
        kinds: Sequence[PlanKind],
        sessions: Sequence[Session],
        after: Sequence[Session],
        rows: Plan,
    ) -> Lost | None:
        usual = [plan_kind(session.kind) for session in self._coach_after]
        planned = [plan_kind(session.kind) for session in after]
        demanding: list[PlanKind] = ["long", "hard"]
        for kind in demanding:
            if kind not in usual or kind in planned:
                continue
            offset = WINDOW + usual.index(kind)
            before = kinds[max(offset - MOVED_BEFORE_DAYS, 0) :]
            if kind not in before:
                day = self.history.day + timedelta(days=offset)
                reason = self._lost_reason(day, [*sessions, *after][:offset], rows)
                return Lost(kind, day, reason)
        return None

    def _lost_reason(self, day: date, sessions: Sequence[Session], rows: Plan) -> str | None:
        runs = [
            *self.history.runs,
            *(
                assumed_run(-1 - offset, self.history.day + timedelta(days=offset), session, rows)
                for offset, session in enumerate(sessions)
                if session != REST
            ),
        ]
        if sessions[-1].kind in _BEFORE:
            weekday = weekday_text((day - timedelta(days=1)).weekday())
            return f"am {weekday} davor {_BEFORE[sessions[-1].kind]} liegt"
        return _TOO_MUCH if has_volume_increased(self.history.ahead(day, runs), rows) else None

    def _rows(
        self, kinds: Sequence[PlanKind], later: Mapping[date, PlanKind]
    ) -> dict[date, PlannedDay]:
        """Die Planung mit dem ursprünglichen Tag jeder verschobenen Einheit.

        Er ergibt sich aus dem Vergleich mit dem Vorschlag des Coaches. So ist es egal, in welchen
        Schritten umgestellt wurde.
        """
        past = {day: row for day, row in self.plan.items() if day < self.history.day}
        coach = {day: row.coach_kind for day, row in past.items()}
        planned = {day: row.kind for day, row in past.items()}
        coach.update(zip(self.days, self.coach))
        planned.update(zip(self.days, kinds))
        if later:
            for offset, session in enumerate(self._coach_after):
                day = self.history.day + timedelta(days=WINDOW + offset)
                coach[day] = plan_kind(session.kind)
                is_moved = coach[day] in later.values()
                planned[day] = later.get(day, "rest" if is_moved else coach[day])
        used = {row.from_day for row in past.values()}
        origins: dict[date, date] = {}
        for kind in KINDS[1:]:
            gone = [
                day
                for day in sorted(coach)
                if coach[day] == kind != planned[day]
                and day not in used
                and not self._was_run(day, kind)
            ]
            new = [
                day
                for day in sorted(planned)
                if day >= self.history.day and planned[day] == kind != coach[day]
            ]
            # Das nächste Paar zuerst: Kommt ein Lauf dazu, gilt der weiter entfernte als neu.
            pairs = sorted((abs((day - other).days), day, other) for day in new for other in gone)
            for distance, day, other in pairs:
                if distance <= MAX_MOVE_DAYS and day not in origins and other in gone:
                    origins[day] = other
                    gone.remove(other)
        rows = dict(past)
        # Auch der ursprüngliche Tag einer später eingeplanten Einheit, er bleibt sonst nicht frei.
        for day in [*self.days, *later, *(origins[day] for day in later if day in origins)]:
            rows[day] = PlannedDay(planned[day], coach[day], origins.get(day), self.history.day)
        return rows

    def _was_run(self, day: date, kind: PlanKind) -> bool:
        if day >= self.history.day:
            return False
        runs = self.history.on((self.history.day - day).days)
        return any(matches(self.history, run, kind) for run in runs)

    # --- Was sich ändern lässt ---

    def moves(self) -> list[MoveOption]:
        return [
            MoveOption((self.days[a], self.days[b]), self._option(_swapped(self.kinds, a, b)))
            for a in range(WINDOW)
            for b in range(a + 1, WINDOW)
            if self.kinds[a] != self.kinds[b]
        ]

    def changes(self) -> list[DayOption]:
        return [
            DayOption(day, kind, self._option(_changed(self.kinds, offset, kind)))
            for offset, day in enumerate(self.days)
            for kind in KINDS
            if kind != self.kinds[offset]
        ]

    def _option(self, kinds: Sequence[PlanKind]) -> Verdict:
        return self.check(kinds, self.kept(kinds, self.later)).verdict

    def kept(
        self, kinds: Sequence[PlanKind], later: Mapping[date, PlanKind]
    ) -> dict[date, PlanKind]:
        """Von den Einheiten nach den 7 Tagen nur die, die noch gebraucht werden und gehen."""
        if not later:
            return {}
        lost = self.check(kinds, {}).lost
        is_needed = any(
            (lost and lost.kind == kind) or list(kinds).count(kind) < self.coach.count(kind)
            for kind in later.values()
        )
        if not is_needed:
            return {}
        pinned = self._pinned(kinds, later)
        return pinned if self.check(kinds, pinned).within.level != "impossible" else {}

    def _pinned(
        self, kinds: Sequence[PlanKind], later: Mapping[date, PlanKind]
    ) -> dict[date, PlanKind]:
        rows = self._rows(kinds, later)
        after = self._after(kinds, rows)
        return {
            day: kind
            for offset, session in enumerate(after)
            if (day := self.history.day + timedelta(days=WINDOW + offset)) in later
            and (kind := later[day]) == plan_kind(session.kind)
            and is_own_day(rows, day, session)
        }

    # --- Lösungen ---

    def solve_move(self, checked: Checked, target: int) -> Solution | None:
        """Die kleinste zweite Verschiebung, mit der die Planung geht. target bleibt, wie es ist."""
        kinds = checked.kinds
        best: tuple[int, Solution] | None = None
        for a in range(WINDOW):
            for b in range(max(a - SOLUTION_DAYS, 0), min(a + SOLUTION_DAYS, WINDOW - 1) + 1):
                if target in (a, b) or kinds[a] == "rest" or kinds[b] != "rest":
                    continue
                found = _swapped(kinds, a, b)
                later = self.kept(found, checked.later)
                verdict = self.check(found, later).verdict
                if verdict.level == "impossible":
                    continue
                cost = 9 * verdict.rank + abs(a - b)
                if best is None or cost < best[0]:
                    best = cost, Solution(kinds[a], self.days[b], found, later)
        return best[1] if best else None

    def solve_lost(self, checked: Checked) -> Solution | None:
        """Ein Tag kurz neben dem üblichen, an den die ausfallende Einheit passt."""
        lost = checked.lost
        if lost is None:
            return None
        usual = {plan_kind(session.kind) for session in self._coach_after} & {"hard", "long"}
        for shift in (1, -1, 2, -2):
            day = lost.day + timedelta(days=shift)
            offset = (day - self.history.day).days - WINDOW
            if not 0 <= offset < AHEAD or checked.after[offset] != REST:
                continue
            later: dict[date, PlanKind] = {**checked.later, day: lost.kind}
            found = self.check(checked.kinds, later)
            if found.within.rank > checked.within.rank or not found.after:
                continue
            kinds = [plan_kind(session.kind) for session in found.after]
            before = checked.kinds[-MOVED_BEFORE_DAYS:]
            if kinds[offset] == lost.kind and usual <= {*kinds, *before}:
                return Solution(lost.kind, day, checked.kinds, later)
        return None

    # --- Speichern ---

    def rows_to_store(
        self, kinds: Sequence[PlanKind], later: Mapping[date, PlanKind]
    ) -> dict[date, PlannedDay]:
        """Alle kommenden Tage der Planung. Leer, wenn der Coach sie ohnehin so vorschlägt."""
        if tuple(kinds) == self.coach and not later:
            past = {day: row for day, row in self.plan.items() if day < self.history.day}
            unplanned = Planner(
                self.goal, self.history, self.first, self.first_coach, past, self.decided_days
            )
            if unplanned.kinds == self.coach:
                return {}
        first = self.history.day
        rows = {day: row for day, row in self._rows(kinds, later).items() if day >= first}
        if kinds[0] == plan_kind(self.first.kind) != self.coach[0] and first not in self.plan:
            # Geändert hat den Tag ein Hinweis oder eine Rückmeldung, nicht die Planung.
            del rows[first]
        return rows


def _swapped(kinds: Sequence[PlanKind], a: int, b: int) -> tuple[PlanKind, ...]:
    swapped = list(kinds)
    swapped[a], swapped[b] = swapped[b], swapped[a]
    return tuple(swapped)


def _changed(kinds: Sequence[PlanKind], offset: int, kind: PlanKind) -> tuple[PlanKind, ...]:
    return (*kinds[:offset], kind, *kinds[offset + 1 :])


def _lost_text(lost: Lost) -> str:
    day = f"{weekday_text(lost.day.weekday())}, {lost.day.day}.{lost.day.month}."
    because = f", weil {lost.reason}" if lost.reason else ""
    return f"{_LOST_NAMES[lost.kind]} am {day} fällt dann aus{because}."
