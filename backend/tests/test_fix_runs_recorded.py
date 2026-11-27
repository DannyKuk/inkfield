"""Whole fix runs on Luna's recorded answers: the paper sample and two planted unfair maps.

Each round's best card is approved, then the map is checked and played again. No model call:
the bots are seeded, so every request is the recorded one.
"""

from pathlib import Path

import pytest

from app.agent.runs import PipelineRunner, RunStatus
from tests.fix_runs import Step, fix_run, load_map
from tests.replay import replay_settings
from tests.test_pipeline import answer, with_runner

pytestmark = pytest.mark.recorded_runs  # minutes of bot play: scripts/test.sh -m recorded_runs


def run(name: str, tmp_path: Path) -> list[Step]:
    return fix_run(load_map(name), f"record-{name}", replay_settings(data_dir=tmp_path))


def in_band(step: Step) -> bool:
    return all(0.45 <= s <= 0.55 for s in step.shares)


def test_paper_spawns_hide_and_the_play_stays_fair_before_any_wall_changes(tmp_path):
    steps = run("paper", tmp_path)
    drawn = load_map("paper")
    assert [s.failing for s in steps] == [[1, 2, 3, 5, 9], [3, 9], [3, 9], [3], [3]]
    assert steps[1].approved == "Move spawn B 10.3 m right and 5.3 m down"
    assert steps[2].problem == "no_safe_change"  # X can't fix rules 3 or 9, and the play is fair
    assert steps[3].approved == "Shrink cover 1 to 50%"  # rule 9
    after_3 = steps[3]
    assert 2 not in after_3.failing and in_band(after_3)
    assert after_3.layout["walls"] == drawn["walls"]
    # Rule 3 (spawn camping) is left for round 4, which adds a wall and still misses it.
    assert steps[4].approved == "Add a 2.6 m wall" and steps[4].failing == [3]
    assert len(steps[4].layout["walls"]) == len(drawn["walls"]) + 1
    assert sum(s.requests for s in steps) == 35
    assert sum(s.cost_usd for s in steps) == pytest.approx(0.022569, abs=1e-6)


def test_no_cover_on_a_gets_much_fairer_but_only_by_round_4(tmp_path):
    steps = run("no-cover-a", tmp_path)
    assert all(s.failing == [] for s in steps)
    assert [round(s.gap, 1) for s in steps] == [34.7, 33.2, 34.7, 30.0, 8.7]
    # Spawn moves of 1-2 m and X moves change nothing: the low cover near B decides.
    assert [s.problem for s in steps[1:3]] == ["no_safe_change"] * 2
    assert steps[3].approved == "Add a full cover 1 x 1 m"
    assert steps[4].approved == "Remove cover 2, remove cover 3, remove cover 6"
    assert steps[-1].gap < steps[0].gap - 20 and not steps[-1].goal_met
    assert sum(s.requests for s in steps) == 26
    assert sum(s.cost_usd for s in steps) == pytest.approx(0.021473, abs=1e-6)


def test_x_near_b_is_fair_after_moving_spawn_b_and_x(tmp_path):
    steps = run("x-near-b", tmp_path)
    assert [round(s.gap, 1) for s in steps] == [24.7, 18.1, 3.5]
    assert steps[1].approved == "Move spawn B 1 m left and 3 m up"
    assert steps[2].approved == "Move X 10.5 m left and 3 m up"
    assert steps[-1].goal_met and in_band(steps[-1])  # no round 3 or 4
    assert load_map("x-near-b")["walls"] == steps[-1].layout["walls"]
    assert sum(s.requests for s in steps) == 19
    assert sum(s.cost_usd for s in steps) == pytest.approx(0.011286, abs=1e-6)


@pytest.mark.real_stages
@pytest.mark.real_fixes
def test_the_graph_replays_x_near_b_to_the_scene(tmp_path):
    """The pipeline's own stages ask the recorded requests: the same run through the graph."""
    settings = replay_settings(data_dir=tmp_path / "data")

    async def body(runner: PipelineRunner):
        run_id, graph_input = runner.create(layout=load_map("x-near-b"))
        return await runner.run(run_id, graph_input)

    run = with_runner(settings, body)
    for round_no, label in (
        (1, "Move spawn B 1 m left and 3 m up"),
        (2, "Move X 10.5 m left and 3 m up"),
    ):
        ask = run.question
        assert (ask["round"], ask["problem"], ask["options"][0]["label"]) == (round_no, None, label)
        run = answer(settings, run.id, ask["interrupt_id"], ask["options"][0]["id"])
    assert (run.status, run.stage) == (RunStatus.DONE, "scene")
    assert run.cost_usd == pytest.approx(0.011286, abs=1e-6)


@pytest.mark.real_stages
@pytest.mark.real_fixes
def test_the_graph_replays_the_paper_sample_until_round_2_finds_nothing(tmp_path):
    """Fair from the start, but must rules fail: the rounds run. Round 2 has no card and the run
    is stopped there, as the recorded round 3 was asked after a fresh play the graph now skips."""
    settings = replay_settings(data_dir=tmp_path / "data")

    async def body(runner: PipelineRunner):
        run_id, graph_input = runner.create(layout=load_map("paper"))
        return await runner.run(run_id, graph_input)

    run = with_runner(settings, body)
    ask = run.question
    assert (ask["round"], ask["problem"]) == (1, None) and ask["failing"] == [1, 2, 3, 5, 9]
    assert ask["options"][0]["label"] == "Move spawn B 10.3 m right and 5.3 m down"
    run = answer(settings, run.id, ask["interrupt_id"], ask["options"][0]["id"])
    ask = run.question
    assert (ask["round"], ask["problem"], ask["options"]) == (2, "no_safe_change", [])
    run = answer(settings, run.id, ask["interrupt_id"], "stop")
    assert (run.status, run.stage) == (RunStatus.DONE, "scene")
    scene = with_runner(settings, lambda runner: runner.state(run.id))["scene"]
    assert scene["note"].startswith("No more rounds: rule 3 still fails")
    assert run.cost_usd == pytest.approx(0.0049 + 0.0057, abs=1e-4)
