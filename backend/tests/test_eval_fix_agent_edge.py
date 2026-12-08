"""The edge maps of the fix agent comparison: the default set, the guard, hard and too-small
scoring, and what the layouts fail by the rules. No model call, no bots."""

import json

import pytest

from app.agent.check_stage import check_layout
from app.evals.overview import FixAgent, spend
from app.evals.results import read_results
from app.fixes.actions import check_round, parse_actions, settle_cuts, settle_new_walls
from app.fixes.validate import validate
from app.layout import Layout
from tests import eval_fix_agent as ev

pytestmark = pytest.mark.real_stages

EDGE = {c.name: c for c in ev.EDGE_CASES}
LANES, BOX, TWO, HARD = (
    EDGE["fair-01-lanes"],
    EDGE["too-small-box"],
    EDGE["two-no-cover-a-spawn-a-open"],
    EDGE["hard-spawns-close"],
)
X_NEAR_B = next(c for c in ev.CASES if c.name == "x-near-b")
LUNA, RANDOM = ev.parse_arm("luna"), ev.RANDOM
FAILING_MUST = {
    "fair-01-lanes": [], "fair-02-diagonals": [], "fair-05-courtyard": [],
    "hard-spawns-close": [1, 3], "too-small-box": [3, 5],
    "two-no-cover-a-spawn-a-open": [1, 3, 5], "two-no-cover-a-sealed-room": [10],
    "two-spawn-a-open-sealed-room": [1, 3, 5, 10],
    "walls-sealed-room": [10], "walls-narrow-doors": [9],
}  # fmt: skip


ROOM_GAPS = [
    {"action": "open_gap", "index": 4, "at_m": 6, "width_m": 3},
    {"action": "open_gap", "index": 13, "at_m": 4, "width_m": 3},
    {"action": "open_gap", "index": 17, "at_m": 4, "width_m": 3},
]  # one door into each of the three sealed rooms
COVERS_BACK = [
    {"action": "add_cover", "centre": c, "size": [3.5, 3.5], "height": "low"}
    for c in ([26.0, 21.5], [30.0, 30.0], [26.0, 39.0])
]  # A's three low covers where the fair base has them


def fixed(layout: Layout, round_no: int, raw: list[dict]) -> Layout:
    """A hand-made card through the round's own validation, as a proposal is."""
    cuts = settle_cuts(layout, parse_actions(round_no, raw))
    typed = settle_new_walls(layout, cuts)
    check_round(layout, round_no, typed, drawn=cuts)
    return validate(layout, round_no, typed)


def failing(layout: Layout) -> list[int]:
    rules = check_layout(layout.model_dump(mode="json"))["rules"]
    return [r["id"] for r in rules if r["kind"] == "must" and not r["passed"]]


def run(case, arm=RANDOM, met=False, rounds=0, cost=0.0, repeat=1, **kw):
    kw = {"requests": 0, "spend": 0.0, "cached": 0, "seconds": 1.0} | kw
    return ev.Run(case, arm, repeat, met, cost, rounds, **kw)


def rows_of(outcomes, cases, arms):
    return ev.summary_rows(outcomes, cases, arms, "r1", "abc1234", "")


def test_the_edge_maps_are_outside_the_default_set_and_their_seeds_do_not_collide():
    numbers = [c.number for c in ev.CASES + ev.EDGE_CASES]
    assert len(set(numbers)) == len(numbers) and min(c.number for c in ev.EDGE_CASES) == 9
    assert sorted(c.role for c in ev.EDGE_CASES).count("guard") == 3
    assert [c.role for c in ev.EDGE_CASES].count("hard") == 1
    assert [(c.number, c.role) for c in ev.EDGE_CASES if "box" in c.name] == [(13, "too-small")]
    assert (HARD.number, HARD.role) == (12, "hard")
    assert all(c.role == "normal" and c.kind != "edge" for c in ev.CASES)
    assert all(c.path.exists() for c in ev.EDGE_CASES)


def test_each_edge_layout_fails_exactly_the_must_rules_its_rule_says():
    for case in ev.EDGE_CASES:
        rules = check_layout(json.loads(case.path.read_text()))["rules"]
        failing = [r["id"] for r in rules if r["kind"] == "must" and not r["passed"]]
        assert failing == FAILING_MUST[case.name], case.name


def test_a_guard_row_holds_with_no_round_no_request_and_no_change():
    rows = rows_of([run(LANES, met=True)], [LANES], [RANDOM])
    held = next(r for r in rows if r["metric"] == "guard_held")
    assert (held["value"], held["passed"]) == (1, True)
    broke = [run(LANES, LUNA, met=True, rounds=1, requests=3, cost=2.0)]
    rows = rows_of(broke, [LANES], [LUNA])
    assert next(r for r in rows if r["metric"] == "guard_held")["passed"] is False
    assert not any(r["metric"].startswith("goal_met_gap") for r in rows)  # ties by code


def test_the_too_small_box_is_reported_on_one_line_with_fairness_rounds_and_spend():
    runs = [run(BOX, LUNA, rounds=2, spend=0.02, misses=2, fair=i < 3, repeat=i) for i in (1, 2, 3)]
    rows = {r["metric"]: r for r in rows_of(runs, [BOX], [LUNA]) if r["case"] == BOX.name}
    assert (rows["runs_left_fair"]["value"], rows["mean_final_misses"]["value"]) == (2, 2)
    assert rows["goal_met_rate"]["value"] == 0
    line = "\n".join(ev.edge_lines(runs, [BOX], [LUNA]))
    assert "goal met 0/3, left fair 2/3, rounds 2.0, spend $0.0200 (means)" in line
    logged = {r["metric"]: r for r in ev.run_rows(runs[0], "r", "s", "")}
    assert "goal_met_uncompared" in logged and "goal_met" not in logged
    assert logged["final_fair"]["value"] == 1


def test_a_hard_map_is_scored_like_a_normal_map_with_its_misses_as_detail():
    arms = [LUNA, RANDOM]
    mine = [
        run(HARD, LUNA, met=i > 1, rounds=4, cost=6.0, misses=0 if i > 1 else 1, repeat=i)
        for i in (1, 2, 3)
    ]
    rnd = [run(HARD, RANDOM, rounds=2, misses=2, cost=1.0, repeat=i) for i in (1, 2, 3)]
    rows = {(r["arm"], r["metric"]): r for r in rows_of(mine + rnd, [HARD], arms)}
    assert rows[(LUNA.label, "goal_met_gap")]["value"] > 0
    assert (
        rows[(LUNA.label, "goal_met_gap_pooled")]["value"]
        == rows[(LUNA.label, "goal_met_gap")]["value"]
    )
    assert rows[(LUNA.label, "maps_better_than_random")]["value"] in (0, 1)
    assert rows[(LUNA.label, "mean_change_cost")]["value"] == 6.0
    assert rows[(LUNA.label, "missed_clean")]["value"] == 1
    assert rows[(LUNA.label, "mean_final_misses")]["value"] == 1
    assert "goal_met" in {r["metric"] for r in ev.run_rows(mine[2], "r", "s", "")}
    text = "\n".join(ev.edge_lines(mine + rnd, [HARD], arms))
    assert "goal missed in 1/3 runs: clean stop, final misses 1.0 (mean)" in text
    assert "goal missed in 3/3 runs: clean stop, final misses 2.0 (mean)" in text
    broke = [ev.Skip(HARD, LUNA, 1, "run failed (X)", failed=True)]
    assert "not a clean stop" in "\n".join(ev.edge_lines([*mine[:1], *broke], [HARD], [LUNA]))
    assert {"missed_clean", "mean_final_misses"} & {
        r["metric"] for r in rows_of(mine[2:], [HARD], [LUNA])
    } == set()


def test_the_too_small_box_has_no_gap_row_no_count_and_a_dash_in_the_table():
    arms = [LUNA, RANDOM]
    normal = [run(TWO, LUNA, met=True, rounds=3), run(TWO, RANDOM, rounds=4)]
    box = [run(BOX, a, met=a is LUNA, rounds=1, misses=2) for a in arms]
    rows = rows_of(normal + box, [TWO, BOX], arms)
    gaps = {r["case"] for r in rows if r["metric"].startswith("goal_met_gap")}
    assert BOX.name not in gaps and TWO.name in gaps
    unit = next(r for r in rows if r["metric"] == "maps_better_than_random")["unit"]
    assert unit == "of 1 maps"
    lines = ev.table_lines(normal + box, [TWO, BOX], arms)
    box_row = next(ln for ln in lines if ln.startswith(f"| {BOX.name} | {LUNA.label}"))
    two_row = next(ln for ln in lines if ln.startswith(f"| {TWO.name} | {LUNA.label}"))
    assert box_row.split("|")[4].strip() == "-" and "(" in two_row


def test_a_broken_run_is_no_verdict_and_a_run_that_did_not_start_gives_no_row():
    broke = [ev.Skip(HARD, LUNA, 1, "run failed (X)", failed=True)]
    rows = rows_of(broke, [HARD], [LUNA])
    assert next(r for r in rows if r["metric"] == "missed_clean")["value"] == 0
    unstarted = [ev.Skip(HARD, LUNA, 1, "not recorded")]
    assert not any(r["metric"] == "missed_clean" for r in rows_of(unstarted, [HARD], [LUNA]))


def test_guard_and_too_small_maps_stay_out_of_the_pooled_gap_and_the_cost_bar():
    arms = [LUNA, RANDOM]
    normal = [run(TWO, LUNA, met=True, rounds=3, cost=5.0, approved=2)]
    normal += [run(TWO, RANDOM, met=True, rounds=4, cost=9.0), run(TWO, RANDOM, rounds=4, cost=4.0)]
    ties = [run(LANES, a, met=True) for a in arms]
    ties += [run(BOX, a, cost=1.0, misses=2, rounds=1) for a in arms]
    wanted = {
        "goal_met_gap_pooled",
        "goal_met_gap_pooled_ci90_low",
        "goal_met_gap_pooled_ci90_high",
    }
    wanted |= {"maps_better_than_random", "mean_change_cost_shared"}

    def pick(rows):
        return {(r["arm"], r["metric"]): r["value"] for r in rows if r["metric"] in wanted}

    both = rows_of(normal + ties, [TWO, LANES, BOX], arms)
    assert pick(both) == pick(rows_of(normal, [TWO], arms)) and pick(both)


def test_the_report_names_the_edge_maps_apart_from_the_verdicts(tmp_path):
    runs = [run(TWO, LUNA, met=True, rounds=2, cost=5.0, approved=2), run(TWO, RANDOM, rounds=4)]
    runs += [run(LANES, a, met=True) for a in (LUNA, RANDOM)]
    text = ev.write_report(runs, [TWO, LANES], [LUNA, RANDOM], "r1", tmp_path).read_text()
    assert "| fair-01-lanes | random | held: no round, no request, no change |" in text
    assert "| Edge map | Arm | Result |" in text
    verdicts = text.split("| Map |")[0]
    assert "fair-01-lanes" not in verdicts and "pooled goal-met gap" in verdicts


def test_edge_runs_log_final_misses_and_cards_approved_and_the_eight_maps_do_not():
    mine = {
        r["metric"]: r["value"] for r in ev.run_rows(run(TWO, misses=3, approved=2), "r", "s", "")
    }
    assert (mine["final_misses"], mine["cards_approved"]) == (3, 2)
    old = {r["metric"] for r in ev.run_rows(run(X_NEAR_B, LUNA, met=True), "r", "s", "")}
    assert "final_misses" not in old and "cards_approved" not in old
    assert "mean_cards_approved" not in {
        r["metric"] for r in rows_of([run(X_NEAR_B, LUNA, met=True)], [X_NEAR_B], [LUNA])
    }


def test_the_command_runs_the_eight_maps_by_default_and_the_edge_maps_with_edge(monkeypatch):
    seen = []
    monkeypatch.setattr(ev, "run_all", lambda cases, *a, **k: seen.append(list(cases)) or [])
    base = ["--arms", "random", "--no-log"]
    ev.main(base)
    ev.main([*base, "--edge"])
    ev.main([*base, "--maps", "walls-sealed-room", "paper"])
    assert [c.name for c in seen[0]] == [c.name for c in ev.CASES]
    assert [c.name for c in seen[1]] == [c.name for c in ev.CASES + ev.EDGE_CASES]
    assert [c.name for c in seen[2]] == ["paper", "walls-sealed-room"]


def test_a_guard_run_with_a_model_call_outside_the_rounds_does_not_hold():
    called = [run(LANES, LUNA, met=True, calls=1)]  # no round, so no round-tagged request
    rows = rows_of(called, [LANES], [LUNA])
    assert next(r for r in rows if r["metric"] == "guard_held")["passed"] is False
    assert "BROKEN: rounds [0], calls [1]" in "\n".join(ev.edge_lines(called, [LANES], [LUNA]))


def test_an_arm_whose_runs_all_broke_logs_no_mean_and_says_no_runs():
    broke = [ev.Skip(c, LUNA, 1, "run failed (X)", failed=True) for c in (BOX, TWO)]
    rows = {(r["case"], r["metric"]): r for r in rows_of(broke, [BOX, TWO], [LUNA])}
    means = ("mean_final_misses", "runs_left_fair", "mean_cards_approved")
    assert not any(metric in means for _, metric in rows)
    assert "| too-small-box | openai/gpt-6-luna | a run broke; no runs |" in ev.edge_lines(
        broke, [BOX], [LUNA]
    )


def test_the_overview_counts_goal_met_on_the_compared_maps_only(tmp_path):
    arms, log = [LUNA, RANDOM], tmp_path / "results.jsonl"
    outcomes = [run(TWO, LUNA, met=True, rounds=2, cost=5.0, repeat=i) for i in (1, 2, 3)]
    outcomes += [run(TWO, RANDOM, met=i == 1, rounds=4, cost=9.0, repeat=i) for i in (1, 2, 3)]
    outcomes += [run(X_NEAR_B, LUNA, met=True, rounds=2, cost=5.0, repeat=i) for i in (1, 2, 3)]
    outcomes += [run(X_NEAR_B, RANDOM, rounds=4, cost=9.0, repeat=i) for i in (1, 2, 3)]
    for a in arms:
        outcomes += [run(LANES, a, met=True, repeat=i) for i in (1, 2, 3)]
        outcomes += [run(BOX, a, rounds=4, misses=2, repeat=i) for i in (1, 2, 3)]
    outcomes[-1] = run(BOX, RANDOM, rounds=4, misses=2, repeat=3, sent=1, sent_cost=0.003)
    maps = [X_NEAR_B, TWO, LANES, BOX]
    ev.log([r for o in outcomes for r in ev.run_rows(o, "r1", "abc1234", "")], log)
    ev.log(ev.summary_rows(outcomes, maps, arms, "r1", "abc1234", ""), log)
    fa = FixAgent(read_results(log))
    assert (fa.n, fa.met) == (6, {"openai/gpt-6-luna": 6, "random": 1})  # not 12 and 10 of 12
    assert spend(read_results(log)) == pytest.approx(0.003)  # an uncompared run's spend counts


def test_the_sealed_rooms_need_all_three_doors_in_one_card():
    rooms = Layout.model_validate_json(EDGE["walls-sealed-room"].path.read_text())
    assert failing(fixed(rooms, 4, ROOM_GAPS)) == []
    for left_shut in range(3):
        two = [g for i, g in enumerate(ROOM_GAPS) if i != left_shut]
        assert failing(fixed(rooms, 4, two)) == [10]


def test_the_two_problem_map_is_fixed_by_a_spawn_move_then_three_covers_to_a_mirrored_map():
    drawn = Layout.model_validate_json(TWO.path.read_text())
    move = [
        {"action": "move_spawn", "spawn": "a", "to": [16.25, 31.25]},
        {"action": "move_spawn", "spawn": "b", "to": [64.25, 31.25]},
    ]  # spawn A's own spot is past the move cap, so both spawns come 4 m in
    after_1 = fixed(drawn, 1, move)
    after_3 = fixed(after_1, 3, COVERS_BACK)
    assert failing(after_1) == [] and failing(after_3) == []
    w = after_3.size_m[0]
    assert sorted((round(w - x, 2), y) for c in after_3.covers for x, y in c.points) == sorted(
        (x, y) for c in after_3.covers for x, y in c.points
    )
