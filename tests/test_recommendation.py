"""Regeln der Empfehlung mit ihren Grenzfällen (US-09, US-16).

Läufe werden als (Tage vor der Empfehlung, Minuten, hart) angegeben. Bei den Beispielen
ohne Rhythmus ist der Tag der Empfehlung Dienstag, der 01.12.2026. Die Läufe liegen dort
absichtlich auf wechselnden Wochentagen.
"""

from collections.abc import Callable
from datetime import date, timedelta

import pytest

from app.coach.rhythm import Rhythm
from app.coach.rules import REST, Limit, Move, ProposalChoice, Recommendation, Session, recommend
from app.coach.training import History, Intervals, Run
from app.coach.wording import minutes_text

DAY = date(2026, 12, 1)
RunSpec = tuple[int, float] | tuple[int, float, bool | None]

THRESHOLD_1 = Intervals(3, 300, 120)
THRESHOLD_3 = Intervals(3, 480, 120)
FIRST_HARD = Session("hard", (35, 40), THRESHOLD_1, "threshold", 1)
# Nach 4 × 4 (VO2max, Stufe 3) kommt Schwelle auf Stufe 3.
AFTER_FOUR_BY_FOUR = Session("hard", (45, 50), THRESHOLD_3, "threshold", 3)
FOUR_BY_FOUR = Intervals(4, 240, 180)

# Vier Wochen mit wechselnden Tagen. Der letzte harte Lauf war vor 11, der letzte lange vor
# 6 Tagen. Die übliche Dauer sind 50 Minuten, lang ist es ab 60.
BASE: list[RunSpec] = [
    *[(days, 50) for days in (27, 25, 21, 19, 16)],
    (11, 50, True),
    (8, 50),
    (6, 70),
    (3, 50),
]


def make_history(runs: list[RunSpec]) -> History:
    built = [
        Run(index, DAY - timedelta(days=spec[0]), 8000, spec[1], spec[2] if len(spec) > 2 else False)
        for index, spec in enumerate(sorted(runs, key=lambda spec: -spec[0]))
    ]
    return History(DAY, built)


def advise(
    runs: list[RunSpec], goal: str = "half_marathon", is_today: bool = True
) -> Recommendation:
    history = make_history(runs)
    assert not Rhythm(history).exists, "Das Beispiel soll keinen Rhythmus haben."
    return recommend(goal, history, is_today)


def kinds(recommendation: Recommendation) -> list[str]:
    return [session.kind for session in recommendation.alternatives]


# --- Zu wenig Daten ---


@pytest.mark.parametrize("runs", [[(8, 50), (14, 50), (15, 50)]])
def test_too_few_runs_in_14_days(runs: list[RunSpec]) -> None:
    result = advise(runs)

    assert result.rule == "too_little_data"
    assert result.is_general
    assert result.session == Session("easy", (30, 45))
    assert kinds(result) == ["rest"]


def test_three_runs_in_14_days_are_enough() -> None:
    result = advise([(12, 50), (13, 50), (14, 50)])

    assert result.rule != "too_little_data"
    assert not result.is_general


@pytest.mark.parametrize(
    ("runs", "expected"),
    [
        ([(5, 29.9)], (20, 30)),
        ([(5, 30)], (30, 45)),
        ([(29, 60)], (20, 30)),  # nach langer Pause vorsichtig
    ],
)
def test_general_recommendation_depends_on_earlier_runs(
    runs: list[RunSpec], expected: tuple[int, int]
) -> None:
    assert advise(runs).session.minutes == expected


@pytest.mark.parametrize(
    ("runs", "expected"),
    [
        ([(20, 50)], "Seit Dienstag, 17.11.: kein Lauf"),
    ],
)
def test_facts_for_too_little_data(runs: list[RunSpec], expected: str) -> None:
    result = advise(runs)

    assert result.facts == [expected, "Ab 3 Läufen in 14 Tagen wird die Empfehlung persönlich."]
    assert len(result.used_runs) == len([run for run in runs if run[0] <= 14])


# --- Übliche Lauftage erreicht ---


def test_rest_when_usual_running_days_are_reached() -> None:
    result = advise([(6, 60), (4, 40), (3, 40), (1, 40), (9, 40)])

    assert result.rule == "running_days_reached"
    assert result.session == Session("rest")
    assert result.alternatives == []
    assert result.facts == [
        "Seit Mittwoch, 25.11.: 4 von üblicherweise 4 Lauftagen",
        "Zusammen warst du dabei 3:00 h unterwegs.",
    ]
    assert len(result.used_runs) == 4


@pytest.mark.parametrize(
    "runs",
    [
        [(13, 40), (12, 40), (10, 40), (4, 40), (4, 20), (3, 40)],  # zwei an einem Tag
    ],
)
def test_running_days_not_reached(runs: list[RunSpec]) -> None:
    assert advise(runs).rule != "running_days_reached"


def test_usual_running_days_look_back_28_days() -> None:
    last: list[RunSpec] = [(20, 40), (14, 40), (9, 40), (4, 40), (2, 40)]

    assert advise([(28, 40), (26, 40), (23, 40), *last]).rule != "running_days_reached"
    assert advise([(31, 40), (30, 40), (29, 40), *last]).rule == "running_days_reached"


def test_running_days_come_before_day_after_hard() -> None:
    assert advise([(9, 40), (4, 40), (3, 40), (1, 40, True)]).rule == "running_days_reached"


# --- Am Tag davor hart oder lang ---

FREE: list[RunSpec] = [(27, 45), (26, 45), (24, 45), (22, 45)]


def test_rest_day_after_hard_run() -> None:
    """Nach einem harten Tag erst einmal Pause, ein kurzer Lauf geht auf Wunsch."""
    result = advise([*FREE, (9, 45), (5, 70), (1, 45, True)])

    assert result.rule == "day_after_hard_or_long"
    assert result.session == REST
    assert kinds(result) == []
    assert result.on_request[0] == Session("short", (25, 35))
    assert result.facts == ["Gestern: 45 min, hart", "Wenn du trotzdem laufen möchtest, geht ein kurzer lockerer Lauf."]
    assert [run.is_hard for run in result.used_runs] == [True]


def test_rest_day_after_long_run() -> None:
    result = advise([*FREE, (9, 45), (5, 45), (1, 87)])

    assert result.rule == "day_after_hard_or_long"
    assert result.session == REST
    assert result.facts[0] == "Gestern: 1:27 h, lang"


def test_fact_says_today_when_recommending_for_tomorrow() -> None:
    result = advise([*FREE, (9, 45), (5, 70), (1, 45, True)], is_today=False)

    assert result.facts[0] == "Heute: 45 min, hart"


def test_second_run_of_the_day_before_counts() -> None:
    result = advise([*FREE, (9, 45), (5, 70), (1, 45, True), (1, 20)])

    assert result.rule == "day_after_hard_or_long"
    assert [run.is_hard for run in result.used_runs] == [True]


@pytest.mark.parametrize("last", [(1, 45, False)])
def test_no_restriction_after_easy_or_earlier_runs(last: RunSpec) -> None:
    assert advise([*FREE, (9, 45), (5, 70), last]).rule != "day_after_hard_or_long"


def test_day_after_hard_comes_before_volume() -> None:
    runs: list[RunSpec] = [(28, 20), (27, 20), (25, 20), (24, 20), (5, 60), (1, 60, True), (9, 20)]

    assert advise(runs).rule == "day_after_hard_or_long"


# --- Umfang ---


def volume(last_week: float, *weeks_before: float, first: int = 28) -> Recommendation:
    """Zwei gleich lange Läufe in der letzten Woche, davor je Woche einer (jüngste zuerst)."""
    days = [11, 16, first]
    # Drei kurze Läufe in einer älteren Woche sorgen dafür, dass noch ein Lauftag frei ist.
    return advise(
        [(day, minutes) for day, minutes in zip(days, weeks_before)]
        + [(5, last_week / 2), (3, last_week / 2), (first, 1), (first - 1, 1), (first - 2, 1)],
        goal="10k",
    )


def test_short_run_when_volume_increased() -> None:
    result = volume(131, 100, 60, 60)

    assert result.rule == "volume_increased"
    assert result.session.kind == "short"
    assert kinds(result) == ["rest"]
    assert result.facts == [
        "Seit Dienstag, 24.11.: 2:11 h gelaufen",
        "In den drei Wochen davor höchstens 1:40 h pro Woche",
    ]
    assert len(result.used_runs) == 2


@pytest.mark.parametrize("weeks", [(100, 10, 10)])
def test_volume_is_compared_with_the_strongest_week(weeks: tuple[float, ...]) -> None:
    assert volume(130, *weeks).rule != "volume_increased"
    assert volume(131, *weeks).rule == "volume_increased"


@pytest.mark.parametrize(("first", "applies"), [(27, False)])
def test_volume_needs_28_days_of_data(first: int, applies: bool) -> None:
    assert (volume(200, 60, 60, 60, first=first).rule == "volume_increased") is applies


def test_volume_boundary_between_both_periods() -> None:
    runs: list[RunSpec] = [(28, 30), (27, 30), (25, 30), (13, 60), (3, 20)]

    # Vor 7 Tagen: 120 Minuten gegen 90. Vor 8 Tagen: 20 gegen 160.
    assert advise([*runs, (7, 100)], goal="10k").rule == "volume_increased"
    assert advise([*runs, (8, 100)], goal="10k").rule != "volume_increased"


# --- Langer Lauf ohne Rhythmus ---


def without_long_run(goal: str = "half_marathon") -> Recommendation:
    return advise([run if run[0] != 6 else (7, 70) for run in BASE], goal)


def test_long_run_when_none_in_six_days() -> None:
    result = without_long_run()

    assert result.rule == "long_run_due"
    assert result.session == Session("long", (70, 75))
    assert kinds(result) == ["easy", "short", "rest"]
    assert result.facts == [
        "Dein Ziel: Halbmarathon",
        "Seit Mittwoch, 25.11.: kein langer Lauf",
        "Deine letzten langen Läufe: 1:10 h",
    ]
    assert [run.minutes for run in result.used_runs] == [70]


@pytest.mark.parametrize(
    ("goal", "applies"),
    [("half_marathon", True)],
)
def test_long_run_only_for_long_goals(goal: str, applies: bool) -> None:
    assert (without_long_run(goal).rule == "long_run_due") is applies


def test_fact_names_the_marathon() -> None:
    assert without_long_run("marathon").facts[0] == "Dein Ziel: Marathon"


def test_long_is_measured_against_runs_that_were_not_hard() -> None:
    """Nach kürzeren Intervall-Läufen ist ein gewöhnlicher Lauf nicht schon lang."""
    history = make_history([(9, 39, True), (4, 39, True), (2, 44, True), (1, 56)])

    assert not history.is_long(history.runs[-1])


def test_no_long_run_when_there_was_one() -> None:
    assert advise(BASE).rule != "long_run_due"


# Vier gewöhnliche Läufe an verschiedenen Tagen, die drei Lauftage ermöglichen.
SHORT_WEEKS: list[RunSpec] = [(27, 45), (26, 45), (24, 45), (9, 45), (3, 45)]


@pytest.mark.parametrize(
    ("long_runs", "expected"),
    [
        # 5 Minuten länger als der letzte, Ausreißer nach oben zählen höchstens 5 Minuten
        # mehr als der mittlere der letzten drei.
        ([(92), (77)], (80, 85)),
        ([60, 65, 70], (70, 75)),
        ([60, 60, 120], (65, 70)),
        # Höchstens 150 Minuten.
        ([160], (145, 150)),
    ],
)
def test_long_run_follows_the_last_long_runs(
    long_runs: list[float], expected: tuple[int, int]
) -> None:
    days = [25, 20, 15, 11][-len(long_runs) :]
    runs: list[RunSpec] = [*SHORT_WEEKS, *zip(days, long_runs)]

    assert advise(runs).session == Session("long", expected)


def test_first_long_run_is_only_a_little_longer_than_usual() -> None:
    result = advise(SHORT_WEEKS + [(11, 45)])

    # Üblich sind 45, lang ist es ab 60.
    assert result.session == Session("long", (60, 65))
    assert result.facts[2] == "Deine übliche Dauer in den letzten vier Wochen: 45 min"


def test_long_run_never_gets_shorter_than_long() -> None:
    """95 % von 66 wären 62,7. Bei üblichen 55 Minuten ist es aber erst ab 66 lang."""
    runs: list[RunSpec] = [(27, 55), (26, 55), (24, 55), (9, 55), (3, 55), (11, 66)]

    assert advise(runs).session == Session("long", (70, 75))


def test_first_long_run_leaves_some_room() -> None:
    runs: list[RunSpec] = [(27, 75), (26, 75), (24, 75), (11, 75), (9, 75), (3, 75)]

    assert advise(runs).session == Session("long", (90, 100))


def test_long_run_is_longer_than_easy_run_for_short_distances() -> None:
    result = advise([(27, 10), (26, 10), (24, 10), (13, 10), (10, 10), (4, 10)])

    # Üblich zählen mindestens 20 Minuten, lang ist es ab 30.
    assert result.session == Session("long", (30, 35))
    # Der kurze Lauf wäre genauso lang wie der lockere und ist keine eigene Alternative.
    assert result.alternatives == [Session("easy", (20, 25)), Session("rest")]


def test_lower_end_of_the_recommendation_counts_as_long() -> None:
    for usual in (10, 30, 45, 60, 100, 125, 140):
        for longest in (usual, usual * 1.25, usual * 2):
            runs: list[RunSpec] = [(27, usual), (26, usual), (24, usual), (10, longest), (4, usual)]
            session = advise(runs, goal="marathon").session
            if session.kind == "long":
                low = (session.minutes or (0, 0))[0]
                assert make_history(runs).is_long(Run(1, DAY, 1, low, False)), (usual, longest)


# --- Harte Einheit ohne Rhythmus ---


def test_hard_run_when_nothing_hard_in_six_days() -> None:
    result = advise(BASE)

    assert result.rule == "hard_run_due"
    assert result.session == FIRST_HARD
    assert kinds(result) == ["easy", "short", "rest"]
    assert result.facts == [
        "Letzte harte Einheit: Freitag, 20.11., 11 Tage vorher",
        "Regelmäßige Wochen: 4 von 4",
        "Diesmal Schwelle",
        "Noch keine Intervalle erkannt, daher der Einstieg",
    ]
    # Der letzte harte und die Läufe der letzten sechs Tage.
    assert [(DAY - run.day).days for run in result.used_runs] == [11, 6, 3]


def test_no_hard_run_at_all() -> None:
    result = advise([run[:2] for run in BASE])  # type: ignore[misc]

    assert result.rule == "hard_run_due"
    assert result.facts[0] == "Letzte harte Einheit: keine in den letzten vier Wochen erkannt"
    assert [(DAY - run.day).days for run in result.used_runs] == [6, 3]


@pytest.mark.parametrize("goal", ["half_marathon"])
def test_hard_run_for_every_goal(goal: str) -> None:
    assert advise(BASE, goal).rule == "hard_run_due"


@pytest.mark.parametrize(("days", "applies"), [(7, True)])
def test_hard_run_waits_six_days(days: int, applies: bool) -> None:
    assert (advise([*BASE, (18, 50), (days, 20, True)]).rule == "hard_run_due") is applies


@pytest.mark.parametrize(("days", "applies"), [(7, True)])
def test_no_hard_run_if_a_recent_run_is_unknown(days: int, applies: bool) -> None:
    extra: list[RunSpec] = [(days, 20, None), (18, 50)]

    assert (advise([*BASE, *extra]).rule == "hard_run_due") is applies


@pytest.mark.parametrize(("longest", "applies"), [(39.9, False), (40, True)])
def test_hard_run_needs_a_run_of_40_minutes(longest: float, applies: bool) -> None:
    runs = [(run[0], longest if run[0] == 27 else 35) for run in BASE]

    assert (advise(runs, goal="10k").rule == "hard_run_due") is applies


def test_hard_run_needs_regular_weeks() -> None:
    """Drei von vier Wochen mit je mindestens zwei Lauftagen."""
    three_weeks = [*(run for run in BASE if run[0] not in (25, 27)), (13, 50)]
    two_weeks = [run for run in three_weeks if run[0] not in (19, 21)]

    result = advise(three_weeks, goal="10k")
    assert result.rule == "hard_run_due"
    assert result.facts[1] == "Regelmäßige Wochen: 3 von 4"
    assert advise(two_weeks, goal="10k").rule == "easy"
    # Zwei Läufe am selben Tag sind nur ein Lauftag.
    assert advise([*two_weeks, (16, 20)], goal="10k").rule == "easy"


# --- Sonst locker ---


def test_otherwise_easy() -> None:
    result = advise([*BASE, (18, 50), (5, 20, True)], goal="10k")

    assert result.rule == "easy"
    # 90 bis 110 % der üblichen Dauer von 50 Minuten.
    assert result.session == Session("easy", (45, 55))
    assert kinds(result) == ["short", "rest"]
    assert result.facts == [
        "Seit Mittwoch, 25.11.: 3 von üblicherweise 4 Lauftagen",
        "Letzte harte Einheit: Donnerstag, 26.11., 5 Tage vorher",
        "Deine übliche Dauer in den letzten vier Wochen: 50 min",
    ]
    # Der letzte harte Lauf gehört zu dieser Woche und wird nicht doppelt genannt.
    assert [(DAY - run.day).days for run in result.used_runs] == [6, 5, 3]


def test_easy_explains_unknown_runs() -> None:
    result = advise([*BASE, (18, 50), (2, 20, None)])

    assert result.rule == "easy"
    assert result.facts[1] == "Nicht alle Läufe lassen sich einordnen, deshalb nichts Hartes."


@pytest.mark.parametrize(
    ("usual", "easy", "short"),
    [
        (120, (70, 85), (45, 55)),  # begrenzt auf 75 Minuten
    ],
)
def test_durations_follow_the_usual_duration(
    usual: float, easy: tuple[int, int], short: tuple[int, int] | None
) -> None:
    runs: list[RunSpec] = [(13, usual), (11, usual), (9, usual), (5, usual), (3, usual)]

    result = advise(runs, goal="10k")

    assert result.session == Session("easy", easy)
    expected = [Session("short", short)] if short else []
    assert result.alternatives == [*expected, Session("rest")]


@pytest.mark.parametrize(
    ("minutes", "expected"),
    [(0, "0 min"), (59.4, "59 min"), (59.5, "1:00 h"), (125, "2:05 h")],
)
def test_minutes_are_written_as_hours_from_60(minutes: float, expected: str) -> None:
    assert minutes_text(minutes) == expected


# --- Mit Rhythmus: Dienstag locker, Mittwoch hart, Samstag lang ---

DI, MI, DO, FR, SA, SO, MO = (date(2026, 12, day) for day in range(1, 8))
WEEK: dict[int, tuple[float, bool]] = {1: (55, False), 2: (40, True), 5: (75, False)}
Days = dict[date, tuple[float, bool | None]]


def rhythm_advice(
    day: date,
    without: list[date] | None = None,
    extra: Days | None = None,
    goal: str = "fitness",
    choice: ProposalChoice | None = None,
    pattern: dict[int, tuple[float, bool]] | None = None,
    change: Callable[[Run], Run] = lambda run: run,
    weeks: int = 5,
    decided_days: tuple[date, ...] = (),
) -> Recommendation:
    specs: Days = {}
    for days in range(1, 7 * weeks + 1):
        current = day - timedelta(days=days)
        if current.weekday() in (pattern or WEEK) and current not in (without or []):
            specs[current] = (pattern or WEEK)[current.weekday()]
    specs |= extra or {}
    runs = [
        change(Run(index, current, 8000, *specs[current], FOUR_BY_FOUR if specs[current][1] else None))
        for index, current in enumerate(sorted(specs))
    ]
    return recommend(goal, History(day, runs), True, choice, decided_days=decided_days)


@pytest.mark.parametrize(
    ("day", "rule", "session"),
    [
        (MI, "rhythm_hard", AFTER_FOUR_BY_FOUR),
    ],
)
def test_a_whole_week_in_the_own_rhythm(day: date, rule: str, session: Session) -> None:
    result = rhythm_advice(day)

    assert (result.rule, result.session) == (rule, session)
    assert result.proposal is None


def test_facts_of_the_rhythm() -> None:
    assert rhythm_advice(MI).facts == [
        "Mittwochs meist hart: 04.11., 11.11., 18.11., 25.11.",
        "Diesmal Schwelle",
        "Zuletzt VO2max: 4 × 4 min, Mittwoch, 25.11.",
    ]
    assert rhythm_advice(SA).facts == [
        "Samstags meist lang: 07.11., 14.11., 21.11., 28.11.",
        "Deine letzten langen Läufe: 1:15 h, 1:15 h, 1:15 h",
    ]
    assert rhythm_advice(DI).facts == [
        "Dienstags meist locker: 03.11., 10.11., 17.11., 24.11.",
        "Deine übliche Dauer in den letzten vier Wochen: 55 min",
    ]
    assert rhythm_advice(DO).facts == [
        "Donnerstags läufst du meist nicht.",
        "Deine üblichen Lauftage: Dienstag, Mittwoch, Samstag",
    ]


def test_runs_behind_the_rhythm_are_named() -> None:
    # Nur die letzten vier, sonst wird die Liste zu lang.
    assert [run.day.weekday() for run in rhythm_advice(MI).used_runs] == [2] * 4
    assert len(rhythm_advice(DO).used_runs) == 3


def test_alternatives_are_lighter() -> None:
    assert kinds(rhythm_advice(MI)) == ["easy", "short", "rest"]
    assert kinds(rhythm_advice(SA)) == ["easy", "short", "rest"]
    assert kinds(rhythm_advice(DI)) == ["short", "rest"]
    assert kinds(rhythm_advice(DO)) == []


# --- Harte Einheit: Wechsel und Stufen (Einzelheiten in test_workouts.py) ---


def with_intervals(*by_day: tuple[date, Intervals]) -> Callable[[Run], Run]:
    """Harte Läufe bekommen diese Intervalle, alle übrigen 4 × 4."""
    found = dict(by_day)

    def change(run: Run) -> Run:
        intervals = found.get(run.day, FOUR_BY_FOUR) if run.is_hard else None
        return Run(run.id, run.day, 8000, run.minutes, run.is_hard, intervals)

    return change


def test_threshold_and_vo2max_alternate() -> None:
    last_week = MI - timedelta(days=7)
    after_threshold = rhythm_advice(MI, change=with_intervals((last_week, THRESHOLD_3)))

    assert after_threshold.session == Session("hard", (45, 50), FOUR_BY_FOUR, "vo2max", 3)
    assert rhythm_advice(MI).session == AFTER_FOUR_BY_FOUR


def test_without_recorded_laps_it_starts_with_threshold() -> None:
    result = rhythm_advice(
        MI, change=lambda run: Run(run.id, run.day, 8000, run.minutes, run.is_hard)
    )

    assert result.session == FIRST_HARD
    assert result.facts[1:] == [
        "Diesmal Schwelle",
        "Noch keine Intervalle erkannt, daher der Einstieg",
    ]


def test_hard_sessions_have_focus_and_stage() -> None:
    for result in (rhythm_advice(MI), advise(BASE), rhythm_advice(DO, without=[MI])):
        session = result.proposal.session if result.proposal else result.session
        assert (session.kind, session.focus, session.stage) == ("hard", "threshold", session.stage)
        assert session.stage in (1, 2, 3)


# --- Schutzregeln gehen vor ---


def test_no_hard_run_after_a_hard_or_long_day() -> None:
    assert rhythm_advice(MI, extra={DI: (40, True)}).rule == "day_after_hard_or_long"
    assert rhythm_advice(MI, extra={DI: (90, False)}).rule == "day_after_hard_or_long"


def test_free_day_stays_free_after_a_hard_day() -> None:
    assert rhythm_advice(DO).rule == "rhythm_rest"


def test_volume_comes_before_the_rhythm() -> None:
    result = rhythm_advice(MI, extra={MO - timedelta(days=7): (110, False)})

    assert result.rule == "volume_increased"


def test_too_little_data_comes_before_the_rhythm() -> None:
    # Nur ein Lauf in den 14 Tagen davor, aber keine Pause (US-38).
    without = [DAY - timedelta(days=days) for days in range(-1, 15) if days != 7]

    assert rhythm_advice(MI, without=without, weeks=8).rule == "too_little_data"


def test_long_after_hard_only_if_that_is_usual() -> None:
    back_to_back = {1: (50, False), 5: (40, True), 6: (90, False)}

    assert rhythm_advice(SO, pattern=back_to_back).rule == "rhythm_long"
    # Ungewohnt hart am Tag vor dem langen Lauf.
    assert rhythm_advice(SA, extra={FR: (40, True)}).rule == "day_after_hard_or_long"


def test_no_second_long_run_after_a_long_day() -> None:
    back_to_back = {1: (50, False), 5: (40, True), 6: (90, False)}

    result = rhythm_advice(SO, pattern=back_to_back, extra={SA: (95, False)})
    assert result.rule == "day_after_hard_or_long"


# --- Kurzer Lauf nach einem harten oder langen Tag (US-30) ---


def test_short_run_is_proposed_on_a_usual_running_day() -> None:
    """Mittwochs läuft die Person sonst, diesmal war der Dienstag hart."""
    after_hard = {DI: (40, True)}
    open_ = rhythm_advice(MI, extra=after_hard)
    accepted = rhythm_advice(MI, extra=after_hard, choice="accept")
    declined = rhythm_advice(MI, extra=after_hard, choice="decline")

    assert (open_.rule, open_.session) == ("day_after_hard_or_long", REST)
    assert open_.proposal
    assert (open_.proposal.kind, open_.proposal.session.kind) == ("short", "short")
    assert (accepted.rule, accepted.session) == ("day_after_hard_or_long", open_.proposal.session)
    assert accepted.alternatives == [REST]
    assert declined.session == REST
    assert declined.proposal and declined.proposal.choice == "decline"


def test_no_short_run_is_proposed_on_the_seventh_day_in_a_row() -> None:
    every_day = {MI - timedelta(days=days): (30, False) for days in range(2, 7)}

    result = rhythm_advice(MI, extra={**every_day, DI: (40, True)})
    assert result.session == REST
    assert result.proposal is None


def test_deciding_on_the_short_run_does_not_delay_an_offer() -> None:
    """Samstags lang, sonntags kurz: Über den Sonntag zu entscheiden hält das Angebot nicht auf."""
    pattern = {**EASY_WEEK, 5: (80, False), 6: (40, False)}
    sunday, monday = DI - timedelta(days=2), DI - timedelta(days=1)

    assert offer_advice(pattern=pattern, decided_days=(sunday,)).proposal
    assert offer_advice(pattern=pattern, decided_days=(monday,)).proposal is None


# --- Vorgezogen ---


def test_moved_session_is_not_repeated() -> None:
    result = rhythm_advice(MI, extra={DI - timedelta(days=1): (40, True)})

    assert result.rule == "moved_forward"
    assert result.session == Session("easy", (50, 60))
    assert result.facts[0] == "Deine harte Einheit bist du diesmal schon früher gelaufen."
    assert kinds(result) == ["short", "rest"]
    assert [run.day for run in result.used_runs] == [DI - timedelta(days=1)]


def test_moved_long_run_is_not_repeated() -> None:
    result = rhythm_advice(SA, extra={DO: (75, False)}, without=[DI])

    assert result.rule == "moved_forward"
    assert result.facts[0] == "Deine lange Einheit bist du diesmal schon früher gelaufen."


# --- Ausgefallen: nachholen oder weglassen ---


def test_missed_hard_run_is_proposed_the_next_day() -> None:
    result = rhythm_advice(DO, without=[MI])

    # Ohne Entscheidung bleibt der freie Tag.
    assert (result.rule, result.session) == ("rhythm_rest", Session("rest"))
    assert result.proposal
    assert result.proposal.missed_day == MI
    assert result.proposal.session == AFTER_FOUR_BY_FOUR
    assert result.proposal.choice is None


def test_accepted_proposal_becomes_the_recommendation() -> None:
    result = rhythm_advice(DO, without=[MI], choice="accept")

    assert (result.rule, result.session) == ("make_up", AFTER_FOUR_BY_FOUR)
    assert result.proposal and result.proposal.choice == "accept"
    assert result.facts == [
        "Ausgefallen: Mittwoch, 02.12., hart",
        "Am Tag danach steht nichts Hartes oder Langes an.",
        "Diesmal Schwelle",
        "Zuletzt VO2max: 4 × 4 min, Mittwoch, 25.11.",
    ]
    assert kinds(result) == ["easy", "short", "rest"]
    assert {run.day.weekday() for run in result.used_runs} == {2}


def test_declined_proposal_keeps_the_recommendation() -> None:
    result = rhythm_advice(DO, without=[MI], choice="decline")

    assert result.rule == "rhythm_rest"
    assert result.proposal and result.proposal.choice == "decline"


def test_no_proposal_on_the_day_before_a_hard_or_long_day() -> None:
    """Freitag: Am Samstag kommt der lange Lauf."""
    assert rhythm_advice(FR, without=[MI]).proposal is None


@pytest.mark.parametrize("day", [MO])
def test_missed_long_run_is_proposed_for_two_days(day: date) -> None:
    result = rhythm_advice(day, without=[SA], choice="accept")

    assert result.session == Session("long", (75, 80))
    assert result.facts == [
        "Ausgefallen: Samstag, 05.12., lang",
        "Am Tag danach steht nichts Hartes oder Langes an.",
        "Deine letzten langen Läufe: 1:15 h, 1:15 h, 1:15 h",
    ]


def test_proposal_can_replace_an_easy_day() -> None:
    pattern = {0: (40, True), 1: (55, False), 4: (75, False)}

    result = rhythm_advice(DI, pattern=pattern, without=[DI - timedelta(days=1)])

    assert result.rule == "rhythm_easy"
    assert result.proposal and result.proposal.session.kind == "hard"


def test_no_proposal_after_a_hard_or_long_run() -> None:
    result = rhythm_advice(DO, without=[MI], extra={MI: (80, False)})

    assert result.rule == "rhythm_rest"
    assert result.proposal is None


def test_no_proposal_on_a_hard_day() -> None:
    """Der lange Lauf am Dienstag fiel aus, heute ist ohnehin ein harter Tag."""
    pattern = {1: (75, False), 2: (40, True), 5: (45, False)}

    result = rhythm_advice(MI, pattern=pattern, without=[DI])

    assert result.rule == "rhythm_hard"
    assert result.proposal is None


def test_no_proposal_when_the_volume_increased() -> None:
    result = rhythm_advice(DO, without=[MI], extra={MO - timedelta(days=7): (130, False)})

    assert result.proposal is None


def test_no_proposal_without_rhythm() -> None:
    assert advise(BASE).proposal is None


def test_choice_without_proposal_changes_nothing() -> None:
    assert rhythm_advice(MI, choice="accept") == rhythm_advice(MI)


# --- Das Ziel ergänzt den Rhythmus ---

ALL_EASY = {0: (40, False), 2: (40, False), 5: (40, False)}


@pytest.mark.parametrize(
    ("goal", "rule"),
    [
        ("half_marathon", "goal_long"),
    ],
)
def test_goal_adds_a_long_run_on_one_usual_day(goal: str, rule: str) -> None:
    assert rhythm_advice(SA, pattern=ALL_EASY, goal=goal).rule == rule
    # An den übrigen Tagen bleibt alles wie gewohnt.
    assert rhythm_advice(MI, pattern=ALL_EASY, goal=goal).rule == "rhythm_easy"
    assert rhythm_advice(SO, pattern=ALL_EASY, goal=goal).rule == "rhythm_rest"


def test_first_long_run_for_the_goal() -> None:
    result = rhythm_advice(SA, pattern=ALL_EASY, goal="half_marathon")

    # Üblich sind 40 Minuten, lang ist es ab 55.
    assert result.session == Session("long", (55, 60))
    assert result.facts == [
        "Dein Ziel: Halbmarathon",
        "In deinem Rhythmus gibt es noch keinen langen Lauf.",
        "Deine übliche Dauer in den letzten vier Wochen: 40 min",
    ]


def test_no_additional_long_run_if_there_was_one_this_week() -> None:
    result = rhythm_advice(
        SA, pattern=ALL_EASY, goal="marathon", extra={MO - timedelta(days=7): (70, False)}
    )

    assert result.rule == "rhythm_easy"


def test_no_additional_long_run_if_the_rhythm_has_one() -> None:
    assert rhythm_advice(DI, goal="marathon").rule == "rhythm_easy"
    # Auch dann nicht, wenn der letzte lange Lauf ausgefallen ist.
    without = [SA - timedelta(days=7)]
    assert rhythm_advice(DI, goal="marathon", without=without).rule == "rhythm_easy"


# --- Tage im Rhythmus, an denen mal so und mal so gelaufen wird ---


def mixed_saturday(**changes: object) -> Recommendation:
    """Samstags zuletzt hart, lang und locker."""
    extra: Days = {
        SA - timedelta(days=7): (40, True),
        SA - timedelta(days=14): (90, False),
        SA - timedelta(days=21): (45, False),
    }
    pattern = {1: (50, False), 3: (50, False)}
    return rhythm_advice(SA, extra=extra, pattern=pattern, weeks=3, **changes)  # type: ignore[arg-type]


def test_mixed_day_uses_the_other_rules() -> None:
    assert mixed_saturday().rule == "hard_run_due"


def test_mixed_day_before_a_hard_day_stays_easy() -> None:
    pattern = {1: (50, False), 6: (40, True)}
    extra: Days = {SA - timedelta(days=7): (50, False), SA - timedelta(days=14): (90, False)}

    result = rhythm_advice(SA, pattern=pattern, extra=extra, weeks=4)

    assert result.rule == "easy"


def mixed_day(
    day: date, pattern: dict[int, tuple[float, bool]], **changes: object
) -> Recommendation:
    """Am Tag der Empfehlung wurde zuletzt einmal locker und einmal lang gelaufen."""
    extra: Days = {day - timedelta(days=7): (50, False), day - timedelta(days=14): (90, False)}
    return rhythm_advice(day, pattern=pattern, extra=extra, weeks=4, **changes)  # type: ignore[arg-type]


def test_mixed_day_before_a_long_day_stays_easy() -> None:
    assert mixed_day(SA, {1: (50, False), 6: (90, False)}).rule == "easy"
    assert mixed_day(SA, {1: (50, False), 3: (50, False)}).rule == "hard_run_due"


def test_mixed_day_does_not_replace_a_missed_hard_day() -> None:
    pattern = {1: (50, False), 2: (40, True)}

    assert mixed_day(SA, pattern, without=[MI]).rule == "easy"


def test_mixed_day_is_not_used_for_an_additional_long_run() -> None:
    """Den ergänzt das Ziel nur an einem Tag, hier samstags."""
    pattern = {2: (50, False), 5: (50, False)}

    assert mixed_day(MO, pattern, goal="marathon").rule != "long_run_due"


def test_mixed_day_can_be_a_rest_day() -> None:
    """Ein einzelner Lauf am freien Tag macht daraus keinen Lauftag."""
    extra: Days = {DO - timedelta(days=7): (40, False), MI: (50, False)}

    assert rhythm_advice(DO, extra=extra).rule == "running_days_reached"


# --- Angebot: hart statt locker (US-17) ---

# Dienstag, Donnerstag und Samstag locker, kein harter Tag.
EASY_WEEK = {1: (50, False), 3: (50, False), 5: (50, False)}


def offer_advice(day: date = DI, **changes: object) -> Recommendation:
    changes.setdefault("pattern", EASY_WEEK)
    changes.setdefault("goal", "10k")
    return rhythm_advice(day, **changes)  # type: ignore[arg-type]


def test_offer_on_an_easy_day() -> None:
    result = offer_advice()

    # Ohne Entscheidung bleibt der lockere Lauf.
    assert (result.rule, result.session.kind) == ("rhythm_easy", "easy")
    assert result.proposal
    assert (result.proposal.kind, result.proposal.choice) == ("offer", None)
    assert result.proposal.session == FIRST_HARD
    assert result.proposal.missed_day is None


def test_accepted_offer_becomes_the_recommendation() -> None:
    result = offer_advice(choice="accept")

    assert (result.rule, result.rule_text) == ("hard_offer", "Angebot angenommen: hart statt locker")
    assert result.session == FIRST_HARD
    assert result.facts == [
        "In deinem Rhythmus gibt es keinen harten Tag, daher das Angebot jede Woche.",
        "Letzte harte Einheit: keine in den letzten vier Wochen erkannt",
        "Diesmal Schwelle",
        "Noch keine Intervalle erkannt, daher der Einstieg",
    ]
    assert kinds(result) == ["easy", "short", "rest"]
    assert result.proposal and result.proposal.choice == "accept"


def test_declined_offer_keeps_the_easy_run() -> None:
    result = offer_advice(choice="decline")

    assert result.rule == "rhythm_easy"
    assert result.proposal and result.proposal.choice == "decline"


@pytest.mark.parametrize("goal", ["half_marathon"])
def test_offer_for_every_goal(goal: str) -> None:
    proposal = offer_advice(goal=goal).proposal

    assert proposal and proposal.kind == "offer"


def test_fitness_gets_the_offer_every_two_weeks() -> None:
    assert offer_advice(goal="fitness", choice="accept").facts[0].endswith(
        "daher das Angebot alle zwei Wochen."
    )


@pytest.mark.parametrize(
    ("goal", "days", "offered"),
    [
        ("10k", 6, False),
        ("marathon", 7, True),
        ("fitness", 7, False),
        ("fitness", 14, True),
    ],
)
def test_offer_waits_after_a_hard_run(goal: str, days: int, offered: bool) -> None:
    hard: Days = {DI - timedelta(days=days): (40, True)}

    assert (offer_advice(goal=goal, extra=hard).proposal is not None) is offered


@pytest.mark.parametrize(("goal", "days", "offered"), [("fitness", 14, True)])
def test_offer_waits_after_a_decision(goal: str, days: int, offered: bool) -> None:
    decided = (DI - timedelta(days=days),)

    assert (offer_advice(goal=goal, decided_days=decided).proposal is not None) is offered


def test_decision_of_the_same_day_does_not_block_the_offer() -> None:
    assert offer_advice(decided_days=(DI,), choice="decline").proposal


def test_no_offer_after_an_unknown_run() -> None:
    assert offer_advice(extra={DI - timedelta(days=3): (40, None)}).proposal is None


def test_no_offer_if_the_rhythm_has_a_hard_day() -> None:
    assert rhythm_advice(DI, goal="10k").proposal is None
    # Auch wenn der harte Tag (Freitag) diesmal ausfiel und lange genug her ist.
    pattern = {1: (50, False), 3: (50, False), 4: (40, True), 5: (50, False)}
    assert rhythm_advice(DI, goal="10k", pattern=pattern, without=[FR - timedelta(days=7)]).proposal is None


def test_no_offer_next_to_a_long_day() -> None:
    """Samstags lang: Donnerstag ist davor, Sonntag danach."""
    pattern = {1: (50, False), 3: (50, False), 6: (80, False), 5: (50, False)}

    assert offer_advice(DI, pattern=pattern).proposal
    assert offer_advice(SA, pattern=pattern).proposal is None
    # Nach dem langen Sonntag steht höchstens der kurze Lauf zur Wahl (US-30).
    monday = offer_advice(MO, pattern={**pattern, 0: (50, False)}).proposal
    assert monday is None or monday.kind == "short"


def test_no_offer_the_day_after_a_long_day_even_if_it_was_moved() -> None:
    """Samstags lang, diesmal schon am Freitag. Sonntag ist trotzdem der Tag danach."""
    pattern = {1: (50, False), 3: (50, False), 5: (80, False), 6: (50, False)}
    moved = {FR - timedelta(days=7): (80.0, False)}

    result = offer_advice(SO - timedelta(days=7), pattern=pattern, extra=moved, without=[SA - timedelta(days=7)])

    assert result.rule == "rhythm_easy"
    assert result.proposal is None


def test_no_offer_with_fewer_than_three_running_days() -> None:
    assert offer_advice(pattern={1: (50, False), 5: (50, False)}).proposal is None


def test_no_offer_without_three_regular_weeks() -> None:
    assert offer_advice(weeks=2).proposal is None
    assert offer_advice(weeks=3).proposal


def test_no_offer_if_the_longest_run_is_short() -> None:
    short_week = {day: (35, False) for day in EASY_WEEK}

    assert offer_advice(pattern=short_week).proposal is None


def test_no_offer_on_a_free_day() -> None:
    assert offer_advice(MI).proposal is None


def test_missed_session_comes_before_the_offer() -> None:
    """Der lange Lauf am Samstag fiel aus. Am Montag wird er angeboten, nicht Intervalle."""
    pattern = {0: (50, False), 2: (50, False), 5: (80, False)}

    result = offer_advice(MO, pattern=pattern, without=[SA])

    assert result.proposal and result.proposal.kind == "make_up"


# --- Für alle gemeinsam ---


def test_same_data_same_recommendation() -> None:
    assert advise(BASE) == advise(list(reversed(BASE)))


@pytest.mark.parametrize(
    "result",
    [
        advise([(20, 50)]),
        advise(BASE),
        rhythm_advice(MI),
        rhythm_advice(DO, without=[MI], choice="accept"),
        rhythm_advice(SA, pattern=ALL_EASY, goal="half_marathon"),
    ],
)
def test_every_recommendation_is_explained(result: Recommendation) -> None:
    assert 2 <= len(result.facts) <= 4
    assert result.rule_text
    assert all(fact for fact in result.facts)
    assert (result.session.intervals is not None) == (result.session.kind == "hard")


# --- Auf Wunsch (US-15) ---


HARD_THURSDAY: dict[int, tuple[float, bool]] = {1: (55, False), 3: (40, True), 5: (75, False)}


def kinds_on_request(result: Recommendation) -> list[str]:
    return [session.kind for session in result.on_request]


def test_free_day_allows_more_on_request() -> None:
    # Freitag: kurz oder den langen Samstag vorziehen, hart nicht so kurz nach Mittwoch.
    friday = rhythm_advice(FR)
    assert (friday.rule, friday.session) == ("rhythm_rest", Session("rest"))
    assert friday.on_request[0] == Session("short", (35, 40))
    assert kinds_on_request(friday) == ["short", "long"]
    assert friday.moves == (Move("long", SA),)
    # Montag: Die harte Einheit vom Mittwoch lässt sich vorziehen.
    monday = rhythm_advice(MO)
    assert kinds_on_request(monday) == ["short", "hard", "hard"]
    assert monday.moves == (Move("hard", MO + timedelta(days=2)),)


def cautions(result: Recommendation) -> list[tuple[str, str]]:
    return [(caution.session.kind, caution.reason) for caution in result.with_caution]


SECOND_HARD = (
    "In den 6 Tagen davor war schon eine harte Einheit. Mit einer zweiten wäre mehr als ein "
    "Drittel deiner Läufe hart."
)


def test_second_hard_run_is_only_suggested_if_more_than_a_third_would_be_hard() -> None:
    monday = rhythm_advice(MO, pattern=HARD_THURSDAY)
    assert kinds_on_request(monday) == ["short"]
    assert cautions(monday) == [("hard", SECOND_HARD)] * 2
    # Mit dem heutigen wären es 2 von 6 Läufen, genau ein Drittel.
    six_runs = {2: (50, False), 3: (40, True), 4: (50, False), 5: (75, False), 6: (50, False)}
    assert kinds_on_request(rhythm_advice(MO, pattern=six_runs)) == ["short", "hard", "hard"]


def test_hard_instead_of_long_is_only_suggested() -> None:
    long_sunday = {1: (50, False), 3: (50, False), 6: (80, False)}
    missing = "Der lange Lauf fehlt dann in dieser Woche."
    assert cautions(rhythm_advice(SO, pattern=long_sunday)) == [("hard", missing)] * 2
    assert cautions(rhythm_advice(SA)) == [("hard", f"{missing} {SECOND_HARD}")] * 2
    # Für diese Ziele ist der lange Lauf wichtiger.
    marathon = rhythm_advice(SA, goal="marathon")
    assert marathon.session.kind == "long" and marathon.with_caution == ()
    assert marathon.wish_limits[0].reason.startswith("Für dein Ziel Marathon")


def test_long_run_can_still_be_moved_forward() -> None:
    # Am freien Tag davor geht es direkt, auch als siebter Lauftag in Folge.
    six_days = {day: (50.0, False) for day in (0, 1, 2, 3, 6)} | {5: (80.0, False)}
    result = rhythm_advice(FR, pattern=six_days)
    assert result.session == Session("rest") and kinds_on_request(result) == ["long"]
    assert result.wish_limits[0] == Limit("short", "In den 6 Tagen davor warst du jeden Tag laufen.")
    # An einem harten Tag davor fiele die harte Einheit aus.
    hard_friday = {0: (50, False), 2: (50, False), 4: (40, True), 5: (80, False)}
    assert [kind for kind, _ in cautions(rhythm_advice(FR, pattern=hard_friday))] == ["long"]


HARD_THE_DAY_BEFORE = "Die letzte harte Einheit war erst einen Tag davor."


@pytest.mark.parametrize(
    ("day", "hard", "long"),
    [
        # Donnerstag nach dem harten Mittwoch, Sonntag nach dem langen Samstag.
        (DO, HARD_THE_DAY_BEFORE, HARD_THE_DAY_BEFORE),
        (SO, "Am Tag davor war ein langer Lauf.", "Der letzte lange Lauf ist noch keine 5 Tage her."),
    ],
)
def test_only_a_short_run_after_a_hard_or_long_day(day: date, hard: str, long: str) -> None:
    result = rhythm_advice(day)

    assert result.rule == "rhythm_rest"
    assert kinds_on_request(result) == ["short"] and result.with_caution == ()
    assert result.wish_limits == (Limit("hard", hard), Limit("long", long))


def test_nothing_on_request_after_more_volume() -> None:
    result = rhythm_advice(FR, extra={MO - timedelta(days=7): (110, False)})

    assert result.rule == "rhythm_rest"
    assert result.on_request == () and result.with_caution == ()
    assert len(result.wish_limits) == 3


def test_both_kinds_of_intervals_on_request() -> None:
    """Die Art im Wechsel zuerst, auf Wunsch auch die andere, an harten Tagen auch (US-29)."""
    tuesday = rhythm_advice(DI)
    assert [s.focus for s in tuesday.on_request] == ["threshold", "vo2max"]
    assert tuesday.due_focus == "threshold"
    wednesday = rhythm_advice(MI)
    assert (wednesday.session.kind, wednesday.session.focus) == ("hard", "threshold")
    assert [(s.kind, s.focus) for s in wednesday.on_request] == [("hard", "vo2max")]


def test_hard_run_can_be_moved_forward() -> None:
    """Hart auf Wunsch kurz vor dem harten Tag zieht ihn vor. Dort ist dann Pause oder locker."""
    tuesday, wednesday = rhythm_advice(DI), rhythm_advice(MI)
    assert kinds_on_request(tuesday) == ["hard", "hard"]
    assert tuesday.moves == (Move("hard", MI),)
    assert [limit.kind for limit in wednesday.wish_limits] == ["long"]
    # Einen Tag vorgezogen: am harten Tag Pause. Zwei Tage: dort locker.
    after_one = rhythm_advice(MI, extra={DI: (40, True)})
    assert (after_one.rule, after_one.session) == ("day_after_hard_or_long", REST)
    after_two = rhythm_advice(MI, extra={DI - timedelta(days=1): (40, True)})
    assert (after_two.rule, after_two.session.kind) == ("moved_forward", "easy")


def test_no_hard_on_request_without_base_or_after_two_hard() -> None:
    short_runs = {1: (35, False), 3: (30, True), 5: (38, False)}
    assert "hard" not in kinds_on_request(rhythm_advice(MO, pattern=short_runs))
    # Am Dienstag zusätzlich hart gelaufen: zwei harte Einheiten in den letzten 7 Tagen.
    extra_hard: Days = {DI: (40, True)}
    result = rhythm_advice(MO, extra=extra_hard, pattern=HARD_THURSDAY)
    assert "hard" not in kinds_on_request(result)


# --- Hoher Puls beim gewöhnlichen Laufen (US-34) ---


def high_pulse(goal: str, *weekdays: date) -> list[Recommendation]:
    """Jemand läuft dreimal pro Woche 30 Minuten, immer anstrengend, aber nie gezielt hart."""
    runs = [
        Run(index, MO - timedelta(days=days), 5000, 30, True, stands_out=False)
        for index, days in enumerate(day for day in range(28, 0, -1) if day % 7 in (6, 4, 2))
    ]
    return [
        recommend(goal, History(day, [run for run in runs if run.day < day]), True)
        for day in weekdays
    ]


def test_a_high_pulse_on_every_run_is_no_reason_for_hard_sessions() -> None:
    [tuesday] = high_pulse("fitness", DI)

    assert (tuesday.rule, tuesday.session.kind) == ("rhythm_easy", "easy")
    assert tuesday.rule_text == "in deinem Rhythmus ein gewöhnlicher Lauftag"
    assert tuesday.facts[0].startswith("Dienstags meist ein gewöhnlicher Lauf")
    assert tuesday.facts[-1] == (
        "Dein Puls ist bei den meisten Läufen hoch. Lauf langsamer oder mach Gehpausen."
    )


def test_first_long_run_fits_the_usual_duration_when_every_run_was_hard() -> None:
    history = make_history([(days, 30, True) for days in (12, 9, 5, 2)])

    assert history.long_threshold < 45


# --- Pausen, Steigerung und Grenzen (Simulation) ---


def test_free_day_after_four_days_without_a_run() -> None:
    result = rhythm_advice(MO, without=[SA])

    assert (result.rule, result.session.kind) == ("free_day_after_break", "easy")
    assert result.alternatives[-1] == Session("rest")


def test_comeback_after_a_pause() -> None:
    pause = [MO - timedelta(days=days) for days in range(1, 23)]
    result = rhythm_advice(MO, without=pause)

    # Locker und kürzer als die üblichen 55 Minuten, nicht an zwei Tagen hintereinander.
    assert (result.rule, result.session) == ("comeback", Session("easy", (35, 40)))
    after = rhythm_advice(MO, without=pause[1:], extra={MO - timedelta(days=1): (35, False)})
    assert (after.rule, after.session) == ("comeback", Session("rest"))


def test_no_extra_run_on_request_beyond_the_usual_days() -> None:
    extra: Days = {DO: (15, False), FR: (15, False), SO: (15, False)}
    result = rhythm_advice(MO, extra=extra)

    assert result.rule == "rhythm_rest"
    assert result.on_request == ()
    assert result.wish_limits[0].kind == "short"


def test_easy_runs_grow_for_long_goals_and_long_runs_stay_in_proportion() -> None:
    planned = rhythm_advice(DI, weeks=8).session
    grown = rhythm_advice(DI, weeks=8, goal="half_marathon")
    low, high = planned.minutes or (0, 0)

    assert grown.session.minutes == (low + 5, high + 5)
    assert grown.facts[-1] == "Für dein Ziel 5 Minuten länger als üblich"
    # Höchstens das 2,5-Fache der üblichen 30 Minuten: nicht länger als zuletzt.
    short_week = {1: (30, False), 3: (30, False), 5: (75, False)}
    assert rhythm_advice(SA, pattern=short_week).session == Session("long", (70, 75))
