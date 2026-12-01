"""Regeln der Empfehlung mit ihren Grenzfällen (US-09).

Läufe werden als (Tage vor der Empfehlung, Minuten, hart) angegeben. Bei allen Beispielen
ist der Tag der Empfehlung Dienstag, der 01.12.2026.
"""

from datetime import date, timedelta

import pytest

from app.coach.rules import Recommendation, Runner, Session, recommend
from app.coach.training import History, Run
from app.coach.wording import minutes_text

DAY = date(2026, 12, 1)
RunSpec = tuple[int, float] | tuple[int, float, bool | None]

# Vier lockere Wochen mit je zwei Läufen, dazu ein langer am 25.11. und ein harter am 20.11.
# Damit greift zunächst keine Regel.
BASE: list[RunSpec] = [
    *[(days, 50) for days in (28, 25, 22, 18, 15)],
    (11, 50, True),
    (8, 50),
    (6, 70),
    (3, 50),
]


def advise(
    runs: list[RunSpec],
    goal: str = "half_marathon",
    level: str = "intermediate",
    days: int = 4,
    is_today: bool = True,
) -> Recommendation:
    built = [
        Run(index, DAY - timedelta(days=spec[0]), 8000, spec[1], spec[2] if len(spec) > 2 else False)
        for index, spec in enumerate(sorted(runs, key=lambda spec: -spec[0]))
    ]
    return recommend(Runner(goal, level, days), History(DAY, built), is_today)


def kinds(recommendation: Recommendation) -> list[str]:
    return [session.kind for session in recommendation.alternatives]


# --- Zu wenig Daten ---


@pytest.mark.parametrize("runs", [[(20, 50)], [(13, 50), (14, 50), (15, 50)]])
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


def test_general_recommendation_is_shorter_for_beginners() -> None:
    assert advise([(5, 50)], level="beginner").session.minutes == (20, 30)


@pytest.mark.parametrize(
    ("runs", "expected"),
    [
        ([(20, 50)], "Seit Dienstag, 17.11.: kein Lauf"),
        ([(5, 50)], "Seit Dienstag, 17.11.: ein Lauf"),
        ([(5, 50), (6, 50)], "Seit Dienstag, 17.11.: zwei Läufe"),
    ],
)
def test_facts_for_too_little_data(runs: list[RunSpec], expected: str) -> None:
    result = advise(runs)

    assert result.facts == [
        expected,
        "Ab 3 Läufen in 14 Tagen wird die Empfehlung persönlich.",
    ]
    assert len(result.used_runs) == len([run for run in runs if run[0] <= 14])


def test_too_little_data_comes_before_running_days() -> None:
    assert advise([(1, 50), (2, 50)], days=2).rule == "too_little_data"


# --- Lauftage erreicht ---


def test_rest_when_running_days_are_reached() -> None:
    result = advise([(6, 60), (4, 40), (3, 40), (2, 40), (9, 40)], days=4)

    assert result.rule == "running_days_reached"
    assert result.session == Session("rest")
    assert result.alternatives == []
    assert result.facts == [
        "Seit Mittwoch, 25.11.: 4 von 4 Lauftagen",
        "Zusammen warst du dabei 3:00 h unterwegs.",
    ]
    assert len(result.used_runs) == 4


@pytest.mark.parametrize(
    "runs",
    [
        [(7, 40), (4, 40), (3, 40), (2, 40)],  # einer davon liegt 7 Tage zurück
        [(4, 40), (4, 20), (3, 40), (2, 40)],  # zwei Läufe an einem Tag
    ],
)
def test_running_days_not_reached(runs: list[RunSpec]) -> None:
    assert advise(runs, days=4).rule != "running_days_reached"


def test_running_days_come_before_day_after_hard() -> None:
    runs: list[RunSpec] = [(4, 40), (3, 40), (2, 40), (1, 40, True)]

    assert advise(runs, days=4).rule == "running_days_reached"


# --- Am Tag davor hart oder lang ---


def test_easy_day_after_hard_run() -> None:
    result = advise([(8, 45), (5, 70), (3, 45), (1, 45, True)])

    assert result.rule == "day_after_hard_or_long"
    assert result.session == Session("short", (25, 35))
    assert kinds(result) == ["rest"]
    assert result.facts == [
        "Gestern: 45 min, hart",
        "Deine übliche Dauer in den letzten vier Wochen: 45 min",
    ]
    assert [run.minutes for run in result.used_runs] == [45]


def test_easy_day_after_long_run() -> None:
    result = advise([(8, 45), (5, 45), (3, 45), (1, 87)])

    assert result.rule == "day_after_hard_or_long"
    assert result.facts[0] == "Gestern: 1:27 h, lang"


def test_fact_says_today_when_recommending_for_tomorrow() -> None:
    result = advise([(8, 45), (5, 70), (3, 45), (1, 45, True)], is_today=False)

    assert result.facts[0] == "Heute: 45 min, hart"


def test_second_run_of_the_day_before_counts() -> None:
    result = advise([(8, 45), (5, 70), (1, 45, True), (1, 20)])

    assert result.rule == "day_after_hard_or_long"
    assert [run.is_hard for run in result.used_runs] == [True]


@pytest.mark.parametrize("last", [(1, 45, False), (1, 45, None), (2, 45, True)])
def test_no_restriction_after_easy_or_earlier_runs(last: RunSpec) -> None:
    assert advise([(8, 45), (5, 70), (3, 45), last]).rule != "day_after_hard_or_long"


def test_day_after_hard_comes_before_volume() -> None:
    runs: list[RunSpec] = [(28, 20), (20, 20), (5, 70), (3, 60), (1, 60, True)]

    assert advise(runs).rule == "day_after_hard_or_long"


# --- Umfang ---


def volume(last_week: float, weeks_before: float, first: int = 28) -> Recommendation:
    """Zwei gleich lange Läufe in der letzten Woche, vorher einer pro Woche."""
    return advise(
        [(first, weeks_before), (20, weeks_before), (13, weeks_before)]
        + [(5, last_week / 2), (3, last_week / 2)],
        goal="10k",
    )


def test_short_run_when_volume_increased() -> None:
    result = volume(last_week=131, weeks_before=100)

    assert result.rule == "volume_increased"
    assert result.session.kind == "short"
    assert kinds(result) == ["rest"]
    assert result.facts == [
        "Seit Dienstag, 24.11.: 2:11 h gelaufen",
        "In den drei Wochen davor: 1:40 h pro Woche im Schnitt",
    ]
    assert len(result.used_runs) == 2


def test_volume_up_to_130_percent_is_fine() -> None:
    assert volume(last_week=130, weeks_before=100).rule != "volume_increased"


@pytest.mark.parametrize(("first", "applies"), [(27, False), (28, True), (60, True)])
def test_volume_needs_28_days_of_data(first: int, applies: bool) -> None:
    assert (volume(200, 60, first).rule == "volume_increased") is applies


def test_volume_boundary_between_both_periods() -> None:
    last: list[RunSpec] = [(28, 60), (13, 60), (3, 20)]

    # Vor 7 Tagen: 60 Minuten gegen 40 pro Woche. Vor 8 Tagen: 20 gegen 53.
    assert advise([*last, (7, 40)], goal="10k").rule == "volume_increased"
    assert advise([*last, (8, 40)], goal="10k").rule != "volume_increased"


def test_volume_after_a_break() -> None:
    result = advise([(60, 50), (5, 30), (4, 30), (2, 30)])

    assert result.rule == "volume_increased"
    assert result.facts[1] == "In den drei Wochen davor: 0 min pro Woche im Schnitt"


# --- Langer Lauf ---


def without_long_run(**changes: object) -> Recommendation:
    return advise([run if run[0] != 6 else (7, 70) for run in BASE], **changes)  # type: ignore[arg-type]


def test_long_run_when_none_in_six_days() -> None:
    result = without_long_run()

    assert result.rule == "long_run_due"
    # 90 bis 105 % von 70 Minuten.
    assert result.session == Session("long", (65, 75))
    assert kinds(result) == ["easy", "short", "rest"]
    assert result.facts == [
        "Dein Ziel: Halbmarathon",
        "Seit Mittwoch, 25.11.: kein langer Lauf",
        "Dein längster Lauf in den letzten vier Wochen: 1:10 h, Dienstag, 24.11.",
    ]
    assert [run.minutes for run in result.used_runs] == [70]


@pytest.mark.parametrize(
    ("goal", "applies"),
    [("half_marathon", True), ("marathon", True), ("10k", False), ("fitness", False)],
)
def test_long_run_only_for_long_goals(goal: str, applies: bool) -> None:
    assert (without_long_run(goal=goal).rule == "long_run_due") is applies


def test_long_run_for_beginners_too() -> None:
    assert without_long_run(level="beginner").rule == "long_run_due"


def test_fact_names_the_marathon() -> None:
    assert without_long_run(goal="marathon").facts[0] == "Dein Ziel: Marathon"


def test_no_long_run_when_there_was_one() -> None:
    assert advise(BASE).rule != "long_run_due"


@pytest.mark.parametrize(
    ("longest", "expected"),
    [
        (50, (45, 55)),  # genau 45, nicht auf 50 aufgerundet
        (51, (50, 55)),  # 45,9 wird aufgerundet
        (72, (65, 75)),
        (150, (135, 150)),  # 157,5 wird begrenzt
        (200, (135, 150)),
    ],
)
def test_duration_of_the_long_run(longest: float, expected: tuple[int, int]) -> None:
    runs: list[RunSpec] = [(13, 30), (12, 30), (10, 30), (9, longest), (3, 30)]

    assert advise(runs).session == Session("long", expected)


def test_long_run_is_longer_than_easy_run_for_short_distances() -> None:
    result = advise([(13, 10), (10, 10), (7, 10)])

    assert result.session == Session("long", (25, 30))
    # Der kurze Lauf wäre genauso lang wie der lockere und ist keine eigene Alternative.
    assert result.alternatives == [Session("easy", (20, 25)), Session("rest")]


def test_lower_end_of_the_recommendation_counts_as_long() -> None:
    for longest in range(20, 160):
        runs: list[RunSpec] = [(13, 20), (12, 20), (10, 20), (9, longest)]
        low = (advise(runs).session.minutes or (0, 0))[0]

        history = History(DAY, [Run(0, DAY - timedelta(days=spec[0]), 1, spec[1], False) for spec in runs])
        assert history.is_long(Run(1, DAY, 1, low, False)), longest


# --- Harte Einheit ---


def without_hard_run(**changes: object) -> Recommendation:
    runs = [run if run[0] != 11 else (11, 50) for run in BASE]
    return advise(runs, **changes)  # type: ignore[arg-type]


def test_hard_run_when_nothing_hard_in_six_days() -> None:
    result = advise(BASE)

    assert result.rule == "hard_run_due"
    assert result.session == Session("hard", (40, 45))
    assert kinds(result) == ["easy", "short", "rest"]
    assert result.facts == [
        "Letzte harte Einheit: Freitag, 20.11., 11 Tage vorher",
        "Seit Mittwoch, 25.11.: 2 von 4 Lauftagen",
        "Dein längster Lauf in den letzten vier Wochen: 1:10 h, Mittwoch, 25.11.",
    ]
    # Der letzte harte und die Läufe der letzten sechs Tage.
    assert [(DAY - run.day).days for run in result.used_runs] == [11, 6, 3]


def test_no_hard_run_at_all() -> None:
    result = without_hard_run()

    assert result.rule == "hard_run_due"
    assert result.facts[0] == "Letzte harte Einheit: keine in den letzten vier Wochen erkannt"
    assert [(DAY - run.day).days for run in result.used_runs] == [6, 3]


@pytest.mark.parametrize("level", ["intermediate", "advanced"])
@pytest.mark.parametrize("goal", ["10k", "half_marathon", "marathon", "fitness"])
def test_hard_run_for_every_goal_but_not_for_beginners(goal: str, level: str) -> None:
    assert advise(BASE, goal=goal, level=level).rule == "hard_run_due"
    assert advise(BASE, goal=goal, level="beginner").rule == "easy"


@pytest.mark.parametrize(("days", "applies"), [(6, False), (7, True)])
def test_hard_run_waits_six_days(days: int, applies: bool) -> None:
    runs = [*BASE, (days, 20, True)]

    assert (advise(runs).rule == "hard_run_due") is applies


@pytest.mark.parametrize(("days", "applies"), [(2, False), (6, False), (7, True)])
def test_no_hard_run_if_a_recent_run_is_unknown(days: int, applies: bool) -> None:
    assert (advise([*BASE, (days, 20, None)]).rule == "hard_run_due") is applies


@pytest.mark.parametrize(("longest", "applies"), [(39.9, False), (40, True)])
def test_hard_run_needs_a_run_of_40_minutes(longest: float, applies: bool) -> None:
    runs: list[RunSpec] = [(10, 30), (8, 30), (6, longest), (3, 30)]

    assert (advise(runs).rule == "hard_run_due") is applies


# --- Sonst locker ---


def test_otherwise_easy() -> None:
    result = advise([*BASE, (4, 20, True)])

    assert result.rule == "easy"
    # 90 bis 110 % der üblichen Dauer von 50 Minuten.
    assert result.session == Session("easy", (45, 55))
    assert kinds(result) == ["short", "rest"]
    assert result.facts == [
        "Seit Mittwoch, 25.11.: 3 von 4 Lauftagen",
        "Letzte harte Einheit: Freitag, 27.11., 4 Tage vorher",
        "Deine übliche Dauer in den letzten vier Wochen: 50 min",
    ]


def test_every_used_run_is_named_once() -> None:
    result = advise([*BASE, (4, 20, True)])

    assert [(DAY - run.day).days for run in result.used_runs] == [6, 4, 3]


@pytest.mark.parametrize(
    ("minutes", "expected"),
    [(0, "0 min"), (59.4, "59 min"), (59.5, "1:00 h"), (60, "1:00 h"), (125, "2:05 h")],
)
def test_minutes_are_written_as_hours_from_60(minutes: float, expected: str) -> None:
    assert minutes_text(minutes) == expected


def test_easy_explains_unknown_runs() -> None:
    result = advise([*BASE, (2, 20, None)])

    assert result.rule == "easy"
    assert result.facts[1] == "Nicht alle Läufe lassen sich einordnen, deshalb nichts Hartes."


@pytest.mark.parametrize(
    ("usual", "easy", "short"),
    [
        (10, (20, 25), None),  # begrenzt auf 20 Minuten, kurz wäre genauso lang
        (25, (25, 30), (20, 25)),
        (30, (25, 35), (20, 25)),
        (44, (40, 50), (25, 35)),
        (60, (55, 65), (35, 45)),
        (120, (70, 85), (45, 55)),  # begrenzt auf 75 Minuten
    ],
)
def test_durations_follow_the_usual_duration(
    usual: float, easy: tuple[int, int], short: tuple[int, int] | None
) -> None:
    runs: list[RunSpec] = [(10, usual), (8, usual), (5, usual), (3, usual)]

    result = advise(runs, goal="10k", level="beginner")

    assert result.session == Session("easy", easy)
    expected = [Session("short", short)] if short else []
    assert result.alternatives == [*expected, Session("rest")]


# --- Für alle gemeinsam ---


def test_same_data_same_recommendation() -> None:
    assert advise(BASE) == advise(list(reversed(BASE)))


@pytest.mark.parametrize(
    "result",
    [
        advise([(20, 50)]),
        advise([(6, 60), (4, 40), (3, 40), (2, 40)]),
        advise([(8, 45), (5, 70), (3, 45), (1, 45, True)]),
        advise([(8, 45), (5, 70), (1, 45, True), (1, 80, True)]),
        volume(200, 60),
        without_long_run(),
        advise(BASE),
        advise([*BASE, (4, 20, True)]),
    ],
)
def test_every_recommendation_is_explained(result: Recommendation) -> None:
    assert 2 <= len(result.facts) <= 4
    assert result.rule_text
    assert all(isinstance(fact, str) and fact for fact in result.facts)
