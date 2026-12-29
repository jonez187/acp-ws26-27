"""Der eigene Wochenrhythmus: An welchen Wochentagen wird üblicherweise wie gelaufen?"""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from functools import cached_property
from itertools import count as count_up, islice
from typing import Literal

from app.coach.planned import Plan, PlanKind, matches
from app.coach.training import History, Run, RunKind

# mixed: Es wird gelaufen, aber mal so und mal so. off: Es wird nicht gelaufen.
Habit = Literal["hard", "long", "easy", "mixed", "off"]
DemandingKind = Literal["hard", "long"]

# Eine Gewohnheit entsteht, wenn zwei der letzten drei gleichen Wochentage übereinstimmen.
RECENT_WEEKS = 3
# Sie bleibt, solange es drei der letzten acht sind. Ohne dieses längere Gedächtnis würde
# der Rhythmus mit jedem ausgefallenen Lauf schrumpfen und nie wieder wachsen.
MEMORY_WEEKS = 8
MIN_SAME = 2
MIN_KEPT = 3
# Ein Rhythmus braucht mehrere feste Tage, auf die die meisten Läufe fallen.
MIN_FIXED_DAYS = 2
MIN_SHARE = 2 / 3

# Eine Einheit gilt als vorgezogen, wenn sie höchstens so viele Tage vorher lief.
MOVED_DAYS = 3
# So viele Tage danach wird eine ausgefallene Einheit noch zum Nachholen vorgeschlagen.
MAKE_UP_DAYS = 2
# Ab so vielen Tagen ohne Lauf wird ein freier Tag im Rhythmus zu einem lockeren Lauf.
BREAK_DAYS = 4

# Von der anstrengendsten zur leichtesten Art, bei mehreren Läufen an einem Tag.
_BY_EFFORT: list[RunKind] = ["hard", "long", "unknown", "easy"]
# Für den langen Lauf, den das Ziel ergänzt: am liebsten Samstag, dann Sonntag, Freitag.
_LONG_RUN_WEEKDAYS = [5, 6, 4, 3, 2, 1, 0]
_PLANNED_HABITS: Mapping[PlanKind, Habit] = {
    "rest": "off",
    "easy": "easy",
    "long": "long",
    "hard": "hard",
}


@dataclass(frozen=True)
class MissedSession:
    kind: DemandingKind
    days_before: int


@dataclass(frozen=True)
class Rhythm:
    history: History
    # Eigene Planung (US-33). Sie ändert den Rhythmus nicht, geht an kommenden Tagen aber vor.
    plan: Plan = field(default_factory=dict)

    @cached_property
    def habits(self) -> dict[int, Habit]:
        """Gewohnheit je Wochentag, 0 ist Montag."""
        return {
            (self.history.day.weekday() - days) % 7: self._habit(days) for days in range(1, 8)
        }

    @cached_property
    def exists(self) -> bool:
        fixed = {
            weekday for weekday, habit in self.habits.items() if habit not in ("off", "mixed")
        }
        runs = self.history.at_usual_days.counted(1, 7 * RECENT_WEEKS)
        on_fixed_days = [run for run in runs if run.day.weekday() in fixed]
        return len(fixed) >= MIN_FIXED_DAYS and len(on_fixed_days) >= MIN_SHARE * len(runs)

    @property
    def today(self) -> Habit:
        return self.after(0)

    def after(self, days: int) -> Habit:
        """Gewohnheit so viele Tage nach der Empfehlung, 0 ist der Tag selbst. Für kommende Tage
        geht die eigene Planung vor."""
        day = self.history.day + timedelta(days=days)
        if days > 0 and day in self.plan:
            return _PLANNED_HABITS[self.plan[day].kind]
        return self.habits[day.weekday()]

    @property
    def tomorrow(self) -> Habit | None:
        """Was am Tag nach der Empfehlung ansteht, None ohne Rhythmus und Planung."""
        is_planned = self.history.day + timedelta(days=1) in self.plan
        return self.after(1) if self.exists or is_planned else None

    def runs_behind(self, weekday: int, kind: Habit | None = None) -> list[Run]:
        """Läufe an diesem Wochentag, auf Wunsch nur die einer Art."""
        ids = {
            run.id
            for run in self.history.at_usual_days.counted(1, 7 * MEMORY_WEEKS)
            if run.day.weekday() == weekday and (kind is None or self._kind([run]) == kind)
        }
        runs = [run for run in self.history.runs if run.id in ids]
        # Verschobene Läufe zählen mit, als Beispiel für den Wochentag taugen sie nicht.
        return [run for run in runs if run.day.weekday() == weekday] or runs

    def was_moved_forward(self, kind: DemandingKind, days_before: int = 0) -> bool:
        """Ist diese Einheit schon an einem anderen Tag kurz davor gelaufen worden?"""
        return any(
            self._has(kind, days)
            and not self._is_habit(kind, days)
            and not self._was_moved_back(kind, days, days_before)
            for days in range(days_before + 1, days_before + MOVED_DAYS + 1)
        )

    @cached_property
    def missed(self) -> MissedSession | None:
        """Die zuletzt ausgefallene harte oder lange Einheit."""
        kinds: list[DemandingKind] = ["hard", "long"]
        for days in range(1, MAKE_UP_DAYS + 1):
            for kind in kinds:
                if (
                    self._is_habit(kind, days)
                    and not self.history.in_break(self.history.day - timedelta(days=days))
                    and not self._was_replanned(days)
                    and not any(self._has(kind, later) for later in range(1, days + 1))
                    and not self.was_moved_forward(kind, days)
                ):
                    return MissedSession(kind, days)
        return None

    def _was_moved_back(self, kind: DemandingKind, days: int, days_before: int) -> bool:
        """Eine harte Einheit, die vor so vielen Tagen nachgeholt wurde, ersetzt nicht die
        nächste, wenn dazwischen genug Abstand liegt. Für lange Läufe reicht er nie."""
        return (
            kind == "hard"
            and days - days_before == MOVED_DAYS
            and any(run.usual_day and run.usual_day < run.day for run in self.history.on(days))
        )

    def _was_replanned(self, days_before: int) -> bool:
        """Wurde die Einheit dieses Tages verschoben oder gestrichen? Dann fehlt sie nicht."""
        day = self.history.day - timedelta(days=days_before)
        return (day in self.plan and self.plan[day].is_own) or any(
            row.from_day == day for row in self.plan.values()
        )

    def long_run_weekday(self) -> int | None:
        """Wochentag für einen langen Lauf, den es im Rhythmus noch nicht gibt."""
        for weekday in _LONG_RUN_WEEKDAYS:
            day_before = self.habits[(weekday - 1) % 7]
            if self.habits[weekday] in ("easy", "mixed") and day_before != "hard":
                return weekday
        return None

    def _habit(self, days_before: int) -> Habit:
        history = self.history.at_usual_days
        # Wochen in einer Pause oder im Wiedereinstieg zählen nicht.
        weeks = (days_before + 7 * week for week in count_up())
        counted = (days for days in weeks if not history.in_break(history.day - timedelta(days=days)))
        occurrences = [history.on(days) for days in islice(counted, MEMORY_WEEKS)]
        found = [self._kind(runs) if runs else None for runs in occurrences]
        recent = [kind for kind in found[:RECENT_WEEKS] if kind]
        kept = [kind for kind in found if kind]
        if len(recent) < MIN_SAME and len(kept) < MIN_KEPT:
            # Ein Lauf in der letzten Woche kann der Anfang eines neuen Rhythmus sein.
            return "mixed" if occurrences[0] else "off"
        # Was zuletzt üblich war, geht vor.
        for kinds, needed in ((recent, MIN_SAME), (kept, MIN_KEPT)):
            for kind, count in Counter(kinds).most_common(1):
                if count >= needed:
                    return kind
        return "mixed"

    def _kind(self, runs: list[Run]) -> Literal["hard", "long", "easy"]:
        kinds = {self._kind_of_training(run) for run in runs}
        kind = next(candidate for candidate in _BY_EFFORT if candidate in kinds)
        # Was sich nicht einordnen lässt, gilt hier als locker. Das ist vorsichtiger.
        return "easy" if kind == "unknown" else kind

    def _kind_of_training(self, run: Run) -> RunKind:
        # Ein hoher Puls beim gewöhnlichen Laufen ist keine Gewohnheit, hart zu trainieren.
        if run.is_hard and not run.is_hard_training:
            return "long" if self.history.is_long(run) else "easy"
        return self.history.kind(run)

    def _is_habit(self, kind: DemandingKind, days_before: int) -> bool:
        return self.after(-days_before) == kind

    def _has(self, kind: DemandingKind, days_before: int) -> bool:
        return any(
            run.is_hard if kind == "hard" else self.history.is_long(run)
            for run in self.history.on(days_before)
        )


def with_extra_runs(history: History) -> list[Run]:
    """Merkt sich lockere Läufe der letzten Woche, die an sonst freien Tagen dazukamen.

    So kostet ein einzelner davon keine andere Einheit, auch wenn er nicht geplant war (siehe
    planned.single_added_run). Fiel kurz davor oder danach ein üblicher lockerer Lauf aus, ersetzt
    er diesen und kam nicht dazu.
    """
    replanned = {run.usual_day for run in history.runs}
    replaced: set[date] = set()
    extra: set[int] = set()
    for run in history.between(1, 7):
        before = [other for other in history.runs if other.day < run.day]
        if run.usual_day or not before or not matches(history, run, "easy"):
            continue
        rhythm = Rhythm(history.ahead(run.day, before))
        # Nach einer Lücke schlägt der Coach den Lauf am freien Tag selbst vor.
        if (
            not rhythm.exists
            or rhythm.today != "off"
            or not rhythm.history.between(1, BREAK_DAYS)
        ):
            continue
        around = (run.day + timedelta(days=by) for by in (-1, 1, -2, 2, -3, 3))
        missed = next(
            (
                day
                for day in around
                if day < history.day
                and rhythm.habits[day.weekday()] == "easy"
                and not history.on((history.day - day).days)
                and day not in replanned | replaced
            ),
            None,
        )
        if missed:
            replaced.add(missed)
        else:
            extra.add(run.id)
    return [replace(run, is_extra=True) if run.id in extra else run for run in history.runs]
