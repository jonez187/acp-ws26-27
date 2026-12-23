"""Der eigene Wochenrhythmus: An welchen Wochentagen wird üblicherweise wie gelaufen?"""

from collections import Counter
from dataclasses import dataclass
from functools import cached_property
from typing import Literal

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

# Von der anstrengendsten zur leichtesten Art, bei mehreren Läufen an einem Tag.
_BY_EFFORT: list[RunKind] = ["hard", "long", "unknown", "easy"]
# Für den langen Lauf, den das Ziel ergänzt: am liebsten Samstag, dann Sonntag, Freitag.
_LONG_RUN_WEEKDAYS = [5, 6, 4, 3, 2, 1, 0]


@dataclass(frozen=True)
class MissedSession:
    kind: DemandingKind
    days_before: int


@dataclass(frozen=True)
class Rhythm:
    history: History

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
        runs = self.history.between(1, 7 * RECENT_WEEKS)
        on_fixed_days = [run for run in runs if run.day.weekday() in fixed]
        return len(fixed) >= MIN_FIXED_DAYS and len(on_fixed_days) >= MIN_SHARE * len(runs)

    @property
    def today(self) -> Habit:
        return self.after(0)

    def after(self, days: int) -> Habit:
        """Gewohnheit so viele Tage nach der Empfehlung, 0 ist der Tag selbst."""
        return self.habits[(self.history.day.weekday() + days) % 7]

    def runs_behind(self, weekday: int, kind: Habit | None = None) -> list[Run]:
        """Läufe an diesem Wochentag, auf Wunsch nur die einer Art."""
        return [
            run
            for run in self.history.between(1, 7 * MEMORY_WEEKS)
            if run.day.weekday() == weekday and (kind is None or self._kind([run]) == kind)
        ]

    def was_moved_forward(self, kind: DemandingKind, days_before: int = 0) -> bool:
        """Ist diese Einheit schon an einem anderen Tag kurz davor gelaufen worden?"""
        return any(
            self._has(kind, days) and not self._is_habit(kind, days)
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
                    and not any(self._has(kind, later) for later in range(1, days + 1))
                    and not self.was_moved_forward(kind, days)
                ):
                    return MissedSession(kind, days)
        return None

    def long_run_weekday(self) -> int | None:
        """Wochentag für einen langen Lauf, den es im Rhythmus noch nicht gibt."""
        for weekday in _LONG_RUN_WEEKDAYS:
            day_before = self.habits[(weekday - 1) % 7]
            if self.habits[weekday] in ("easy", "mixed") and day_before != "hard":
                return weekday
        return None

    def _habit(self, days_before: int) -> Habit:
        occurrences = [self.history.on(days_before + 7 * week) for week in range(MEMORY_WEEKS)]
        recent = [self._kind(runs) for runs in occurrences[:RECENT_WEEKS] if runs]
        kept = [self._kind(runs) for runs in occurrences if runs]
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
