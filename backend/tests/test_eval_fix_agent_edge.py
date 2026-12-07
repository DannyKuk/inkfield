"""The edge maps of the fix agent comparison: the default set, the guard and unfixable scoring,
and what the layouts fail by the rules. No model call, no bots."""

import json

import pytest

from app.agent.check_stage import check_layout
from tests import eval_fix_agent as ev

pytestmark = pytest.mark.real_stages

EDGE = {c.name: c for c in ev.EDGE_CASES}
LANES, BOX, TWO = (
    EDGE["fair-01-lanes"],
    EDGE["unfixable-small-box"],
    EDGE["two-no-cover-a-spawn-a-open"],
)
X_NEAR_B = next(c for c in ev.CASES if c.name == "x-near-b")
LUNA, RANDOM = ev.parse_arm("luna"), ev.RANDOM
FAILING_MUST = {
    "fair-01-lanes": [], "fair-02-diagonals": [], "fair-05-courtyard": [],
    "unfixable-spawns-close": [1, 3], "unfixable-small-box": [3, 5],
    "two-no-cover-a-spawn-a-open": [1, 3, 5], "two-no-cover-a-sealed-room": [10],
    "two-spawn-a-open-sealed-room": [1, 3, 5, 10],
    "walls-sealed-room": [10], "walls-narrow-doors": [9],
}  # fmt: skip


def run(
    case, arm=RANDOM, met=False, rounds=0, cost=0.0, misses=0, approved=0, requests=0, repeat=1
):
    return ev.Run(
        case, arm, repeat, met, cost, rounds, requests, 0.0, 0, 1.0,
        misses=misses, approved=approved,
    )  # fmt: skip


def rows_of(outcomes, cases, arms):
    return ev.summary_rows(outcomes, cases, arms, "r1", "abc1234", "")


def test_the_edge_maps_are_outside_the_default_set_and_their_seeds_do_not_collide():
    numbers = [c.number for c in ev.CASES + ev.EDGE_CASES]
    assert len(set(numbers)) == len(numbers) and min(c.number for c in ev.EDGE_CASES) == 9
    assert sorted(c.role for c in ev.EDGE_CASES).count("guard") == 3
    assert sorted(c.role for c in ev.EDGE_CASES).count("unfixable") == 2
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


def test_an_unfixable_map_holds_when_no_run_misses_clean_and_is_flagged_when_one_meets_it():
    held = [run(BOX, LUNA, rounds=2, cost=3.0, misses=2, repeat=i) for i in (1, 2)]
    rows = {r["metric"]: r for r in rows_of(held, [BOX], [LUNA]) if r["case"] == BOX.name}
    assert rows["unfixable_held"]["passed"] is True
    assert (rows["mean_final_misses"]["value"], rows["mean_change_cost_all"]["value"]) == (2, 3.0)
    assert "held: goal missed in 2/2 runs" in "\n".join(ev.edge_lines(held, [BOX], [LUNA]))
    flagged = [*held, run(BOX, LUNA, met=True, rounds=3, cost=8.0, repeat=3)]
    rows = rows_of(flagged, [BOX], [LUNA])
    assert next(r for r in rows if r["metric"] == "unfixable_held")["passed"] is False
    text = "\n".join(ev.edge_lines(flagged, [BOX], [LUNA]))
    assert "FLAGGED: goal met in 1/3 runs" in text and "moves to the normal set" in text


def test_a_broken_run_does_not_hold_and_a_run_that_did_not_start_gives_no_verdict():
    broke = [ev.Skip(BOX, LUNA, 1, "run failed (X)", failed=True)]
    rows = rows_of(broke, [BOX], [LUNA])
    assert next(r for r in rows if r["metric"] == "unfixable_held")["passed"] is False
    unstarted = [ev.Skip(BOX, LUNA, 1, "not recorded")]
    assert not any(r["metric"] == "unfixable_held" for r in rows_of(unstarted, [BOX], [LUNA]))


def test_guard_and_unfixable_maps_stay_out_of_the_pooled_gap_and_the_cost_bar():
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
