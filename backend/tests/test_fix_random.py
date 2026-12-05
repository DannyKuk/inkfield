"""The random proposer: draws by the rule, same seed same draws, valid, in the fix round at $0."""

from collections import Counter
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from app.agent.fix_contract import fix_round_ask
from app.bots import run
from app.fixes import rank as rank_module
from app.fixes.actions import MAX_ACTIONS, ROUND_KINDS, ActionRefused
from app.fixes.answer import PROPOSALS, RoundLimits
from app.fixes.random_proposer import EMPTY_SLOT, _Dice, _Drawer, call_seed, draw_call
from app.fixes.round import run_fix_round
from app.fixes.snap import ROUND_RULE_RUNS
from app.fixes.validate import validate
from app.layout import Layout
from app.rules.base import check
from app.settings import Settings

FIXTURES = Path(__file__).parent / "fixtures"
PAPER = Layout.model_validate_json((FIXTURES / "paper-sketch.layout.json").read_text())
PAPER_RULES = check(PAPER)
PAPER_CHECK = {"passed": False, "rules": [r.to_dict() for r in PAPER_RULES]}
ALL_ROUNDS = (1, 2, 3, 4)


def draw(round_no: int, seed: int = 7, **kw: Any):
    kw = {"before_results": PAPER_RULES} | kw
    return draw_call(PAPER, round_no, seed=seed, **kw)


def spread(round_no: int, seed: int):
    """A draw whose rules check is skipped: for tests of what is drawn over many seeds."""
    return draw(round_no, seed=seed, checker=lambda *args: [], rule_runs=10**6)


def shape(drawn) -> list[list[dict]]:
    return [[a.model_dump(mode="json") for a in p.actions] for p in drawn.proposals]


@pytest.mark.parametrize("round_no", ALL_ROUNDS)
def test_a_call_draws_three_valid_proposals_of_the_rounds_kinds(round_no):
    drawn = draw(round_no)
    assert len(drawn.proposals) == PROPOSALS and drawn.empty_slots == 0 and drawn.refusals == []
    assert drawn.cost_usd == 0 and drawn.model_calls == 0 and drawn.tool_calls == 0
    for p in drawn.proposals:
        assert 1 <= len(p.actions) <= MAX_ACTIONS
        assert {a.action for a in p.actions} <= set(ROUND_KINDS[round_no])
        after = validate(PAPER, round_no, p.actions, PAPER_RULES)  # the whole validation, no snap
        assert after != PAPER
    layouts = {
        validate(PAPER, round_no, p.actions, PAPER_RULES).model_dump_json() for p in drawn.proposals
    }
    assert len(layouts) == PROPOSALS  # never the same layout twice in a call


@pytest.mark.parametrize("round_no", ALL_ROUNDS)
def test_the_same_seed_draws_the_same_proposals_and_another_seed_others(round_no):
    first, again = draw(round_no, seed=11), draw(round_no, seed=11)
    assert shape(first) == shape(again)
    assert (first.draws, first.refused_draws) == (again.draws, again.refused_draws)
    assert shape(draw(round_no, seed=12)) != shape(first)


def test_a_calls_seed_follows_the_evals_formula():
    case, repeat = 3, 2
    base = 10_000 * case + 1_000 * repeat
    assert call_seed(base, 4, 1) == 10_000 * case + 1_000 * repeat + 100 * 4 + 10 * 1


def test_round_1_moves_one_spawn_or_both_one_each_and_round_2_always_one_action():
    sizes = {1: set(), 2: set()}
    for seed in range(40):
        for round_no in (1, 2):
            for p in spread(round_no, seed).proposals:
                sizes[round_no].add(len(p.actions))
                if round_no == 1:
                    assert sorted(a.spawn for a in p.actions) in (["a"], ["b"], ["a", "b"])
    assert sizes == {1: {1, 2}, 2: {1}}


def test_actions_per_proposal_follow_3_2_1_capped_to_the_rounds_most():
    counts = {r: Counter() for r in ALL_ROUNDS}
    for round_no in ALL_ROUNDS:
        drawer = _Drawer(PAPER, round_no, RoundLimits(), _Dice(round_no))
        counts[round_no].update(drawer.count() for _ in range(6000))
    for round_no in (3, 4):
        c = counts[round_no]
        assert set(c) == {1, 2, 3}
        for n, share in ((1, 3 / 6), (2, 2 / 6), (3, 1 / 6)):
            assert abs(c[n] / 6000 - share) < 0.03, (round_no, dict(c))
    assert set(counts[1]) == {1, 2} and abs(counts[1][1] / 6000 - 0.5) < 0.03
    assert set(counts[2]) == {1}


def test_moves_stay_within_the_cap_and_above_the_floor():
    cap = RoundLimits().move_cap_fraction * max(PAPER.size_m)
    for seed in range(30):
        for p in spread(1, seed).proposals:
            for a in p.actions:
                x, y = getattr(PAPER.markers, f"spawn_{a.spawn}")
                d = ((a.to[0] - x) ** 2 + (a.to[1] - y) ** 2) ** 0.5
                assert 0.49 <= d <= cap + 1e-6


def test_lengths_are_small_first():
    lengths = []
    for seed in range(60):
        for p in spread(2, seed).proposals:
            x, y = PAPER.markers.objective
            lengths += [((a.to[0] - x) ** 2 + (a.to[1] - y) ** 2) ** 0.5 for a in p.actions]
    lengths.sort()
    assert lengths[len(lengths) // 2] < 5  # log-uniform: the median of a 16 m cap is about 2.8 m


def test_round_3_covers_and_round_4_walls_are_all_drawn_with_a_floor_for_cuts():
    seen: set[str] = set()
    for seed in range(40):
        for round_no in (3, 4):
            for p in spread(round_no, seed).proposals:
                seen |= {a.action for a in p.actions}
    assert {"add_cover", "move_cover", "resize_cover", "set_cover_height"} <= seen
    assert {"add_wall", "shorten_wall", "open_gap", "remove_cover", "remove_wall"} <= seen


def test_a_cover_height_is_always_the_other_one():
    for seed in range(40):
        for p in spread(3, seed).proposals:
            for a in p.actions:
                if a.action == "set_cover_height":
                    assert a.height != PAPER.covers[a.index].height


def test_a_layout_the_round_already_played_is_redrawn():
    first = draw(3, seed=5)
    played = {validate(PAPER, 3, p.actions, PAPER_RULES).model_dump_json() for p in first.proposals}
    second = draw(3, seed=5, played=played)
    assert not {a for a in shape(first) if a in shape(second)}
    assert len(second.proposals) == PROPOSALS and second.refused_draws["played"] >= PROPOSALS


def test_no_rules_run_left_gives_empty_slots_recorded_as_refusals():
    drawn = draw(1, rule_runs=0)
    assert drawn.proposals == [] and drawn.empty_slots == PROPOSALS
    assert drawn.refusals == [f"slot {n}: {EMPTY_SLOT}" for n in (1, 2, 3)]


def test_the_rules_runs_are_shared_by_the_slots_and_counted_including_accepted_draws():
    drawn = draw(1, rule_runs=2)
    assert drawn.rule_runs == 2 and drawn.empty_slots == PROPOSALS - len(drawn.proposals) >= 1


def test_a_refusing_check_spends_the_whole_budget_and_leaves_every_slot_empty():
    def refuse(before, after, results):
        raise ActionRefused("no", "breaks_rule")

    drawn = draw(1, checker=refuse)
    assert drawn.rule_runs == ROUND_RULE_RUNS and drawn.empty_slots == PROPOSALS
    assert drawn.refused_draws["breaks_rule"] == ROUND_RULE_RUNS


def test_a_slot_stops_at_its_spot_checks():
    drawn = draw(1, spot_checks=1, rule_runs=100, checker=lambda *a: [])
    assert drawn.draws == PROPOSALS and len(drawn.proposals) <= PROPOSALS


def test_a_slot_stops_at_50_draws_by_default(monkeypatch):
    def refuse(*args):
        raise ActionRefused("no", "outside")

    monkeypatch.setattr("app.fixes.random_proposer.check_spots", refuse)
    drawn = draw(1)
    assert drawn.draws == PROPOSALS * 50 and drawn.rule_runs == 0
    assert drawn.proposals == [] and drawn.empty_slots == PROPOSALS


# --- In the fix round ------------------------------------------------------------------------

ROUNDS = 12  # bot rounds per side; the bots are faked


@pytest.fixture(scope="module")
def base():
    return run(PAPER, rounds=10, seed=0, workers=1)


@pytest.fixture
def current(base) -> dict[str, Any]:
    half = {"a_win_rate": 0.6}
    report = replace(
        base, normal=replace(base.normal, **half), swapped=replace(base.swapped, **half)
    )
    report = replace(report, spawn_a_win_rate=0.6).to_dict()
    return {**report, "fair": False, "batches": [], "layout_version": 1}


@pytest.fixture
def bots(base, monkeypatch):
    """Fake bots that play every layout at a fixed score; a snap or a model call fails the test."""
    plays: list[Layout] = []

    def play(layout_json, rounds, seed, failing=None):
        plays.append(Layout.model_validate_json(layout_json))
        half = {"a_win_rate": 0.6}
        return 5, replace(
            base,
            normal=replace(base.normal, **half),
            swapped=replace(base.swapped, **half),
            spawn_a_win_rate=0.6,
        )

    def no_snap(*args, **kw):
        raise AssertionError("the snap must never run for a drawn proposal")

    monkeypatch.setattr(rank_module, "_play", play)
    monkeypatch.setattr(rank_module, "snap", no_snap)
    return plays


def no_model(ledger):
    raise AssertionError("a random round never asks a model")


def random_round(tmp_path, current, round_no, **kw):
    cfg = Settings(_env_file=None, data_dir=tmp_path / "data")  # no key: a model could not run
    return run_fix_round(
        "run-random",
        round_no,
        PAPER.model_dump(mode="json"),
        PAPER_CHECK,
        current,
        settings=cfg,
        llm_for=no_model,
        rounds_per_side=ROUNDS,
        workers=1,
        draw_seed=10_000 + 1_000 + 0,
        **kw,
    )


@pytest.mark.parametrize("round_no", ALL_ROUNDS)
def test_a_random_round_plays_every_draw_with_no_model_and_no_refusal(
    tmp_path, current, bots, round_no
):
    out = random_round(tmp_path, current, round_no)
    drawn = out.calls[0]
    assert out.cost_usd == 0 and all(c.model_calls == 0 for c in out.calls)
    assert drawn.proposals and out.stopped is None
    assert out.refusals == []  # what the round's own validation refused: nothing
    fix_round_ask(round_no, out.found())  # 1-3 cards, or a problem and none
    played = {lay.model_dump_json() for lay in bots}
    for p in drawn.proposals:
        assert validate(PAPER, round_no, p.actions, PAPER_RULES).model_dump_json() in played
    assert not out.goal_met and len(out.calls) == 2  # call 2 runs when call 1's play fell short
    first, again = (shape_of(c) for c in out.calls)
    assert not [p for p in first if p in again]  # fresh draws, none already played


def shape_of(call) -> list[list[dict]]:
    return [[a.model_dump(mode="json") for a in p.actions] for p in call.proposals]


def test_a_random_round_run_twice_gives_the_same_proposals(tmp_path, current, bots):
    one = random_round(tmp_path, current, 3)
    two = random_round(tmp_path, current, 3)
    assert [shape_of(c) for c in one.calls] == [shape_of(c) for c in two.calls]


def test_a_round_with_no_valid_draw_is_no_safe_change_not_failed(
    tmp_path, current, bots, monkeypatch
):
    monkeypatch.setattr(
        "app.fixes.round.draw_call", lambda *a, **kw: draw_call(*a, **kw, rule_runs=0)
    )
    out = random_round(tmp_path, current, 2)
    assert out.options == [] and out.problem == "no_safe_change"
    assert all(EMPTY_SLOT in r for r in out.refusals) and len(out.refusals) == 2 * PROPOSALS
