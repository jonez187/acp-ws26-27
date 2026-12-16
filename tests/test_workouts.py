"""Welche harte Einheit als Nächstes dran ist: Wechsel und Stufen (US-17)."""

from datetime import date, timedelta

import pytest

from app.coach.training import History, Intervals, Run
from app.coach.workouts import (
    STAGES,
    focus_of,
    intervals_text,
    next_workout,
    stage_of,
    total_minutes,
)

DAY = date(2026, 12, 2)
T1, T2, T3 = STAGES["threshold"]
V1, V2, V3 = STAGES["vo2max"]
HardSpec = tuple[int, Intervals | None]


def plan(*hard: HardSpec, easy_days: tuple[int, ...] = (1, 3, 5), wished=None):
    """Harte Läufe als (Tage vorher, Intervalle), dazu ein paar lockere."""
    runs = [Run(index, DAY - timedelta(days=days), 1, 40, True, intervals) for index, (days, intervals) in enumerate(hard)]
    runs += [Run(100 + days, DAY - timedelta(days=days), 1, 50, False) for days in easy_days]
    return next_workout(History(DAY, sorted(runs, key=lambda run: run.day)), wished)


def test_stages() -> None:
    assert [T1, T2, T3] == [Intervals(3, 300, 120), Intervals(3, 360, 120), Intervals(3, 480, 120)]
    assert [V1, V2, V3] == [Intervals(4, 120, 120), Intervals(4, 180, 180), Intervals(4, 240, 180)]


@pytest.mark.parametrize(
    ("intervals", "focus", "stage"),
    [
        (Intervals(3, 299, 120), "vo2max", 3),
        (Intervals(10, 60, 60), "vo2max", 1),
    ],
)
def test_focus_and_stage_of_own_intervals(intervals: Intervals, focus: str, stage: int) -> None:
    assert (focus_of(intervals), stage_of(intervals)) == (focus, stage)


@pytest.mark.parametrize(
    ("intervals", "text"),
    [
        (V3, "4 × 4 min"),
        (Intervals(6, 120, 60), "6 × 2 min"),
        (Intervals(6, 150, 90), "6 × 2,5 min"),
        (Intervals(10, 90, 60), "10 × 90 s"),
    ],
)
def test_intervals_text(intervals: Intervals, text: str) -> None:
    assert intervals_text(intervals) == text


def test_total_minutes_with_warm_up_and_cool_down() -> None:
    assert total_minutes(V3) == 20 + 16 + 9
    assert total_minutes(T1) == 20 + 15 + 4


def test_start_with_threshold_on_stage_1() -> None:
    workout = plan()

    assert (workout.focus, workout.stage, workout.intervals) == ("threshold", 1, T1)
    assert workout.facts == [
        "Diesmal Schwelle",
        "Noch keine Intervalle erkannt, daher der Einstieg",
    ]


def test_hard_runs_without_intervals_do_not_change_the_start() -> None:
    assert plan((3, None), (10, None)).intervals == T1


@pytest.mark.parametrize(
    ("history", "expected"),
    [
        ([(21, T1), (14, V1), (7, T2)], V2),
        ([(28, T1), (21, V1), (14, T2), (7, V2)], T3),
    ],
)
def test_alternate_and_step_up(history: list[HardSpec], expected: Intervals) -> None:
    assert plan(*history).intervals == expected


def test_step_up_only_from_the_same_focus() -> None:
    """Zweimal Schwelle nacheinander: VO2max bleibt auf der Einstiegsstufe."""
    workout = plan((14, T1), (7, T2))

    assert (workout.focus, workout.stage) == ("vo2max", 2)


def test_facts_name_the_last_session_of_the_same_focus() -> None:
    assert plan((14, T1), (7, V1)).facts == [
        "Diesmal Schwelle",
        "Zuletzt Schwelle: 3 × 5 min, Mittwoch, 18.11.",
    ]


def test_other_focus_starts_on_the_stage_of_the_last_one() -> None:
    """Wer selbst 4 × 4 läuft, bekommt Schwelle gleich auf Stufe 3."""
    workout = plan((7, V3))

    assert (workout.focus, workout.stage, workout.intervals) == ("threshold", 3, T3)
    assert workout.facts == [
        "Diesmal Schwelle",
        "Zuletzt VO2max: 4 × 4 min, Mittwoch, 25.11.",
    ]


def test_wished_focus_on_its_own_stage() -> None:
    """Auf Wunsch die andere Art (US-29): eigene Stufe, und sie steigt höchstens eine."""
    wished = plan((14, V1), (7, T2), wished="vo2max")
    assert (wished.focus, wished.stage, wished.due) == ("vo2max", 2, "vo2max")
    again = plan((14, T1), (7, V1), wished="vo2max")
    assert (again.focus, again.stage, again.due) == ("vo2max", 2, "threshold")
    assert again.facts[0] == "Diesmal VO2max auf Wunsch, im Wechsel wäre Schwelle dran"
    # Danach geht der Wechsel von der zuletzt gelaufenen Art weiter.
    assert plan((14, T1), (7, V1), (3, V2)).focus == "threshold"


def test_own_intervals_on_the_highest_stage_are_kept() -> None:
    own_threshold = Intervals(2, 720, 180)

    assert plan((14, own_threshold), (7, V3)).intervals == own_threshold
    # Eigene Intervalle auf niedrigerer Stufe werden durch die nächste ersetzt.
    assert plan((14, Intervals(3, 390, 120)), (7, V3)).intervals == T3


def test_too_long_own_intervals_are_replaced() -> None:
    own = Intervals(5, 600, 120)

    assert total_minutes(own) > 75
    assert plan((14, own), (7, V3)).intervals == T3


def test_unknown_focus_of_the_last_hard_run_is_skipped() -> None:
    """Ohne Runden zählt der vorige erkannte Lauf für den Wechsel."""
    assert plan((14, V1), (7, None)).intervals == T1


@pytest.mark.parametrize(("days", "stage"), [(14, 2), (15, 1)])
def test_step_down_after_two_weeks_without_hard_run(days: int, stage: int) -> None:
    workout = plan((days + 7, T1), (days, V1))

    assert workout.stage == stage
    if stage == 1:
        assert workout.facts[-1] == (
            "Mehr als zwei Wochen ohne harte Einheit, daher etwas leichter"
        )


def test_step_down_never_below_stage_1() -> None:
    workout = plan((20, T1))

    assert (workout.focus, workout.stage) == ("vo2max", 1)
    assert workout.facts[-1] != "Mehr als zwei Wochen ohne harte Einheit, daher etwas leichter"


def test_step_down_also_replaces_own_intervals() -> None:
    own_threshold = Intervals(2, 720, 180)

    assert plan((28, own_threshold), (21, V3)).intervals == T2


def test_any_hard_run_prevents_the_step_down() -> None:
    assert plan((21, T1), (20, V1), (5, None)).intervals == T2


@pytest.mark.parametrize(("days", "expected"), [(56, V1), (57, T1)])
def test_earlier_sessions_are_remembered_for_eight_weeks(days: int, expected: Intervals) -> None:
    workout = plan((days, T1), (3, None))

    assert workout.intervals == expected


def test_unknown_runs_do_not_prevent_the_step_down() -> None:
    runs = [
        Run(1, DAY - timedelta(days=21), 1, 40, True, V2),
        Run(2, DAY - timedelta(days=20), 1, 40, True, T2),
        Run(3, DAY - timedelta(days=3), 1, 40, None, None),
    ]

    # VO2max wäre auf Stufe 3 dran, nach drei Wochen ohne harte Einheit Stufe 2.
    assert next_workout(History(DAY, runs)).intervals == V2
