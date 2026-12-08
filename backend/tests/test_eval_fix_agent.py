"""The fix agent comparison on a small recorded fixture: x-near-b on Luna's recordings (replay,
$0) and the random arm, the skips, the bootstrap and the log rows. No model call."""

import shutil
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from app.agent import fix_stage
from app.agent.runs import RUNS_DB, RunStatus
from app.evals import fix_stats
from app.evals.fix_stats import bootstrap_gap, mean_cost, pooled_gap, shared_cost
from app.evals.results import read_results
from app.llm.cost import Call, CallStore
from app.llm.recording import Cassette, record_missing_transport
from tests import eval_fix_agent as ev
from tests.bot_games import PATH as RECORDED_GAMES
from tests.fix_runs import FIXTURES, FixRun, Step
from tests.test_fix_answer import PAPER, answer, proposal, spawn_move

pytestmark = pytest.mark.real_stages  # the rules engine and the bots, not the stubs

X_NEAR_B = next(c for c in ev.CASES if c.name == "x-near-b")
LUNA, HAIKU = ev.parse_arm("luna"), ev.parse_arm("haiku")
RECORDED = FIXTURES / "recorded"  # the three recorded Luna runs


def run_all(cases, arms, repeats=1, recordings=lambda _: RECORDED, **kw):
    return ev.run_all(
        cases, arms, repeats, recordings=recordings, games=RECORDED_GAMES, say=lambda _: None, **kw
    )


def test_a_recorded_luna_run_replays_at_no_cost_with_the_recorded_numbers():
    (done,) = run_all([X_NEAR_B], [LUNA])
    assert isinstance(done, ev.Run) and not done.live
    assert (done.goal_met, done.rounds, done.requests) == (True, 2, 12)
    assert done.spend == pytest.approx(0.007917, abs=1e-6)  # the recorded ledger, nothing sent
    assert done.change_cost == pytest.approx(6.01) and done.cached > 0


def test_a_request_without_a_recording_is_a_skip_not_a_failed_goal():
    outcomes = run_all(
        [X_NEAR_B], [HAIKU, LUNA], repeats=2, recordings=ev.recordings_in(Path("/none"))
    )
    assert all(
        isinstance(o, ev.Skip) and o.why == "not recorded" and not o.failed for o in outcomes
    )
    assert len(outcomes) == 4


def test_a_hand_drawn_map_without_a_photo_is_skipped_and_one_with_a_photo_is_not(
    tmp_path, monkeypatch
):
    hand = next(c for c in ev.CASES if c.kind == "hand-drawn")
    monkeypatch.setattr(ev, "PHOTOS", tmp_path)
    (skipped,) = run_all([hand], [ev.RANDOM])
    assert isinstance(skipped, ev.Skip) and skipped.why.startswith("no photo")
    (tmp_path / f"{hand.name}-paper.png").write_bytes(b"x")
    assert hand.photo is not None


def test_every_hand_drawn_map_has_its_photo_in_the_repo():
    assert [c.name for c in ev.CASES if c.kind == "hand-drawn" and c.photo is None] == []


@pytest.mark.filterwarnings("ignore:bot games played for real")
def test_the_random_arm_runs_with_no_request_and_no_spend(monkeypatch):
    monkeypatch.setattr(fix_stage, "BOT_ROUNDS_PER_SIDE", 40)  # the draws are tested, not the bots
    (done,) = run_all([X_NEAR_B], [ev.RANDOM])
    assert isinstance(done, ev.Run)
    assert (done.requests, done.spend, done.cached) == (0, 0, 0) and 1 <= done.rounds <= 4


def test_arms_are_chosen_by_provider_and_model():
    assert ev.parse_arm("random") == ev.RANDOM and ev.RANDOM.label == "random"
    assert (LUNA.provider, LUNA.model) == ("openrouter", "openai/gpt-6-luna")
    assert (HAIKU.provider, HAIKU.model) == ("anthropic", "claude-haiku-5-5")
    local = ev.parse_arm("lmstudio:gemma:4b")  # a model id may hold a colon
    assert (local.provider, local.model) == ("lmstudio", "gemma:4b")
    for bad in ("claude-cli:haiku", "local", "openrouter:", "nope:x"):
        with pytest.raises(ValueError):
            ev.parse_arm(bad)


def test_a_local_arm_can_name_its_reasoning_effort_and_sends_it_in_the_settings(tmp_path):
    low = ev.parse_arm("lmstudio:qwen/qwen4-35b-a3b@low")
    assert (low.provider, low.model, low.effort) == ("lmstudio", "qwen/qwen4-35b-a3b", "low")
    assert low.label == "qwen/qwen4-35b-a3b@low"
    assert ev.parse_arm("lmstudio:qwen/qwen4-35b-a3b").label == "qwen/qwen4-35b-a3b"
    for bad in ("lmstudio:m@loud", "openrouter:m@low", "luna@low"):
        with pytest.raises(ValueError):
            ev.parse_arm(bad)
    cfg = ev.settings_for(low, X_NEAR_B, 1, tmp_path, live=False)
    assert (cfg.llm_provider, cfg.model, cfg.lmstudio_reasoning_effort) == (
        "lmstudio", "qwen/qwen4-35b-a3b", "low"
    )  # fmt: skip
    assert (
        ev.settings_for(LUNA, X_NEAR_B, 1, tmp_path, live=False).lmstudio_reasoning_effort is None
    )


def test_faults_are_counted_from_the_proposers_own_steps_and_logged_for_a_local_run(tmp_path):
    from app.fixes import propose

    real_bind = propose.bind_tools
    faults = ev.Faults()
    with ev.counting_faults(faults):
        bound = propose.bind_tools(_FakeLlm(), [])
        bound.invoke([])
        propose._run_tool({}, {"id": "1", "name": "nope"})
        propose._run_tool({}, {"id": "2", "name": "nope"})
    assert (faults.malformed_tool_calls, faults.tool_errors) == (2, 2)
    assert (faults.tool_turns, faults.answers) == (0, 1)  # a reply with no readable call
    assert propose.bind_tools is real_bind  # put back after the run
    faults.seconds, faults.largest_request = [10.0, 30.0], 9000
    local = ev.parse_arm("lmstudio:m@low")
    run = ev.Run(X_NEAR_B, local, 1, True, 6.0, 2, 12, 0.0, 0, 3.0, sent=2, faults=faults)
    mine = {r["metric"]: r["value"] for r in ev.run_rows(run, "r1", "abc1234", "")}
    assert (mine["malformed_tool_calls"], mine["largest_request_tokens"]) == (2, 9000)
    assert (mine["seconds_per_request_mean"], mine["seconds_per_request_max"]) == (20.0, 30.0)
    assert (mine["tool_turns"], mine["answers"], mine["asked_again"]) == (0, 1, 1)
    replay = ev.Run(X_NEAR_B, local, 1, True, 6.0, 2, 12, 0.0, 0, 3.0, faults=faults)
    assert "seconds_per_request_mean" not in {
        r["metric"] for r in ev.run_rows(replay, "r1", "abc1234", "")
    }


def test_an_answer_is_unreadable_declined_or_has_dropped_proposals_never_two_of_them():
    from app.fixes import propose

    layout = PAPER
    empty, nothing = {"diagnosis": "", "proposals": []}, {"diagnosis": "d"}
    faults = ev.Faults()
    with ev.counting_faults(faults):
        propose.check_answer(1, layout, "not json")  # no JSON object
        propose.check_answer(1, layout, nothing)  # no list of proposals
        propose.check_answer(1, layout, empty)  # readable, no proposal: declined
        propose.check_answer(1, layout, {**empty, "diagnosis": "d"})
        propose.check_answer(1, layout, answer(proposal(spawn_move(), ids=[14])))  # dropped
    assert (faults.unreadable_answers, faults.declined_answers) == (2, 2)
    assert faults.dropped_proposals == 1


def test_proposals_the_rules_refuse_when_played_count_as_dropped_but_not_codes_own_fillers(
    monkeypatch,
):
    from app.fixes import rank

    monkeypatch.setattr(rank.BotRound, "test", lambda self, proposals, *a, **k: ["why", None, "no"])
    faults = ev.Faults()
    with ev.counting_faults(faults):
        assert rank.BotRound.test(object(), [[], [], []]) == ["why", None, "no"]
        assert rank.BotRound.test(object(), [[], [], []], None) == ["why", None, "no"]
        assert rank.BotRound.test(object(), [[], [], []], None, True) == ["why", None, "no"]
        assert rank.BotRound.test(object(), [[], [], []], exact=True) == ["why", None, "no"]
    assert faults.dropped_proposals == 4  # 2 refusals in each of the 2 calls that are the model's


_ROUND_1 = {"action": "move_spawn", "spawn": "a", "to": [5, 5]}
_COVER = {"action": "add_cover", "centre": [5, 5], "size": [2, 2], "height": "low"}
_MANY_POINTS = {"action": "add_cover", "points": [[i, i] for i in range(70)], "height": "low"}
# (round, actions, True when the refusal is of the input shape, False for a limit)
_REFUSALS = [
    (3, [{"action": "resize_cover", "index": 0, "factor": 9}], False),
    (3, [{"action": "resize_cover", "index": 0, "factor": 0.1}], False),
    (4, [{"action": "open_gap", "index": 0, "at_m": 1, "width_m": 100}], False),
    (4, [{"action": "shorten_wall", "index": 0, "end": "a", "by_m": -1}], False),
    (3, [{**_COVER, "size": [30, 1]}], False),  # a new cover's side
    (3, [_MANY_POINTS], False),
    (3, [{"action": "add_cover", "points": [[1, 1], [2, 2]], "height": "low"}], False),
    (4, [{"action": "add_wall", "a": [1, 1], "b": [1, 1.1]}], False),
    (1, [_ROUND_1] * 9, False),  # more actions than a proposal may hold
    (1, [{**_ROUND_1, "to": [10**6, 10**6]}], False),  # outside the map: the rules, not the shape
    (1, [{**_ROUND_1, "spawn": "A"}], True),
    (1, [{"spawn": "a"}], True),  # the answer's shape, but no point
    (1, [{**_ROUND_1, "to": [5]}], True),
    (1, [{**_ROUND_1, "to": [5, 5, 5]}], True),
    (1, [{**_ROUND_1, "x": 1}], True),
    (1, [{"to": [5, 5]}], True),  # no action
    (1, [{"action": "teleport"}], True),
    (3, [_ROUND_1], True),  # an action of another round
    (3, [{"action": "resize_cover", "index": 0, "factor": "2"}], True),
    (3, [{"action": "resize_cover", "index": 0, "factor": float("nan")}], True),
    (3, [{"action": "move_cover", "index": 0}], True),
    (3, [{"action": "set_cover_height", "index": 0, "height": "medium"}], True),
    (3, [{"action": "add_cover", "height": "low"}], True),  # neither points nor a rectangle
    (3, [{**_COVER, "points": [[1, 1], [2, 2], [3, 1]]}], True),  # both
    (1, {"action": "move_spawn"}, True),  # not a list
]


@pytest.mark.parametrize(("round_no", "actions", "input_shape"), _REFUSALS)
def test_a_tool_refusal_is_a_wrong_input_shape_or_a_limit(round_no, actions, input_shape):
    import json

    from app.fixes import propose
    from app.fixes.tools import FixTools

    by_name = {t.name: t for t in FixTools(PAPER, round_no, max_calls=10).tools}
    call = {"id": "1", "name": "rule_check", "args": {"actions": json.dumps(actions)}}
    faults = ev.Faults()
    with ev.counting_faults(faults):
        out = propose._run_tool(by_name, call | {"type": "tool_call"})
    assert out.content.startswith("refused:"), out.content
    assert (faults.tool_input_refusals, faults.tool_limit_refusals) == (
        (1, 0) if input_shape else (0, 1)
    )


def test_a_valid_action_is_no_refusal_and_a_request_that_raised_is_not_a_re_ask():
    import json

    from app.fixes import propose
    from app.fixes.tools import FixTools

    by_name = {t.name: t for t in FixTools(PAPER, 1, max_calls=10).tools}
    call = {"id": "1", "name": "rule_check", "args": {"actions": json.dumps([_ROUND_1])}}
    faults = ev.Faults()
    with ev.counting_faults(faults):
        out = propose._run_tool(by_name, call | {"type": "tool_call"})
    assert not out.content.startswith("refused:") and faults.tool_refusals == 0
    faults.seconds, faults.tool_turns, faults.answers, faults.request_errors = [1.0] * 5, 2, 1, 1
    assert faults.asked_again == 1  # five requests: three replies, one that raised, one re-ask


def test_a_local_arm_logs_the_host_of_the_model_and_the_others_the_harness_machine(monkeypatch):
    seen = []
    monkeypatch.setattr(ev, "run_all", lambda cases, arms, *a, **k: seen.append(arms) or [])
    ev.main(["--arms", "luna", "lmstudio:m@low", "--maps", "x-near-b", "--no-log"])
    local, hosted = seen.pop()[1], LUNA
    assert ev.base_row("r", "abc", local, "c", "")["machine"] == ev.machine()
    ev.main(["--arms", "luna", "lmstudio:m", "--no-log", "--model-host", "user PC, via LM Link"])
    arms = seen.pop()
    assert [ev.base_row("r", "abc", a, "c", "")["machine"] for a in arms] == [
        ev.machine(), "user PC, via LM Link"
    ]  # fmt: skip
    assert hosted.host is None


def test_a_run_whose_requests_all_failed_is_not_a_failed_goal():
    assert ev.Faults(seconds=[0.1] * 4, request_errors=4).all_failed
    assert not ev.Faults(seconds=[0.1] * 4, request_errors=3).all_failed
    assert not ev.Faults().all_failed


class _FakeLlm:
    """A bound model that answers with two tool calls it could not read."""

    def bind_tools(self, tools, **kwargs):
        return self

    def invoke(self, messages):
        from langchain_core.messages import AIMessage

        bad = {"name": "rule_check", "args": "{", "id": "1", "error": "bad json"}
        return AIMessage(content="", invalid_tool_calls=[bad, {**bad, "id": "2"}])


def test_the_proposer_seed_is_10000_per_case_plus_1000_per_repeat():
    assert ev.proposer_seed(X_NEAR_B, 2) == 32_000
    assert [c.number for c in ev.CASES] == list(range(1, len(ev.CASES) + 1))


def test_bootstrap_is_seeded_and_reads_the_gap_against_random():
    sure = bootstrap_gap([True] * 3, [False] * 3, seed=1)
    assert (sure.gap, sure.low, sure.high, sure.better) == (1.0, 1.0, 1.0, True)
    same = bootstrap_gap([True, False, True], [True, False, True], seed=1)
    assert same.gap == 0 and not same.better
    some = bootstrap_gap([True] * 3, [True, False, False], seed=7)
    assert some == bootstrap_gap([True] * 3, [True, False, False], seed=7)  # the same every run
    assert 0 < some.low <= some.gap <= some.high <= 1
    assert bootstrap_gap([], [True], seed=1) is None and fix_stats.SEED == 696


def test_the_pooled_gap_is_over_all_runs_and_resamples_within_each_map():
    arm = {"a": [True] * 3, "b": [True] * 3, "c": [True, True, False]}
    base = {"a": [True] * 3, "b": [False] * 3, "c": [False, False, True]}
    gap = pooled_gap(arm, base, seed=1)
    assert gap.gap == pytest.approx(8 / 9 - 4 / 9) and gap.better  # 8 of 9 against 4 of 9
    assert gap == pooled_gap(arm, base, seed=1) and 0 < gap.low <= gap.gap <= gap.high < 1
    fixed = pooled_gap({"a": [True] * 3, "b": [False] * 3}, {"a": [True] * 3, "b": [False] * 3})
    assert (fixed.gap, fixed.low, fixed.high, fixed.better) == (0, 0, 0, False)
    assert pooled_gap({"a": [True]}, {"b": [False]}) is None and pooled_gap({}, {}) is None


def test_the_pooled_gap_counts_a_map_where_random_already_wins_against_the_arm():
    arm = {"a": [True] * 3, "b": [True] * 3, "c": [True] * 3, "d": [True] * 3}
    base = {"a": [True] * 3, "b": [True] * 3, "c": [True, True, False], "d": [False] * 3}
    assert pooled_gap(arm, base).better  # only d is better on its own; all together it is
    worse = pooled_gap({"a": [False] * 3, "b": [True] * 3}, {"a": [True] * 3, "b": [True] * 3})
    assert worse.gap < 0 and not worse.better


def test_mean_change_cost_is_over_the_runs_that_met_the_goal_only():
    assert mean_cost([5.0, 7.0]) == 6.0 and mean_cost([]) is None
    runs = [
        ev.Run(X_NEAR_B, LUNA, 1, True, 6.0, 2, 12, 0.01, 5, 3.0),
        ev.Run(X_NEAR_B, LUNA, 2, False, 40.0, 4, 20, 0.02, 5, 3.0),
        ev.Run(X_NEAR_B, ev.RANDOM, 1, True, 8.0, 4, 0, 0, 0, 9.0),
    ]
    assert ev.cells(runs)[("x-near-b", "openai/gpt-6-luna")].costs == [6.0]


def test_the_shared_cost_leaves_out_a_map_where_either_side_never_met_the_goal():
    arm = {"both": [4.0, 6.0], "random-never": [1.0], "arm-never": [], "arm-only": [2.0]}
    base = {"both": [8.0, 10.0, 12.0], "random-never": [], "arm-never": [20.0]}
    got = shared_cost(arm, base)
    assert (got.arm, got.base, got.maps) == (5.0, 10.0, ("both",))
    assert (got.arm_runs, got.base_runs, got.passed) == (2, 3, True)
    assert shared_cost({"a": [1.0]}, {"b": [1.0]}) is None and shared_cost({}, {}) is None


def test_the_shared_cost_is_a_mean_of_runs_and_passes_at_a_tie_but_not_above():
    got = shared_cost({"a": [1.0], "b": [9.0, 9.0]}, {"a": [3.0, 3.0], "b": [5.0]})
    assert got.arm == pytest.approx(19 / 3) and got.base == pytest.approx(11 / 3)
    assert not got.passed
    assert shared_cost({"a": [4.0]}, {"a": [4.0]}).passed


def log_of(outcomes, tmp_path):
    path = tmp_path / "results.jsonl"
    rows = [r for o in outcomes for r in ev.run_rows(o, "r1", "abc1234", "")]
    arms = list({o.arm for o in outcomes})
    rows += ev.summary_rows(outcomes, [X_NEAR_B], arms, "r1", "abc1234", "")
    ev.log(rows, path)
    return read_results(path)


def test_every_run_is_logged_with_its_numbers_machine_and_prompt_versions(tmp_path):
    runs = [
        ev.Run(X_NEAR_B, LUNA, 1, True, 6.0, 2, 12, 0.0079, 31820, 3.0),
        ev.Skip(X_NEAR_B, HAIKU, 1, "not recorded"),
        ev.Run(X_NEAR_B, ev.RANDOM, 1, False, 5.5, 4, 0, 0, 0, 70.0),
    ]
    rows = log_of(runs, tmp_path)
    mine = [r for r in rows if r["arm"] == "openai/gpt-6-luna" and r["case"] == "x-near-b#1"]
    assert {r["metric"]: r["value"] for r in mine} == {
        "goal_met": 1, "change_cost": 6.0, "rounds": 2, "requests": 12, "spend_usd": 0.0079,
        "cached_tokens": 31820, "seconds": 3.0,
    }  # fmt: skip
    goal = next(r for r in mine if r["metric"] == "goal_met")
    assert (goal["cost_usd"], goal["cached_tokens"], goal["seconds"]) == (0.0079, 31820, 3.0)
    assert goal["provider"] == "openrouter" and goal["machine"]
    assert set(goal["prompt_versions"]) == set(ev.FIX_PROMPTS)
    skip = next(r for r in rows if r["metric"] == "run_skipped")
    assert skip["arm"] == "claude-haiku-5-5" and "not recorded" in skip["command"]
    random_row = next(r for r in rows if r["arm"] == "random" and r["metric"] == "goal_met")
    assert random_row["provider"] is None and random_row["prompt_versions"] is None


def test_the_summary_gives_the_gap_with_its_interval_and_the_cost_against_random(tmp_path):
    runs = [ev.Run(X_NEAR_B, LUNA, i, True, 6.0, 2, 12, 0.01, 0, 1.0) for i in (1, 2, 3)]
    runs += [ev.Run(X_NEAR_B, ev.RANDOM, i, False, 5.0, 4, 0, 0, 0, 1.0) for i in (1, 2)]
    runs += [ev.Run(X_NEAR_B, ev.RANDOM, 3, True, 9.0, 3, 0, 0, 0, 1.0)]
    rows = {(r["arm"], r["case"], r["metric"]): r for r in log_of(runs, tmp_path)}
    luna = "openai/gpt-6-luna"
    assert rows[(luna, "x-near-b", "goal_met_rate")]["value"] == 1.0
    assert rows[("random", "x-near-b", "goal_met_rate")]["value"] == pytest.approx(0.3333)
    gap = rows[(luna, "x-near-b", "goal_met_gap")]
    low, high = (
        rows[(luna, "x-near-b", f"goal_met_gap_ci90_{e}")]["value"] for e in ("low", "high")
    )
    assert gap["value"] == pytest.approx(0.6667) and low <= gap["value"] <= high
    assert gap["passed"] is None and gap["pass_bar"] is None  # per-map gaps are detail
    assert rows[(luna, "all maps", "maps_better_than_random")]["value"] == (1 if low > 0 else 0)
    pooled = rows[(luna, "all maps", "goal_met_gap_pooled")]
    plow, phigh = (
        rows[(luna, "all maps", f"goal_met_gap_pooled_ci90_{e}")]["value"] for e in ("low", "high")
    )
    assert pooled["value"] == pytest.approx(0.6667) and plow <= pooled["value"] <= phigh
    assert pooled["passed"] is (plow > 0)
    assert ("random", "all maps", "goal_met_gap_pooled") not in rows
    cost = rows[(luna, "all maps", "mean_change_cost_shared")]
    assert cost["value"] == 6.0 and cost["passed"] is True  # 6 against random's 9
    assert rows[(luna, "all maps", "mean_change_cost_shared_random")]["value"] == 9.0
    assert (luna, "all maps", "mean_change_cost") not in rows
    assert ("random", "x-near-b", "goal_met_gap") not in rows


def test_the_summary_costs_only_the_shared_maps(tmp_path):
    other = next(c for c in ev.CASES if c.name == "whiteboard")
    runs = [ev.Run(X_NEAR_B, LUNA, 1, True, 10.0, 2, 12, 0.01, 0, 1.0)]
    runs += [ev.Run(X_NEAR_B, ev.RANDOM, 1, True, 6.0, 3, 0, 0, 0, 1.0)]
    runs += [ev.Run(other, LUNA, 1, True, 1.0, 2, 12, 0.01, 0, 1.0)]  # random never met it here
    runs += [ev.Run(other, ev.RANDOM, 1, False, 3.0, 4, 0, 0, 0, 1.0)]
    path = tmp_path / "results.jsonl"
    rows = ev.summary_rows(runs, [X_NEAR_B, other], [LUNA], "r1", "abc1234", "")
    ev.log(rows, path)
    by_metric = {r["metric"]: r for r in read_results(path) if r["case"] == "all maps"}
    cost = by_metric["mean_change_cost_shared"]
    assert cost["value"] == 10.0 and cost["passed"] is False  # not 5.5, which whiteboard would give
    assert by_metric["mean_change_cost_shared_random"]["value"] == 6.0


def test_the_log_gets_no_mean_cost_when_no_run_met_the_goal(tmp_path):
    runs = [ev.Run(X_NEAR_B, LUNA, 1, False, 3.0, 4, 9, 0.01, 0, 1.0)]
    metrics = {r["metric"] for r in log_of(runs, tmp_path)}
    assert "mean_change_cost" not in metrics and "goal_met_rate" in metrics
    assert "mean_change_cost_shared" not in metrics


def test_the_report_opens_with_one_plain_line_and_lists_the_skips(tmp_path):
    runs = [ev.Run(X_NEAR_B, LUNA, 1, True, 6.0, 2, 12, 0.0079, 0, 1.0)]
    runs += [ev.Skip(X_NEAR_B, HAIKU, 1, "not recorded")]
    path = ev.write_report(runs, [X_NEAR_B], [LUNA, HAIKU], "r1", tmp_path)
    text = path.read_text()
    assert text.splitlines()[2].startswith("1 runs on 1 maps, 1 skipped")
    assert "| x-near-b | openai/gpt-6-luna | 1/1 |" in text and "Skipped: not recorded." in text


def test_the_report_states_each_arms_pooled_verdict_against_random(tmp_path):
    runs = [ev.Run(X_NEAR_B, LUNA, i, True, 6.0, 2, 12, 0.01, 0, 1.0) for i in (1, 2, 3)]
    runs += [ev.Run(X_NEAR_B, ev.RANDOM, i, False, 5.0, 4, 0, 0, 0, 1.0) for i in (1, 2, 3)]
    text = ev.write_report(runs, [X_NEAR_B], [LUNA, ev.RANDOM], "r1", tmp_path).read_text()
    assert (
        "- openai/gpt-6-luna: pooled goal-met gap to random +1.00 (+1.00 to +1.00), beats" in text
    )
    assert "no map where both met the goal, so no cost comparison" in text
    runs += [ev.Run(X_NEAR_B, ev.RANDOM, 4, True, 9.0, 3, 0, 0, 0, 1.0)]
    text = ev.write_report(runs, [X_NEAR_B], [LUNA, ev.RANDOM], "r1", tmp_path).read_text()
    assert (
        "Cost over the 1 shared maps (x-near-b): 6.00 (3 runs) against random's 9.00 (1 runs)"
        in text
    )


def test_the_command_prints_a_table_and_logs_nothing_with_no_log(tmp_path, capsys):
    games = tmp_path / "bot_games.json"  # the command records the games it plays: not the fixture
    shutil.copyfile(RECORDED_GAMES, games)
    argv = ["--arms", "haiku", "--maps", "x-near-b", "--repeats", "1", "--no-log"]
    argv += ["--recordings", str(tmp_path), "--games", str(games)]
    assert ev.main(argv) == 0
    out = capsys.readouterr().out
    assert "| x-near-b | claude-haiku-5-5 | skipped |" in out
    assert "live spend (whole spend of the runs that sent a request): $0.0000" in out


def test_live_needs_record_mode_and_a_cap(monkeypatch):
    monkeypatch.delenv("MODEL_MODE", raising=False)
    with pytest.raises(SystemExit, match="MODEL_MODE=record"):
        ev.main(["--live", "--cap", "1", "--no-log", "--arms", "random"])
    monkeypatch.setenv("MODEL_MODE", "record")
    with pytest.raises(SystemExit, match="--cap"):
        ev.main(["--live", "--no-log", "--arms", "random"])


# --- the live cap: no network, the graph is a stand-in that sends through a recording transport


def fake_runs(monkeypatch, tmp_path, plan):
    """`plan` is one (sends, answer status, ledger cost, end[, replayed cost]) per run; end is
    done, failed or raises. A replayed cost is a ledger row added before any request is sent.
    Each run sends its requests through the record-missing transport, fake provider."""
    runs = iter(plan)
    cassette = Cassette(tmp_path / "cassette")

    def fix(layout, settings, *, games, record_games):
        sends, status, cost, end, *more = next(runs)
        replayed = more[0] if more else 0.0
        if replayed:
            CallStore(settings.runs_dir / RUNS_DB).add("run", Call("m", 1, 1, replayed, 0.1))
        provider = httpx.MockTransport(lambda request: httpx.Response(status, json={"ok": 1}))
        http = httpx.Client(transport=record_missing_transport(cassette, provider))
        for n in range(sends):
            http.post("https://x/chat", json={"seed": settings.fix_random_seed, "n": n})
        if cost:
            CallStore(settings.runs_dir / RUNS_DB).add("run", Call("m", 1, 1, cost, 0.1))
        if end == "raises":
            raise RuntimeError("the provider broke")
        first = Step(0, {}, [], (0.5, 0.5, 0.5), True)
        last = Step(1, {}, [], (0.5, 0.5, 0.5), True, approved_cost=3.0, requests=sends)
        state = RunStatus.DONE if end == "done" else RunStatus.FAILED
        return FixRun([first, last], state, None, cost + replayed)

    monkeypatch.setattr(ev, "fix_run", fix)
    return runs


def live_all(repeats, cap):
    return run_all([X_NEAR_B], [ev.RANDOM], repeats, live=True, cap=cap)


def test_the_cap_stops_starting_runs_once_the_spend_reaches_it(monkeypatch, tmp_path):
    left = fake_runs(monkeypatch, tmp_path, [(1, 200, 0.03, "done")] * 5)
    outcomes = live_all(5, cap=0.05)
    assert [type(o) for o in outcomes] == [ev.Run, ev.Run, ev.Skip, ev.Skip, ev.Skip]
    assert all("spend cap" in o.why for o in outcomes[2:])
    assert len(list(left)) == 3  # the last three never started
    assert [o.paid for o in outcomes[:2]] == [0.03, 0.03] and outcomes[0].live


def test_a_run_that_raised_after_sending_still_counts_toward_the_cap(monkeypatch, tmp_path):
    fake_runs(monkeypatch, tmp_path, [(2, 200, 0.04, "raises")] * 3)
    first, second, third = live_all(3, cap=0.05)
    assert isinstance(first, ev.Skip) and first.failed and (first.sent, first.paid) == (2, 0.04)
    assert isinstance(second, ev.Skip) and second.failed  # 0.04 is under the cap: it started
    assert isinstance(third, ev.Skip) and "spend cap" in third.why  # 0.08 is over it


def test_a_run_that_ended_failed_after_sending_counts_too(monkeypatch, tmp_path):
    fake_runs(monkeypatch, tmp_path, [(1, 200, 0.06, "failed")] * 2)
    first, second = live_all(2, cap=0.05)
    assert isinstance(first, ev.Skip) and first.failed and first.paid == 0.06
    assert isinstance(second, ev.Skip) and "spend cap" in second.why


def test_a_request_answered_with_an_error_counts_though_nothing_was_saved(monkeypatch, tmp_path):
    fake_runs(monkeypatch, tmp_path, [(1, 429, 0.06, "raises")] * 2)
    first, second = live_all(2, cap=0.05)
    assert first.sent == 1 and first.paid == 0.06
    assert not list((tmp_path / "cassette").rglob("*.json"))  # the error answer was not saved
    assert "spend cap" in second.why


def test_a_run_that_sent_nothing_does_not_count_though_its_ledger_has_replayed_spend(
    monkeypatch, tmp_path
):
    fake_runs(monkeypatch, tmp_path, [(0, 200, 0.06, "done")] * 3)
    outcomes = live_all(3, cap=0.05)
    assert all(isinstance(o, ev.Run) and not o.live and o.paid == 0 for o in outcomes)


def test_the_live_spend_line_is_the_true_spend_of_every_run_that_sent(
    monkeypatch, tmp_path, capsys
):
    fake_runs(monkeypatch, tmp_path, [(1, 200, 0.03, "raises"), (1, 200, 0.02, "done")])
    monkeypatch.setenv("MODEL_MODE", "record")
    argv = ["--live", "--cap", "1", "--no-log", "--arms", "random", "--maps", "x-near-b"]
    argv += ["--repeats", "2", "--recordings", str(tmp_path), "--games", str(RECORDED_GAMES)]
    assert ev.main(argv) == 0
    assert "$0.0500" in capsys.readouterr().out


# --- the mode of the log lines: live iff the run sent a request, with the cost of what was sent


def modes(rows):
    return {r["mode"] for r in rows}


def test_the_rows_of_a_replayed_run_say_replay_with_the_recorded_cost():
    (done,) = run_all([X_NEAR_B], [LUNA])
    rows = ev.run_rows(done, "r1", "abc", "")
    assert modes(rows) == {"replay"}
    (goal,) = [r for r in rows if r["metric"] == "goal_met"]
    assert goal["cost_usd"] == round(done.spend, 6)
    assert modes(ev.summary_rows([done], [X_NEAR_B], [LUNA], "r1", "abc", "")) == {"replay"}


def test_a_run_that_sent_a_request_logs_live_with_only_the_cost_of_what_it_sent(
    monkeypatch, tmp_path
):
    fake_runs(monkeypatch, tmp_path, [(1, 200, 0.03, "done", 0.05)])
    (done,) = live_all(1, cap=1.0)
    assert (done.sent, done.paid, done.sent_cost) == (1, pytest.approx(0.08), 0.03)
    rows = ev.run_rows(done, "r1", "abc", " --live")
    by = {r["metric"]: r for r in rows}
    assert modes(rows) == {"live"}
    assert by["goal_met"]["cost_usd"] == 0.03  # the replayed 0.05 is not this run's spend
    assert by["spend_usd"]["value"] == pytest.approx(0.08)  # the run's own number is unchanged
    assert modes(ev.summary_rows([done], [X_NEAR_B], [ev.RANDOM], "r1", "abc", "")) == {"live"}


def test_a_live_request_that_cost_nothing_still_makes_the_run_live(monkeypatch, tmp_path):
    fake_runs(monkeypatch, tmp_path, [(1, 200, 0.0, "done", 0.05)])
    (done,) = live_all(1, cap=1.0)
    rows = ev.run_rows(done, "r1", "abc", " --live")
    assert modes(rows) == {"live"}
    assert [r["cost_usd"] for r in rows if r["metric"] == "goal_met"] == [0.0]


def test_a_run_that_failed_after_sending_logs_live_with_what_it_sent(monkeypatch, tmp_path):
    fake_runs(monkeypatch, tmp_path, [(1, 200, 0.03, "raises", 0.05), (1, 200, 0.02, "failed")])
    first, second = live_all(2, cap=1.0)
    for skip, cost in ((first, 0.03), (second, 0.02)):
        (row,) = ev.run_rows(skip, "r1", "abc", " --live")
        assert isinstance(skip, ev.Skip) and row["metric"] == "run_failed"
        assert (row["mode"], row["cost_usd"]) == ("live", cost)
    replayed = ev.Run(X_NEAR_B, ev.RANDOM, 3, True, 6.0, 2, 0, 0.0, 0, 1.0)  # sent nothing
    assert modes(ev.summary_rows([first, replayed], [X_NEAR_B], [ev.RANDOM], "r", "a", "")) == {
        "live"
    }


def test_each_summary_line_is_live_only_if_the_runs_it_covers_sent_something():
    def run(arm, case, sent, repeat):
        return ev.Run(case, arm, repeat, True, 6.0, 2, 0, 0.0, 0, 1.0, sent=sent)

    other = replace(X_NEAR_B, name="other-map", number=X_NEAR_B.number + 1)
    runs = []
    for case in (X_NEAR_B, other):
        for r in range(2):
            runs.append(run(ev.RANDOM, case, 1 if case is X_NEAR_B else 0, r))
            runs.append(run(LUNA, case, 0, r))
    rows = ev.summary_rows(runs, [X_NEAR_B, other], [ev.RANDOM, LUNA], "r", "a", "")
    got = {(r["arm"], r["case"], r["metric"]): r["mode"] for r in rows}
    rnd, luna = ev.RANDOM.label, LUNA.label
    assert got[(rnd, X_NEAR_B.name, "goal_met_rate")] == "live"
    assert got[(rnd, "other-map", "goal_met_rate")] == "replay"
    assert got[(luna, X_NEAR_B.name, "goal_met_rate")] == "replay"
    assert got[(luna, X_NEAR_B.name, "goal_met_gap")] == "live"  # random sent on this map
    assert got[(luna, "other-map", "goal_met_gap")] == "replay"
    assert got[(luna, "all maps", "goal_met_gap_pooled")] == "live"


def test_a_skip_that_sent_nothing_logs_replay_with_no_cost(monkeypatch, tmp_path):
    fake_runs(monkeypatch, tmp_path, [(0, 200, 0.06, "raises")])
    (skip,) = live_all(1, cap=1.0)
    (row,) = ev.run_rows(skip, "r1", "abc", " --live")
    assert row["mode"] == "replay" and "cost_usd" not in row


def test_a_round_budget_is_part_of_the_arms_name_and_reaches_the_settings(tmp_path):
    sol = ev.parse_arm("openrouter:openai/gpt-6.1-sol")
    big = replace(sol, round_usd=0.40)
    assert (sol.label, big.label) == ("openai/gpt-6.1-sol", "openai/gpt-6.1-sol, round $0.4")
    default = ev.settings_for(sol, X_NEAR_B, 1, tmp_path, live=False)
    assert default.fix_round_usd is None and default.run_budget_usd == ev.RUN_BUDGET_USD
    cfg = ev.settings_for(big, X_NEAR_B, 1, tmp_path, live=False)
    assert cfg.fix_round_usd == 0.40 and cfg.run_budget_usd == pytest.approx(5.0)
    assert ev.base_row("r", "sha", big, "c", "")["arm"] == big.label


def test_round_usd_names_every_model_arm_but_not_random_or_the_default():
    arms = [ev.RANDOM, ev.parse_arm("luna")]
    assert ev.with_round_budget(arms, None) == arms
    assert ev.with_round_budget(arms, ev.ROUND_BUDGET_USD) == arms
    random, luna = ev.with_round_budget(arms, 0.405)
    assert random is ev.RANDOM and luna.label.endswith(", round $0.405")
    assert luna.label != ev.with_round_budget(arms, 0.404)[1].label
    for bad in (0.0, -1.0):
        with pytest.raises(ValueError):
            ev.with_round_budget(arms, bad)
