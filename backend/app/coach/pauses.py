"""Trainingspausen und der Wiedereinstieg danach (US-38).

Gemeldet ist eine Pause mit "Fühl mich nicht gut" bis "Wieder fit". Danach sind so viele Tage nur
locker, wie die Pause gedauert hat, siehe easy_days. Ohne Meldung, etwa im Urlaub, sind nach
GAP_DAYS Tagen ohne Lauf die ersten beiden Läufe locker. Pausen und Wiedereinstieg zählen nicht für
Rhythmus und übliche Dauer, sonst wären beide danach verloren.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta

# Nach mehr als PAUSE_DAYS Tagen Abstand zwischen zwei Läufen (drei Wochen) dauert der
# Wiedereinstieg COMEBACK_DAYS, siehe rules._comeback.
PAUSE_DAYS, COMEBACK_DAYS = 21, 21
# Bis hierhin dauert der Wiedereinstieg so lange wie die gemeldete Pause, danach COMEBACK_DAYS.
LONGEST_SHORT_PAUSE = 14
# Ein einzelner schlechter Tag ändert nichts, ab zwei Tagen sind es mindestens MIN_EASY_DAYS.
SHORTEST_PAUSE, MIN_EASY_DAYS = 2, 3
# Ab so vielen Tagen ohne Lauf und ohne Meldung sind die ersten EASY_RUNS Läufe locker.
GAP_DAYS, EASY_RUNS = 10, 2

ONE_DAY = timedelta(days=1)


@dataclass(frozen=True)
class SickPause:
    """Eine gemeldete Pause. fit ist der erste Tag, an dem es wieder geht, None: noch nicht."""

    start: date
    fit: date | None = None

    def covers(self, day: date) -> bool:
        return self.start <= day and (self.fit is None or day < self.fit)


@dataclass(frozen=True)
class Break:
    """Eine Pause mit ihrem Wiedereinstieg, von einem Tag aus gesehen."""

    start: date
    # Erster Tag des Wiedereinstiegs und erster Tag danach.
    restart: date
    until: date
    # Tage der Pause. Nach einem Rückfall zählen die davor mit.
    days: int
    is_reported: bool


def easy_days(days: int) -> int:
    """So viele Tage nach einer gemeldeten Pause sind nur locker."""
    if days < SHORTEST_PAUSE:
        return 0
    return max(days, MIN_EASY_DAYS) if days <= LONGEST_SHORT_PAUSE else COMEBACK_DAYS


def ended_by_runs(pauses: Iterable[SickPause], run_days: Iterable[date]) -> list[SickPause]:
    """Wer wieder läuft, ist nicht mehr in der Pause, auch ohne "Wieder fit"."""
    days = sorted(set(run_days))
    ended = []
    for pause in sorted(pauses, key=lambda pause: pause.start):
        first_run = next((day for day in days if day >= pause.start), None)
        ends = [day for day in (pause.fit, first_run) if day]
        ended.append(replace(pause, fit=min(ends, default=None)))
    return ended


def find_breaks(
    pauses: Sequence[SickPause], run_days: Iterable[date], day: date
) -> tuple[Break, ...]:
    """Alle Pausen vor diesem Tag, gemeldete zuletzt. An einem Tag in der Pause gilt, was wäre,
    wenn es ab diesem Tag wieder ginge."""
    days = sorted(set(run_days))
    return (*_gaps(days, day), *_reported(pauses, days, day))


def _reported(pauses: Sequence[SickPause], run_days: list[date], day: date) -> list[Break]:
    found: list[Break] = []
    for pause in pauses:
        if pause.start > day:
            continue
        fit = min(pause.fit or day, day)
        start, length = pause.start, (fit - pause.start).days
        if found and pause.start <= found[-1].until:
            # Ein Rückfall, bevor der Wiedereinstieg vorbei war.
            before = found.pop()
            start, length = before.start, before.days + length
        until = fit + timedelta(days=easy_days(length))
        if length > LONGEST_SHORT_PAUSE:
            # Der lange Wiedereinstieg zählt erst ab dem ersten Lauf.
            first_run = next((run for run in run_days if fit <= run < day), day)
            until = first_run + timedelta(days=COMEBACK_DAYS)
        found.append(Break(start, fit, until, length, is_reported=True))
    return [pause for pause in found if pause.days >= SHORTEST_PAUSE]


def _gaps(run_days: list[date], day: date) -> list[Break]:
    found = []
    ends = [*run_days[1:], day]
    for index, (last, restart) in enumerate(zip(run_days, ends)):
        idle = (restart - last).days - 1
        # Längere Pausen behandelt rules._comeback.
        if not GAP_DAYS <= idle < PAUSE_DAYS:
            continue
        easy = run_days[index + 1 : index + 1 + EASY_RUNS]
        until = (easy[-1] if len(easy) == EASY_RUNS else day) + ONE_DAY
        found.append(Break(last + ONE_DAY, restart, until, idle, is_reported=False))
    return found
