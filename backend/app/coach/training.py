"""Einordnung der Läufe und Rückblick auf das bisherige Training.

Alle Schwellenwerte sind Heuristiken und nicht wissenschaftlich validiert. Sie stehen
im Wiki auf der Seite "Trainingslogik".
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, tzinfo
from functools import cached_property
from math import floor
from statistics import median, quantiles
from typing import TYPE_CHECKING, Any, Literal, Protocol

from app.coach.pauses import PAUSE_DAYS, Break, SickPause, find_breaks

if TYPE_CHECKING:
    from app.coach.zones import Zones

RunKind = Literal["hard", "long", "easy", "unknown"]
Focus = Literal["threshold", "vo2max"]

# Hart mit Puls: Mindestens dieser Anteil der Zeit liegt über der Mitte von Zone 4 (US-34).
# Dafür muss der Puls für genug Zeit vorliegen.
HARD_HR_SHARE = 0.15
MIN_HR_COVERAGE = 0.5
# Sind die Zonen nur geschätzt, zählt auch der eigene übliche Puls: So weit darüber ist es
# anstrengend. Üblich ist der mittlere Puls der ruhigeren Hälfte der Läufe aus so vielen Tagen.
# Kürzere Aufzeichnungen sind oft nur Ein- oder Auslaufen.
HARD_OVER_USUAL = 1.12
# So weit über dem üblichen Puls hebt sich ein harter Lauf von den übrigen ab.
STANDS_OUT_OVER_USUAL = 1.10
USUAL_HR_DAYS = 56
USUAL_HR_MIN_RUNS = 4
USUAL_HR_MIN_SECONDS = 15 * 60
# Erst nach etwa so langer Belastung zeigt der Puls, wie hart ein Abschnitt ist.
FOCUS_MIN_WORK_S = 180
# Einzelne Ausreißer des Sensors sollen nicht als maximale Herzfrequenz gelten.
MAX_HR_MIN_SECONDS = 10
# Wer nie hart läuft, erreicht sein Maximum nicht. Der höchste gemessene Wert gilt nur,
# wenn er deutlich über dem üblichen Puls liegt. Sonst wäre jeder Lauf hart.
MAX_HR_OVER_USUAL = 1.2
# Maximaler Puls nach dem Alter: 208 - 0,7 * Alter. Einzelne Personen liegen oft 10 Schläge
# daneben.
MAX_HR_AT_BIRTH = 208
MAX_HR_PER_YEAR = 0.7

# Hart ohne Puls: Die schnellsten 2 Minuten sind so viel schneller als die mittlere
# Pace der letzten Wochen. Dafür braucht es genug Läufe. In lockeren Läufen sind sie durch
# Gefälle oder einen Endspurt oft gut 10 % schneller.
HARD_PACE_FACTOR = 0.82
MIN_RUNS_FOR_PACE = 3

# So viele Tage fließen in übliche Dauer, Lauftage und Richtwerte ein.
LOOKBACK_WEEKS = 4
LOOKBACK_DAYS = 7 * LOOKBACK_WEEKS
USUAL_MIN_MINUTES, USUAL_MAX_MINUTES = 20, 75
USUAL_DAYS_MIN, USUAL_DAYS_MAX = 2, 6

# Lang ist ein Lauf ab diesem Vielfachen der üblichen Dauer, und mindestens so viele
# Minuten länger. Sonst wären bei kurzen üblichen Läufen schon wenige Minuten mehr lang.
LONG_FACTOR = 1.2
LONG_MIN_EXTRA = 15
# Harte Läufe dauern mit Ein- und Auslaufen oft etwas länger und sind erst deutlich
# darüber auch lang, z. B. ein Wettkampf.
LONG_FACTOR_IF_HARD = 1.25
LONG_MAX_MINUTES = 150
# Damit auch bei langer üblicher Dauer ein langer Lauf möglich bleibt.
LONG_THRESHOLD_MAX = 140
LONG_RUNS_FOR_BASE = 3

# Läufe am selben Tag mit höchstens so viel Pause dazwischen sind eine Einheit, etwa getrennt
# aufgezeichnetes Ein- und Auslaufen (US-32).
SESSION_GAP = timedelta(minutes=30)


@dataclass(frozen=True)
class Intervals:
    count: int
    work_s: int
    rest_s: int


class StoredRun(Protocol):
    """Die Angaben eines gespeicherten Laufs, die für die Empfehlung gebraucht werden."""

    id: int
    start_time: datetime
    distance_m: float
    moving_time_s: float
    elapsed_time_s: float
    avg_pace_s_per_km: float
    effort: dict[str, Any] | None


@dataclass(frozen=True)
class Run:
    id: int
    # Tag in Ortszeit.
    day: date
    distance_m: float
    minutes: float
    # None: Die Daten reichen für die Einordnung nicht aus.
    is_hard: bool | None
    intervals: Intervals | None = None
    # Art der Intervalle, wenn der Puls sie zeigt. None: Es zählt die Länge der Abschnitte.
    focus: Focus | None = None
    # Hebt sich ein harter Lauf von den übrigen ab? Wer schon beim lockeren Laufen einen hohen
    # Puls hat, strengt sich an, trainiert aber nicht gezielt hart.
    stands_out: bool = True
    # Bei einer Einheit aus mehreren Aufzeichnungen ihre ids, die älteste zuerst. id ist die
    # wichtigste.
    part_ids: tuple[int, ...] = ()
    # Ursprünglicher Tag eines verschobenen Laufs, siehe app/coach/planned.py (US-33).
    usual_day: date | None = None
    # Lockerer Lauf zusätzlich zu den üblichen, auch ohne Planung (rhythm.with_extra_runs).
    is_extra: bool = False

    @property
    def parts(self) -> int:
        return max(len(self.part_ids), 1)

    @property
    def is_hard_training(self) -> bool:
        return bool(self.is_hard) and self.stands_out


def highest_hr(runs: Iterable[StoredRun]) -> int | None:
    """Höchste gehaltene Herzfrequenz aller Läufe. None ohne Puls."""
    highest: int | None = None
    for run in runs:
        seconds = 0.0
        for hr, duration in sorted(hr_seconds(run).items(), reverse=True):
            seconds += duration
            if seconds >= MAX_HR_MIN_SECONDS:
                highest = max(highest or 0, hr)
                break
    return highest


def measured_max_hr(runs: Iterable[StoredRun]) -> int | None:
    """Höchste gehaltene Herzfrequenz. None, wenn sie kaum über dem üblichen Puls liegt."""
    runs = list(runs)
    averages = [
        sum(hr * duration for hr, duration in per_hr.items()) / total
        for per_hr in map(hr_seconds, runs)
        if (total := sum(per_hr.values()))
    ]
    highest = highest_hr(runs)
    if highest is None or highest < MAX_HR_OVER_USUAL * median(averages):
        return None
    return highest


def estimated_max_hr(runs: Iterable[StoredRun], age: int | None) -> int | None:
    """Maximaler Puls ohne Angabe im Profil (US-35).

    Mit Alter gilt der höhere Wert aus Formel und Läufen: Der wahre Wert liegt nie unter dem
    gemessenen, bei lockeren Läufen aber oft weit darüber. Ohne Alter zählen nur die Läufe.
    """
    if age is None:
        return measured_max_hr(runs)
    # Aufgerundet ab ,5 wie in der Oberfläche.
    by_age = floor(MAX_HR_AT_BIRTH - MAX_HR_PER_YEAR * age + 0.5)
    return max(by_age, highest_hr(runs) or 0)


def classify_runs(
    stored: Iterable[StoredRun],
    zones: "Zones | None",
    timezone: tzinfo | None = None,
    planned: Mapping[date, Intervals] | None = None,
) -> list[Run]:
    """Ordnet alle Läufe ein, die ältesten zuerst. Ohne Zeitzone gilt die des Rechners.

    zones: die geltenden Pulszonen, None, wenn sie sich nicht einmal schätzen lassen.
    planned: Intervalle, die an einem Tag geplant waren. Ein harter Lauf an diesem Tag
    ohne erkennbare Runden gilt als so gelaufen.
    """
    ordered = sorted(stored, key=lambda run: run.start_time)
    days = [run.start_time.astimezone(timezone).date() for run in ordered]
    averages = [_average_hr(run) for run in ordered]
    runs = []
    for index, run in enumerate(ordered):
        found = (run.effort or {}).get("intervals")
        intervals = Intervals(**found) if found else None
        # Intervalle sind hart, egal was der Puls sagt.
        is_hard: bool | None = True
        stands_out = True
        if intervals is None:
            recent = [
                average
                for other, average in zip(ordered[: index + 1], averages)
                if average and run.start_time - other.start_time < timedelta(days=USUAL_HR_DAYS)
            ]
            is_hard = _is_hard_by_hr(run, _hard_limit(zones, _own_limit(recent, HARD_OVER_USUAL)))
            # Die ersten Läufe werden mit den nächsten verglichen. Ohne Vergleich hebt sich ein
            # Lauf nicht ab, das ist vorsichtiger. Beim Tempo steckt der Vergleich schon darin.
            following = [
                average
                for other, average in zip(ordered[index + 1 :], averages[index + 1 :])
                if average and other.start_time - run.start_time < timedelta(days=USUAL_HR_DAYS)
            ]
            missing = max(USUAL_HR_MIN_RUNS - len(recent), 0)
            own_limit = _own_limit([*recent, *following[:missing]], STANDS_OUT_OVER_USUAL)
            stands_out = is_hard is None or bool(_is_hard_by_hr(run, own_limit))
        if is_hard is None:
            # Verglichen wird mit den Läufen davor und dem Lauf selbst.
            paces = [
                other.avg_pace_s_per_km
                for other, day in zip(ordered[: index + 1], days)
                if days[index] - day < timedelta(days=LOOKBACK_DAYS)
            ]
            is_hard = _is_hard_by_pace(run, paces)
        if is_hard and intervals is None:
            intervals = (planned or {}).get(days[index])
        minutes = run.moving_time_s / 60
        focus = _focus_by_hr(run, zones) if found else None
        runs.append(
            Run(
                run.id, days[index], run.distance_m, minutes, is_hard, intervals, focus, stands_out
            )
        )
    return runs


def as_sessions(runs: list[Run], stored: Iterable[StoredRun]) -> list[Run]:
    """Fasst Läufe kurz nacheinander am selben Tag zu einer Einheit zusammen (US-32).

    runs: von classify_runs. Jeder Lauf wird vorher einzeln eingeordnet, die Einheit ist hart,
    wenn einer ihrer Läufe hart ist. Ihre id ist die der wichtigsten Aufzeichnung.
    """
    return [_session(group) for group in group_sessions(runs, stored)]


def session_ids(runs: list[Run], stored: Iterable[StoredRun]) -> dict[int, int]:
    """Zu jeder Aufzeichnung einer Einheit aus mehreren die id der wichtigsten. Allein
    stehende Aufzeichnungen fehlen."""
    return {
        run.id: _session(group).id
        for group in group_sessions(runs, stored)
        if len(group) > 1
        for run in group
    }


def group_sessions(runs: list[Run], stored: Iterable[StoredRun]) -> list[list[Run]]:
    """Die Läufe jeder Einheit, die ältesten zuerst. Siehe as_sessions."""
    times = {
        run.id: (run.start_time, run.start_time + timedelta(seconds=run.elapsed_time_s))
        for run in stored
    }
    groups: list[list[Run]] = []
    for run in runs:
        last = groups[-1][-1] if groups else None
        if (
            last
            and last.day == run.day
            and times[run.id][0] - times[last.id][1] <= SESSION_GAP
        ):
            groups[-1].append(run)
        else:
            groups.append([run])
    return groups


def _session(group: list[Run]) -> Run:
    if len(group) == 1:
        return group[0]
    # Die wichtigste Aufzeichnung: die längste harte, sonst die längste.
    main = max(group, key=lambda run: (run.is_hard is True, run.minutes))
    hard = [run.is_hard for run in group]
    is_hard = True if True in hard else (None if None in hard else False)
    # Die Intervalle stecken nicht immer in der wichtigsten Aufzeichnung.
    source = main if main.intervals else next((run for run in group if run.intervals), main)
    return replace(
        main,
        distance_m=sum(run.distance_m for run in group),
        minutes=sum(run.minutes for run in group),
        is_hard=is_hard,
        intervals=source.intervals,
        focus=source.focus,
        stands_out=any(run.is_hard_training for run in group),
        part_ids=tuple(run.id for run in group),
    )


def hr_seconds(run: StoredRun) -> dict[int, float]:
    """Sekunden pro Schlagzahl, leer ohne Puls."""
    return {int(hr): seconds for hr, seconds in (run.effort or {}).get("hr_seconds", {}).items()}


def _own_limit(averages: Sequence[float], over_usual: float) -> float | None:
    """Puls, der so weit über dem eigenen üblichen Puls liegt.

    averages: mittlerer Puls der letzten Läufe bis zu diesem. Spätere zählen für "hart" nicht,
    sonst würde sich die Einordnung nachträglich ändern.
    """
    if len(averages) < USUAL_HR_MIN_RUNS:
        return None
    # Die ruhigere Hälfte, damit viele harte Läufe den Maßstab nicht anheben.
    return over_usual * median(sorted(averages)[: (len(averages) + 1) // 2])


def _hard_limit(zones: "Zones | None", own_limit: float | None) -> float | None:
    """Puls, über dem die Zeit in einem Lauf als hart zählt.

    Eingetragene Zonen gelten allein. Eine Schätzung aus Alter oder Läufen liegt oft daneben,
    deshalb wird sie mit dem gemittelt, was gemessen am eigenen üblichen Puls anstrengend ist.
    """
    if zones and not zones.is_uncertain:
        return zones.hard_from
    limits = [limit for limit in (zones and zones.hard_from, own_limit) if limit is not None]
    return sum(limits) / len(limits) if limits else None


def _average_hr(run: StoredRun) -> float | None:
    """Mittlerer Puls, None bei zu kurzer Aufzeichnung oder zu wenig Pulsdaten."""
    per_hr = hr_seconds(run)
    total = sum(per_hr.values())
    if run.moving_time_s < USUAL_HR_MIN_SECONDS or not _has_enough_hr(run, total):
        return None
    return sum(hr * seconds for hr, seconds in per_hr.items()) / total


def _focus_by_hr(run: StoredRun, zones: "Zones | None") -> Focus | None:
    """Schwelle, wenn der Puls am Ende der Intervalle in Zone 4 liegt, VO2max in Zone 5.

    None, wenn das der Puls nicht hergibt: bei kurzen Abschnitten hinkt er zu weit hinterher,
    und geschätzte Zonen sind dafür zu ungenau.
    """
    effort = run.effort or {}
    work_hr = effort.get("work_hr")
    if not work_hr or not zones or zones.is_uncertain:
        return None
    if effort["intervals"]["work_s"] < FOCUS_MIN_WORK_S or work_hr <= zones.upper[2]:
        return None
    return "vo2max" if work_hr > zones.upper[3] else "threshold"


def _has_enough_hr(run: StoredRun, seconds: float) -> bool:
    return bool(run.effort and seconds) and seconds >= MIN_HR_COVERAGE * run.effort["measured_s"]


def _is_hard_by_hr(run: StoredRun, limit: float | None) -> bool | None:
    per_hr = hr_seconds(run)
    total = sum(per_hr.values())
    if limit is None or not _has_enough_hr(run, total):
        return None
    high = sum(seconds for hr, seconds in per_hr.items() if hr > limit)
    return high >= HARD_HR_SHARE * total


def _is_hard_by_pace(run: StoredRun, paces: list[float]) -> bool | None:
    best = (run.effort or {}).get("best_pace_s_per_km")
    if best is None or len(paces) < MIN_RUNS_FOR_PACE:
        return None
    return best <= HARD_PACE_FACTOR * median(paces)


def _ordinary(weeks: list[list[Run]]) -> list[Run]:
    """Die Läufe der Wochen ohne lange Läufe.

    Pro Woche fällt der längste Lauf heraus, wenn er gemessen an den übrigen Läufen aller
    Wochen lang ist. Verglichen wird nicht nur mit seiner eigenen Woche: Sonst fiele in einer
    Woche ohne langen Lauf ein fester, etwas längerer Lauf heraus.
    """
    weeks = [week for week in weeks if week]
    longest = [max(week, key=lambda run: run.minutes) for week in weeks]
    others = [run for week, top in zip(weeks, longest) for run in week if run is not top]
    if others:
        reference = _long_threshold_for(median(run.minutes for run in others))
        longest = [run for run in longest if run.minutes < reference]
    return [*others, *longest]


def _long_threshold_for(usual: float) -> float:
    # Unter 40 Minuten üblicher Dauer entsprechend weniger als 15 Minuten mehr, z. B. 7,5 bei
    # 20. Sonst wäre der erste lange Lauf für Einsteiger*innen ein zu großer Sprung.
    return max(LONG_FACTOR * usual, usual + min(LONG_MIN_EXTRA, LONG_MIN_EXTRA * usual / 40))


def kind_seen_after(run: Run, runs: Iterable[Run]) -> RunKind:
    """Art eines Laufs, gesehen vom Tag danach. So steht es beim Lauf selbst (US-07, US-14)."""
    earlier = [other for other in runs if other.day <= run.day]
    return History(run.day + timedelta(days=1), earlier).kind(run)


@dataclass(frozen=True)
class History:
    """Rückblick vom Tag der Empfehlung aus. Alle Läufe liegen davor, älteste zuerst."""

    day: date
    runs: list[Run]
    # Gemeldete Pausen (US-38), nach pauses.ended_by_runs.
    pauses: tuple[SickPause, ...] = ()
    # Bei verschobenen Läufen zählen die Pausen nach den Tagen, an denen gelaufen wurde.
    actual: "History | None" = None

    def ahead(self, day: date, runs: list[Run]) -> "History":
        """Derselbe Rückblick von einem anderen Tag aus, für Vorschau und Planung."""
        return History(day, runs, self.pauses)

    @cached_property
    def breaks(self) -> tuple[Break, ...]:
        if self.actual:
            return self.actual.breaks
        return find_breaks(self.pauses, (run.day for run in self.runs), self.day)

    def in_break(self, day: date) -> bool:
        """Pause oder Wiedereinstieg. Was dort fehlt oder anders war, sagt nichts über den
        Rhythmus. Nach sehr langen Pausen beginnt er neu."""
        return any(
            found.start <= day < found.until and found.days <= PAUSE_DAYS for found in self.breaks
        )

    @cached_property
    def _counted_ages(self) -> list[tuple[int, Run]]:
        """Wie _ages, aber ohne die Tage in Pausen und Wiedereinstieg."""
        if not self.breaks or not self._ages:
            return self._ages
        oldest = self._ages[0][0]
        away = [
            days for days in range(1, oldest) if self.in_break(self.day - timedelta(days=days))
        ]
        return [(age - sum(1 for days in away if days < age), run) for age, run in self._ages]

    def counted(self, first: int, last: int) -> list[Run]:
        """Wie between, als hätte es Pausen und Wiedereinstieg nicht gegeben."""
        return [
            run
            for age, run in self._counted_ages
            if first <= age <= last and not (self.breaks and self.in_break(run.day))
        ]

    def most_minutes(self, first: int, last: int) -> float:
        """Umfang dieser Tage. Pausen zu überspringen verschiebt die Wochen, weniger wird es
        dadurch nicht."""
        return max(sum(run.minutes for run in self.counted(first, last)), self.minutes(first, last))

    def most_days(self, first: int, last: int) -> int:
        """Lauftage, sonst wie most_minutes."""
        both = (self.counted(first, last), self.between(first, last))
        return max(len({run.day for run in runs}) for runs in both)

    def between(self, first: int, last: int) -> list[Run]:
        """Läufe von `first` bis `last` Tage vor der Empfehlung, 1 ist der Vortag."""
        return [run for age, run in self._ages if first <= age <= last]

    def on(self, days_before: int) -> list[Run]:
        return self._by_age.get(days_before, [])

    @cached_property
    def _ages(self) -> list[tuple[int, Run]]:
        """Vor wie vielen Tagen jeder Lauf war. Für die Planung wird sehr oft danach gefragt."""
        return [((self.day - run.day).days, run) for run in self.runs]

    @cached_property
    def _by_age(self) -> dict[int, list[Run]]:
        by_age: dict[int, list[Run]] = {}
        for age, run in self._ages:
            by_age.setdefault(age, []).append(run)
        return by_age

    @cached_property
    def at_usual_days(self) -> "History":
        """Dieselben Läufe, verschobene an ihrem ursprünglichen Tag (US-33). So zählen sie für
        Rhythmus und Umfang. Liegt er noch vor uns, zählt der Tag, an dem gelaufen wurde."""
        if all(run.usual_day is None for run in self.runs):
            return self
        runs = [
            replace(run, day=run.usual_day) if run.usual_day and run.usual_day < self.day else run
            for run in self.runs
        ]
        return History(self.day, sorted(runs, key=lambda run: run.day), actual=self)

    def minutes(self, first: int, last: int) -> float:
        return sum(run.minutes for run in self.between(first, last))

    @cached_property
    def recent(self) -> list[Run]:
        return [run for age, run in self._counted_ages if 1 <= age <= LOOKBACK_DAYS]

    @cached_property
    def weeks(self) -> list[list[Run]]:
        """Die letzten vier Wochen, gerechnet ab dem Vortag. Die jüngste zuerst."""
        return [
            self.counted(7 * index + 1, 7 * index + 7) for index in range(LOOKBACK_WEEKS)
        ]

    @cached_property
    def typical_minutes(self) -> float:
        """Mittlere Dauer der gewöhnlichen Läufe, ohne harte und lange (siehe _ordinary).
        Gibt es nur harte Läufe, zählen diese."""
        return median(run.minutes for run in self._ordinary_easy or _ordinary(self.weeks))

    @cached_property
    def _ordinary_easy(self) -> list[Run]:
        """Gewöhnliche Läufe, kein hartes Training und keine Erholung am Tag nach einem harten
        Lauf. Kurze Erholungsläufe würden die übliche Dauer sonst Woche für Woche drücken,
        wenn jemand den Empfehlungen folgt. Gibt es nur solche, zählen sie doch."""
        after_hard = {run.day + timedelta(days=1) for run in self.runs if run.is_hard}
        easy = [[run for run in week if not run.is_hard_training] for week in self.weeks]
        without = [[run for run in week if run.day not in after_hard] for week in easy]
        return _ordinary(without) or _ordinary(easy)

    @property
    def usual_minutes(self) -> float:
        return min(max(self.typical_minutes, USUAL_MIN_MINUTES), USUAL_MAX_MINUTES)

    @cached_property
    def usual_days(self) -> int:
        """Lauftage pro Woche: die stärkste der letzten vier Wochen.

        Der Durchschnitt würde mit jedem ausgefallenen Lauf sinken und nie wieder steigen.
        """
        # Vom gleichen Wochentag der Vorwoche hinge es ab, ob heute noch ein Lauf dazukommt.
        # Deshalb zählen in der letzten Woche nur die sechs Tage davor.
        spans = [(1, 6), *((7 * week + 1, 7 * week + 7) for week in range(1, LOOKBACK_WEEKS))]
        days = max(self.most_days(*span) for span in spans)
        return min(max(days, USUAL_DAYS_MIN), USUAL_DAYS_MAX)

    @cached_property
    def longest(self) -> Run:
        return max(self.recent, key=lambda run: run.minutes)

    @cached_property
    def long_threshold(self) -> float:
        """Ab so vielen Minuten gilt ein Lauf als lang.

        Maßstab sind die Läufe ohne hartes Training. Intervalle sind oft kürzer, an ihnen
        gemessen wäre schon ein gewöhnlicher Lauf lang. Gibt es nur solche, zählen sie doch,
        sonst wäre der erste lange Lauf viel zu lang. Ganz ohne Läufe gilt die Obergrenze.

        Gemessen wird am oberen Viertel der gewöhnlichen Läufe, nicht am Median: Kurze
        Erholungsläufe, etwa nach harten Tagen, würden den Median sonst so weit drücken, dass
        schon ein gewöhnlicher Lauf lang wäre. Und ein empfohlener lockerer Lauf bleibt so immer
        unter der Grenze.
        """
        easy = sorted(run.minutes for run in self._ordinary_easy or _ordinary(self.weeks))
        if not easy:
            return LONG_THRESHOLD_MAX
        upper = quantiles(easy, n=4, method="inclusive")[2] if len(easy) > 1 else easy[0]
        usual = max(upper, USUAL_MIN_MINUTES)
        return min(_long_threshold_for(usual), LONG_THRESHOLD_MAX)

    @cached_property
    def last_long_runs(self) -> list[Run]:
        return [run for run in self.recent if self.is_long(run)][-LONG_RUNS_FOR_BASE:]

    @property
    def last_hard(self) -> Run | None:
        return next((run for run in reversed(self.recent) if run.is_hard), None)

    def is_long(self, run: Run) -> bool:
        factor = LONG_FACTOR_IF_HARD if run.is_hard_training else 1
        return run.minutes >= factor * self.long_threshold

    def is_demanding(self, run: Run) -> bool:
        return bool(run.is_hard) or self.is_long(run)

    def kind(self, run: Run) -> RunKind:
        if run.is_hard:
            return "hard"
        if self.is_long(run):
            return "long"
        return "unknown" if run.is_hard is None else "easy"
