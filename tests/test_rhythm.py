"""Erkennung des eigenen Wochenrhythmus und ausgefallener Einheiten (US-16).

Alle Beispiele laufen Dienstag locker, Mittwoch hart und Samstag lang. Der Tag der
Empfehlung ist, wenn nicht anders angegeben, Mittwoch, der 02.12.2026.
"""

from datetime import date, timedelta

import pytest

from app.coach.rhythm import Rhythm
from app.coach.rules import recommend
from app.coach.training import History, Run

WEDNESDAY = date(2026, 12, 2)
MO, DI, MI, DO, FR, SA, SO = range(7)
Spec = tuple[float, bool | None]
WEEK: dict[int, Spec] = {DI: (55, False), MI: (40, True), SA: (75, False)}


def make_runs(
    weeks: int = 4,
    pattern: dict[int, Spec] | None = None,
    day: date = WEDNESDAY,
    without: list[date] | None = None,
    extra: dict[date, Spec] | None = None,
) -> list[Run]:
    specs: dict[date, Spec] = {}
    for days in range(1, 7 * weeks + 1):
        current = day - timedelta(days=days)
        if current.weekday() in (pattern or WEEK) and current not in (without or []):
            specs[current] = (pattern or WEEK)[current.weekday()]
    specs |= extra or {}
    return [
        Run(index, current, 8000, *specs[current]) for index, current in enumerate(sorted(specs))
    ]


def rhythm(day: date = WEDNESDAY, **changes: object) -> Rhythm:
    return Rhythm(History(day, make_runs(day=day, **changes)))  # type: ignore[arg-type]


def ago(days: int) -> date:
    return WEDNESDAY - timedelta(days=days)


# --- Gewohnheiten ---


@pytest.mark.parametrize("offset", [0, 3])
def test_habits_are_found_on_any_day_of_the_week(offset: int) -> None:
    found = rhythm(day=WEDNESDAY + timedelta(days=offset))

    assert found.exists
    assert found.habits == {
        MO: "off",
        DI: "easy",
        MI: "hard",
        DO: "off",
        FR: "off",
        SA: "long",
        SO: "off",
    }


def test_today_and_the_days_around() -> None:
    found = rhythm()

    assert found.today == "hard"
    assert [found.after(days) for days in (-1, 1, 2, 3)] == ["easy", "off", "off", "long"]


def test_two_weeks_are_enough() -> None:
    assert rhythm(weeks=2).exists
    assert rhythm(weeks=2).today == "hard"


def test_one_week_is_not_enough() -> None:
    assert not rhythm(weeks=1).exists
    # Es könnte der Anfang eines Rhythmus sein, deshalb kein freier Tag.
    assert rhythm(weeks=1).today == "mixed"


def test_habit_survives_one_missed_week() -> None:
    assert rhythm(without=[ago(7)]).today == "hard"


def test_habit_is_kept_by_three_of_the_last_eight_weeks() -> None:
    kept = rhythm(weeks=8, without=[ago(7), ago(14), ago(35), ago(42), ago(49)])
    lost = rhythm(weeks=8, without=[ago(7), ago(14), ago(28), ago(35), ago(42), ago(49)])

    assert kept.today == "hard"
    assert lost.today == "off"


def test_run_more_than_eight_weeks_ago_does_not_count() -> None:
    without = [ago(7 * week) for week in (1, 2, 4, 5, 6, 7)]

    assert rhythm(weeks=9, without=without).today == "off"


def test_different_kinds_on_the_same_weekday_are_mixed() -> None:
    found = rhythm(weeks=3, extra={ago(7): (55, False), ago(14): (80, False)}, without=[ago(21)])

    assert found.today == "mixed"


def test_what_was_usual_recently_counts_more() -> None:
    """Früher hart, zuletzt zweimal locker."""
    found = rhythm(weeks=8, extra={ago(7): (55, False), ago(14): (55, False)})

    assert found.today == "easy"


def test_single_run_last_week_is_not_a_free_day_yet() -> None:
    thursday = WEDNESDAY + timedelta(days=1)
    extra: dict[date, Spec] = {thursday - timedelta(days=7): (40, False)}

    assert rhythm(day=thursday, extra=extra).today == "mixed"
    earlier: dict[date, Spec] = {thursday - timedelta(days=14): (40, False)}
    assert rhythm(day=thursday, extra=earlier).today == "off"


def test_hardest_run_of_a_day_counts() -> None:
    runs = make_runs()
    for week in (1, 2, 3):
        runs.append(Run(100 + week, ago(7 * week), 3000, 20, False))

    assert Rhythm(History(WEDNESDAY, sorted(runs, key=lambda run: run.day))).today == "hard"


def test_unknown_runs_count_as_easy() -> None:
    assert rhythm(pattern={**WEEK, MI: (40, None)}).today == "easy"


def test_one_fixed_day_is_no_rhythm() -> None:
    assert not rhythm(pattern={SA: (60, False)}).exists
    assert rhythm(pattern={SA: (60, False), DI: (45, False)}).exists


def test_mixed_days_are_not_fixed_days() -> None:
    changing = {ago(7): (40, True), ago(14): (90, False), ago(21): (45, False)}

    assert not rhythm(pattern={SA: (45, False)}, extra=changing).exists


def test_most_runs_must_be_on_fixed_days() -> None:
    """Zwei feste Tage mit 6 Läufen in drei Wochen, dazu verstreute Läufe."""
    pattern: dict[int, Spec] = {DI: (45, False), SA: (45, False)}
    # Verschiedene Wochentage, keiner davon zweimal.
    scattered = [ago(3 + 14), ago(2 + 7), ago(6 + 7), ago(5 + 14)]
    extra: dict[date, Spec] = {day: (45, False) for day in scattered[:3]}

    assert rhythm(weeks=3, pattern=pattern, extra=extra).exists
    extra[scattered[3]] = (45, False)
    assert not rhythm(weeks=3, pattern=pattern, extra=extra).exists


def test_runs_behind_a_habit() -> None:
    found = rhythm(extra={ago(14): (40, False)})

    assert [run.day for run in found.runs_behind(MI, "hard")] == [ago(28), ago(21), ago(7)]
    assert len(found.runs_behind(MI)) == 4
    assert found.runs_behind(DO) == []


# --- Vorgezogen ---


@pytest.mark.parametrize(("days", "expected"), [(3, True)])
def test_hard_run_up_to_three_days_before_counts_as_moved(days: int, expected: bool) -> None:
    extra: dict[date, Spec] = {ago(days): (40, True)}

    assert rhythm(extra=extra).was_moved_forward("hard") is expected


def test_the_usual_hard_day_is_not_moved() -> None:
    """Dienstag und Donnerstag hart: Am Donnerstag zählt der Dienstag nicht als vorgezogen."""
    pattern: dict[int, Spec] = {DI: (40, True), DO: (40, True), SO: (55, False)}

    assert not rhythm(day=date(2026, 12, 3), pattern=pattern).was_moved_forward("hard")


def test_long_run_moved_to_friday() -> None:
    saturday = date(2026, 12, 5)

    assert rhythm(
        day=saturday, extra={date(2026, 12, 4): (75, False)}
    ).was_moved_forward("long")
    assert not rhythm(
        day=saturday, extra={date(2026, 12, 4): (40, True)}
    ).was_moved_forward("long")


# --- Ausgefallen ---

THURSDAY, FRIDAY = date(2026, 12, 3), date(2026, 12, 4)


def test_nothing_missed_when_everything_was_run() -> None:
    for days in range(7):
        assert rhythm(day=WEDNESDAY + timedelta(days=days)).missed is None


@pytest.mark.parametrize(("day", "days_before"), [(FRIDAY, 2)])
def test_missed_hard_run_is_found_for_two_days(day: date, days_before: int) -> None:
    missed = rhythm(day=day, without=[WEDNESDAY]).missed

    assert missed and (missed.kind, missed.days_before) == ("hard", days_before)


def test_missed_hard_run_is_forgotten_on_the_third_day() -> None:
    assert rhythm(day=date(2026, 12, 5), without=[WEDNESDAY]).missed is None


def test_missed_long_run() -> None:
    sunday = date(2026, 12, 6)
    missed = rhythm(day=sunday, without=[date(2026, 12, 5)]).missed

    assert missed and (missed.kind, missed.days_before) == ("long", 1)


def test_missed_easy_run_does_not_matter() -> None:
    assert rhythm(without=[ago(1)]).missed is None


def test_easy_run_instead_of_the_hard_one_is_a_miss() -> None:
    assert rhythm(day=THURSDAY, extra={WEDNESDAY: (40, False)}).missed


def test_not_missed_if_made_up_afterwards() -> None:
    extra: dict[date, Spec] = {THURSDAY: (40, True)}

    assert rhythm(day=FRIDAY, without=[WEDNESDAY], extra=extra).missed is None


@pytest.mark.parametrize("days", [3])
def test_not_missed_if_moved_forward(days: int) -> None:
    extra: dict[date, Spec] = {WEDNESDAY - timedelta(days=days): (40, True)}

    assert rhythm(day=THURSDAY, without=[WEDNESDAY], extra=extra).missed is None


def test_hard_run_four_days_before_is_not_a_replacement() -> None:
    extra: dict[date, Spec] = {WEDNESDAY - timedelta(days=4): (40, True)}

    assert rhythm(day=THURSDAY, without=[WEDNESDAY], extra=extra).missed


# --- Langer Lauf, den das Ziel ergänzt ---


@pytest.mark.parametrize(
    ("weekdays", "expected"),
    [
        ([MO, SA, SO], SA),
        ([MO, DO, FR], FR),
    ],
)
def test_weekday_for_the_long_run(weekdays: list[int], expected: int) -> None:
    pattern: dict[int, Spec] = {weekday: (40, False) for weekday in weekdays}

    assert rhythm(pattern=pattern).long_run_weekday() == expected


def test_no_long_run_right_after_the_hard_day() -> None:
    pattern: dict[int, Spec] = {DI: (40, False), FR: (40, True), SA: (40, False)}

    assert rhythm(pattern=pattern).long_run_weekday() == DI


def test_no_weekday_left_for_a_long_run() -> None:
    pattern: dict[int, Spec] = {MI: (40, True), DO: (40, False), SA: (40, True)}

    assert rhythm(pattern=pattern).long_run_weekday() is None


def test_third_hard_day_in_seven_days_becomes_easy() -> None:
    """Wer Mo, Mi und Fr hart läuft, bekommt am dritten harten Tag einen lockeren Lauf."""
    friday = date(2026, 12, 4)
    pattern: dict[int, Spec] = {MO: (40, True), MI: (40, True), FR: (40, True), SO: (60, False)}

    result = recommend("10k", History(friday, make_runs(pattern=pattern, day=friday)), True)

    assert (result.rule, result.session.kind) == ("hard_limit", "easy")
