"""Die nächsten 7 Tage planen (US-33)."""

from collections.abc import Iterator
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from activity_files import make_fit
from app.clock import get_now
from app.coach.planned import Plan, PlanKind, PlannedDay, active_plan, with_usual_days
from app.coach.planning import Planner
from app.coach.rhythm import Rhythm, with_extra_runs
from app.coach.rules import Recommendation, expected_session, recommend
from app.coach.training import History, Run
from app.main import create_app

# Dienstags locker, mittwochs hart, samstags lang.
MONDAY = date(2026, 11, 30)
HABITS: dict[int, tuple[PlanKind, int]] = {1: ("easy", 55), 2: ("hard", 50), 5: ("long", 85)}
GOAL = "half_marathon"
FRIDAY_CLASH = (
    "Zwischen der harten Einheit am Freitag und dem langen Lauf am Samstag fehlt ein Tag Pause."
)
SHORT: dict[str, PlanKind] = {"r": "rest", "e": "easy", "h": "hard", "l": "long"}


def kinds(text: str) -> tuple[PlanKind, ...]:
    return tuple(SHORT[letter] for letter in text)


def letters(found: Any) -> str:
    return "".join("e" if kind == "short" else kind[0] for kind in found)


def usual_runs(until: date, weeks: int = 8) -> list[Run]:
    days = [until - timedelta(days=days) for days in range(7 * weeks, 0, -1)]
    return [
        Run(index, day, 0.0, HABITS[day.weekday()][1], HABITS[day.weekday()][0] == "hard")
        for index, day in enumerate(days)
        if day.weekday() in HABITS
    ]


def planner(day: date, runs: list[Run] | None = None, plan: Plan | None = None) -> Planner:
    runs = usual_runs(day) if runs is None else runs
    history = History(day, with_usual_days(runs, plan or {}))
    history = replace(history, runs=with_extra_runs(history))
    plan = active_plan(plan or {}, history)
    session = recommend(GOAL, history, True, plan=plan).session
    return Planner(GOAL, history, session, expected_session(GOAL, history, (), plan), plan)


def on_day(day: date, runs: list[Run], plan: Plan) -> Recommendation:
    history = History(day, with_usual_days(runs, plan))
    return recommend(GOAL, history, True, plan=active_plan(plan, history))


def run(id: int, day: date, minutes: float, is_hard: bool = False) -> Run:
    return Run(id, day, 0.0, minutes, is_hard)


def test_moved_week_fits_and_keeps_the_rhythm() -> None:
    week = planner(MONDAY)
    assert letters(week.kinds) == "rehrrlr"

    moved = week.check(kinds("rrehrlr"), {})

    assert moved.verdict.level == "fits"
    assert letters(session.kind for session in moved.after) == "rehrrlr"
    rows = week.rows_to_store(moved.kinds, {})
    wednesday, thursday = MONDAY + timedelta(days=2), MONDAY + timedelta(days=3)
    assert rows[wednesday].from_day == MONDAY + timedelta(days=1)
    assert rows[thursday].from_day == wednesday


@pytest.mark.parametrize(
    ("plan", "level", "reason"),
    [
        ("rerrhlr", "impossible", FRIDAY_CLASH),
        (
            "rehlrrr",
            "impossible",
            "Zwischen der harten Einheit am Mittwoch und dem langen Lauf am Donnerstag "
            "fehlt ein Tag Pause.",
        ),
        # Ein lockerer Lauf mehr passt, egal an welchem Tag. Zwei sind zu viel.
        ("eehrrlr", "fits", None),
        ("rehrrle", "fits", None),
        ("eehrrle", "impossible", "Das wäre viel mehr, als du zuletzt gelaufen bist."),
        (
            "lrrerlr",
            "impossible",
            "Deine langen Läufe am Samstag und Montag liegen zu nah beieinander.",
        ),
    ],
)
def test_what_fits(plan: str, level: str, reason: str | None) -> None:
    found = planner(MONDAY).check(kinds(plan), {}).verdict

    assert (found.level, found.reason) == (level, reason)


def test_easy_run_does_not_question_the_usual_hard_day() -> None:
    # Donnerstag statt Mittwoch hart. Am Freitag kommt ein lockerer Lauf dazu.
    thursday = MONDAY + timedelta(days=3)
    wednesday = thursday - timedelta(days=1)
    runs = [*usual_runs(MONDAY), run(900, wednesday, 40), run(901, thursday, 50, True)]
    week = planner(thursday + timedelta(days=1), runs)
    assert letters(week.kinds) == "rlrrehr"

    assert "harte" not in (week.check(kinds("elrrehr"), {}).verdict.reason or "")


def test_second_session_is_moved_along() -> None:
    week = planner(MONDAY)

    solution = week.solve_move(week.check(kinds("rerrhlr"), {}), target=4)

    assert solution
    assert letters(solution.kinds) == "rerrhrl"


def test_session_lost_after_the_week_is_named_and_can_be_moved() -> None:
    # Ab Samstag: Die harte Einheit kommt auf Freitag, direkt vor den langen Lauf am 12.12.
    week = planner(date(2026, 12, 5))
    checked = week.check(kinds("lrrerrh"), {})

    assert checked.verdict.level == "not_ideal"
    assert checked.verdict.reason == (
        "Dein langer Lauf am Samstag, 12.12. fällt dann aus, "
        "weil am Freitag davor die harte Einheit liegt."
    )
    solution = week.solve_lost(checked)
    assert solution
    assert solution.later == {date(2026, 12, 13): "long"}
    assert week.check(solution.kinds, solution.later).verdict.level == "fits"


def test_lost_session_is_named_together_with_another_reason() -> None:
    # Der Vorschlag gehört zum langen Lauf, also muss auch dastehen, dass er ausfällt.
    checked = planner(date(2026, 12, 5)).check(kinds("lrrhrrh"), {})

    assert checked.verdict.reason == (
        "Dein langer Lauf am Samstag, 12.12. fällt dann aus, "
        "weil am Freitag davor die harte Einheit liegt. "
        "Mit der harten Einheit am Freitag wäre mehr als ein Drittel deiner Läufe hart."
    )


def test_single_added_easy_run_costs_no_later_session() -> None:
    # Bei zwei Läufen pro Woche sind es mit einem dritten schon über 50 % mehr.
    friday = date(2026, 12, 4)
    week = planner(friday, [run for run in usual_runs(friday) if run.day.weekday() != 1])

    one, two = week.check(kinds("rlrerhr"), {}), week.check(kinds("rleerhr"), {})

    assert (one.verdict.level, one.lost, one.after[1].kind) == ("fits", None, "long")
    assert two.verdict.level == "impossible"


def test_added_runs_of_the_days_before_count_too() -> None:
    # Am Montag kam schon einer dazu. Am Dienstag ginge sonst gleich der nächste.
    plan = planner(MONDAY).rows_to_store(kinds("eehrrlr"), {})
    runs = [*usual_runs(MONDAY), run(900, MONDAY, 55)]
    tuesday = planner(MONDAY + timedelta(days=1), runs, plan)
    assert letters(tuesday.kinds) == "ehrrlrr"

    assert tuesday.check(kinds("ehrelrr"), {}).verdict.level == "impossible"
    assert tuesday.check(kinds("ehrrlre"), {}).verdict.level == "fits"


@pytest.mark.parametrize(("ran_monday", "expected"), [(True, "hrrlrre"), (False, "hrrlrre")])
def test_run_on_the_day_of_a_moved_one_costs_no_session(ran_monday: bool, expected: str) -> None:
    # Den lockeren Lauf von Dienstag auf Montag gelegt und am Dienstag trotzdem gelaufen. Mit
    # kürzeren langen Läufen sind das über 30 % mehr als sonst.
    tuesday = MONDAY + timedelta(days=1)
    runs = [replace(run, minutes=60) if run.minutes == 85 else run for run in usual_runs(MONDAY)]
    if ran_monday:
        runs.append(run(900, MONDAY, 55))
    runs.append(run(901, tuesday, 55))
    plan = {MONDAY: PlannedDay("easy", "rest", tuesday, MONDAY)}

    week = planner(tuesday + timedelta(days=1), runs, plan)

    assert (letters(week.kinds), week.held_back) == (expected, [])


@pytest.mark.parametrize(
    ("added", "expected"),
    [
        # Einmal am freien Montag gelaufen, ohne es zu planen.
        ([(0, 60, False)], "hrrl"),
        # Zwei sind zu viel, und ein langer zählt immer.
        ([(0, 60, False), (-1, 60, False)], "erre"),
        ([(0, 85, False)], "erre"),
    ],
)
def test_single_unplanned_easy_run_costs_no_session(
    added: list[tuple[int, int, bool]], expected: str
) -> None:
    runs = usual_runs(MONDAY + timedelta(days=2))
    for index, (offset, minutes, is_hard) in enumerate(added):
        runs.append(run(900 + index, MONDAY + timedelta(days=offset), minutes, is_hard))

    week = planner(MONDAY + timedelta(days=2), sorted(runs, key=lambda run: run.day))

    assert letters(week.kinds)[:4] == expected


def test_run_instead_of_a_missed_one_is_not_extra() -> None:
    # Dienstag ausgefallen, dafür am Donnerstag gelaufen.
    friday = MONDAY + timedelta(days=4)
    runs = [found for found in usual_runs(friday) if found.day != MONDAY + timedelta(days=1)]
    thursday = run(900, MONDAY + timedelta(days=3), 55)

    assert not any(found.is_extra for found in with_extra_runs(History(friday, [*runs, thursday])))


def test_days_held_back_by_the_volume_are_named() -> None:
    # Zwei zusätzliche Läufe am Wochenende davor.
    runs = [*usual_runs(MONDAY), run(900, MONDAY, 60), run(901, MONDAY - timedelta(days=1), 60)]
    tuesday = MONDAY + timedelta(days=1)

    week = planner(tuesday + timedelta(days=1), [*runs, run(902, tuesday, 55)])

    assert week.kinds[0] == "easy"
    assert week.held_back[0] == tuesday + timedelta(days=1)


def test_undo_brings_back_an_earlier_suggestion() -> None:
    # Der Coach plante hart und lang, rechnet inzwischen aber vorsichtiger.
    runs = [*usual_runs(MONDAY), run(900, MONDAY, 60), run(901, MONDAY - timedelta(days=1), 60)]
    runs.append(run(902, MONDAY + timedelta(days=1), 55))
    wednesday, earlier = MONDAY + timedelta(days=2), kinds("hrrlrre")
    history = History(wednesday, runs)
    session = expected_session(GOAL, history, (), {})
    week = Planner(GOAL, history, session, session, {}, (), earlier)

    plan = week.rows_to_store(earlier, {})

    assert week.check(earlier, {}).verdict.level == "fits"
    restored = planner(wednesday, runs, plan)
    assert (restored.kinds, restored.coach, restored.is_own) == (earlier, earlier, False)


def test_planned_day_is_the_recommendation() -> None:
    plan = planner(MONDAY).rows_to_store(kinds("rrehrlr"), {})
    thursday = MONDAY + timedelta(days=3)
    runs = [*usual_runs(MONDAY), run(900, MONDAY + timedelta(days=2), 55)]

    found = on_day(thursday, runs, plan)

    assert (found.rule, found.session.kind) == ("planned", "hard")
    assert found.facts[0] == "Du hast die harte Einheit von Mittwoch auf Donnerstag gelegt."
    # Nach der verschobenen Einheit fragt am Freitag niemand.
    friday = on_day(thursday + timedelta(days=1), [*runs, run(901, thursday, 50, True)], plan)
    assert friday.proposal is None or friday.proposal.kind != "make_up"


def test_plan_that_no_longer_works_gives_way() -> None:
    plan = planner(MONDAY).rows_to_store(kinds("rrehrlr"), {})
    # Am Mittwoch doch schon hart gelaufen.
    runs = [*usual_runs(MONDAY), run(900, MONDAY + timedelta(days=2), 50, True)]

    found = on_day(MONDAY + timedelta(days=3), runs, plan)

    assert found.session.kind == "rest"
    assert found.plan_problem == (
        "Geplant war eine harte Einheit, das passt nicht mehr. "
        "Deine harten Einheiten am Mittwoch und Donnerstag liegen zu nah beieinander."
    )


@pytest.mark.parametrize(("weeks", "hard_day"), [(1, 2), (2, 2), (3, 3)])
def test_new_rhythm_after_three_equal_weeks(weeks: int, hard_day: int) -> None:
    runs, plan = usual_runs(MONDAY), {}
    for week in range(weeks):
        monday = MONDAY + timedelta(days=7 * week)
        for weekday, (kind, minutes) in HABITS.items():
            # Die harte Einheit läuft donnerstags.
            day = monday + timedelta(days=3 if kind == "hard" else weekday)
            runs.append(run(900 + len(runs), day, minutes, kind == "hard"))
        plan[monday + timedelta(days=2)] = PlannedDay("rest", "hard")
        plan[monday + timedelta(days=3)] = PlannedDay("hard", "rest", monday + timedelta(days=2))
    history = History(MONDAY + timedelta(days=7 * weeks), with_usual_days(runs, plan))

    habits = Rhythm(history, plan).habits

    assert [day for day, habit in habits.items() if habit == "hard"] == [hard_day]


# --- Endpunkte ---


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    app = create_app(tmp_path / "test.db")
    now = datetime(2026, 11, 30, 12, tzinfo=timezone.utc)
    app.dependency_overrides[get_now] = lambda: now
    with TestClient(app) as test_client:
        test_client.put("/api/profile", json={"goal": GOAL, "max_hr": 200})
        for usual in usual_runs(MONDAY, weeks=5):
            content = make_fit(
                start=datetime.combine(usual.day, datetime.min.time(), timezone.utc)
                + timedelta(hours=8),
                timer_s=usual.minutes * 60,
                elapsed_s=usual.minutes * 60,
                record_hrs=(195 if usual.is_hard else 130,) * 60,
            )
            response = test_client.post(
                "/api/activities/import?filename=lauf.fit",
                content=content,
                headers={"Content-Type": "application/octet-stream"},
            )
            assert response.json()[0]["status"].startswith("imported")
        yield test_client


def save(client: TestClient, plan: str, **more: Any) -> dict[str, Any]:
    body = {"day": "2026-11-30", "kinds": kinds(plan), **more}
    response = client.put("/api/plan", json=body)
    assert response.status_code == 200
    answer: dict[str, Any] = response.json()
    return answer


def shown(plan: dict[str, Any]) -> str:
    return letters(day["kind"] for day in plan["days"])


def test_plan_is_saved_undone_and_reset(client: TestClient) -> None:
    before = client.get("/api/plan").json()
    assert (shown(before), before["is_own"]) == ("rehrrlr", False)

    saved = save(client, "rrehrlr")
    assert saved["rejected"] is None
    assert (shown(saved["plan"]), saved["plan"]["is_own"]) == ("rrehrlr", True)
    preview = client.get("/api/today").json()["content"]["preview"]
    assert letters(day["session"]["kind"] for day in preview) == "rehrlr"
    assert [day["is_own"] for day in preview] == [True, True, True, False, False, False]

    assert save(client, "rehrrlr")["plan"] == before
    moved = save(client, "rrehrlr")["plan"]
    assert client.delete("/api/plan").json() == before
    coach = [day["coach_kind"] for day in moved["days"]]
    assert save(client, "rrehrlr", coach_kinds=coach)["plan"] == moved


def test_impossible_plan_is_not_saved(client: TestClient) -> None:
    before = client.get("/api/plan").json()

    answer = save(client, "rerrhlr", target="2026-12-04")

    assert "am Freitag" in answer["rejected"]["reason"]
    assert letters(answer["solution"]["kinds"]) == "rerrhrl"
    assert answer["plan"] == client.get("/api/plan").json() == before


def test_planned_today_replaces_an_earlier_reaction(client: TestClient) -> None:
    save(client, "ererrlr")
    client.put("/api/today/reaction", json={"day": "2026-11-30", "reaction": "unwell"})
    assert client.get("/api/today").json()["content"]["recommendation"]["rule"] == "unwell"

    save(client, "errhrlr")

    content = client.get("/api/today").json()["content"]
    assert (content["reaction"], content["recommendation"]["rule"]) == (None, "planned")


def test_other_day_is_refused(client: TestClient) -> None:
    body = {"day": "2026-11-29", "kinds": kinds("rrehrlr")}

    assert client.put("/api/plan", json=body).status_code == 409
