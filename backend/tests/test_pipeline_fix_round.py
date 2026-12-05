"""The real fix round in the graph: fake model answers and fake bots, so no model call and fast.

Round 1 on the paper sample is proposed, approved and applied; the next check and playtest run
on the new version. The canned playtest is fair from round 2, so the run then ends at the scene.
"""

# The graph on recorded Luna answers and real bots: test_fix_runs_recorded.py.

import asyncio
import json
import logging
import sqlite3
import threading
from collections.abc import Iterator
from dataclasses import asdict, replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.agent import fix_stage
from app.agent.check_stage import check_layout as rules_check  # the real one, before any patch
from app.agent.runs import PipelineRunner, RunStatus
from app.bots import run as play
from app.fixes import rank as rank_module
from app.fixes.actions import apply_actions, parse_actions, read_actions
from app.fixes.answer import Dropped, Proposal
from app.fixes.memo import memo_for
from app.fixes.propose import Proposed
from app.layout import Layout
from app.llm.cost import CallStore, CostCallback
from app.main import create_app
from app.settings import Settings
from tests.test_api_runs import settle
from tests.test_fix_propose import TURN_COST, FakeLuna, said
from tests.test_fix_round import THREE_GOOD
from tests.test_pipeline import Calls, answer, with_runner

FIXTURES = Path(__file__).parent / "fixtures"
PAPER = Layout.model_validate_json((FIXTURES / "paper-sketch.layout.json").read_text())
REAL_PLAY = rank_module._play  # the bots, before any patch
PLAYTESTS = json.loads((FIXTURES / "pipeline" / "playtest.json").read_text())  # unfair, -, fair

pytestmark = pytest.mark.real_fixes


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data")


@pytest.fixture(scope="module")
def fair_play():
    """A bot result with every win share at 50%: every option meets the goal."""
    base = play(PAPER, rounds=4, seed=0, workers=1)
    half = {"a_win_rate": 0.5}
    return replace(
        base,
        normal=replace(base.normal, **half),
        swapped=replace(base.swapped, **half),
        spawn_a_win_rate=0.5,
    )


@pytest.fixture
def round_parts(monkeypatch: pytest.MonkeyPatch, fair_play) -> SimpleNamespace:
    """The real check on the paper sample, all rules passing on a fixed map; a playtest unfair in
    round 1 and fair after; scripted Luna; fake bots."""
    parts = SimpleNamespace(luna=FakeLuna(script=[said(THREE_GOOD)] * 2), plays=[], play=None)

    async def playtest_layout(layout, round_no, on_progress):
        on_progress(1.0)
        return PLAYTESTS[0] if round_no == 1 else PLAYTESTS[-1]

    def luna(settings: Settings):
        return lambda ledger: parts.luna.model_copy(update={"callbacks": [CostCallback(ledger)]})

    def bots(layout_json: str, rounds: int, seed: int, failing: int | None = None):
        parts.plays.append(layout_json)
        if parts.play:
            parts.play()
        return 0, fair_play

    def check_layout(layout):  # the paper sample misses must rules; a fixed map passes them all
        report = rules_check(layout)
        if layout == PAPER.model_dump(mode="json"):
            return report
        return {**report, "passed": True, "rules": [{**r, "passed": True} for r in report["rules"]]}

    parts.check = check_layout
    monkeypatch.setattr("app.agent.check_stage.check_layout", check_layout)
    monkeypatch.setattr("app.agent.playtest_stage.playtest_layout", playtest_layout)
    monkeypatch.setattr(fix_stage, "luna", luna)
    monkeypatch.setattr(fix_stage, "WORKERS", 1)
    monkeypatch.setattr(fix_stage, "BOT_ROUNDS_PER_SIDE", 12)
    monkeypatch.setattr(rank_module, "_play", bots)
    return parts


def start(settings: Settings, calls: Calls):
    async def body(runner: PipelineRunner):
        run_id, graph_input = runner.create(layout=PAPER.model_dump(mode="json"))
        run = await runner.run(run_id, graph_input)
        return run, runner.history.after(run_id)

    return with_runner(settings, body, calls)


def test_one_round_is_proposed_approved_and_applied(settings: Settings, round_parts) -> None:
    calls = Calls()
    run, events = start(settings, calls)
    assert (run.status, run.stage) == (RunStatus.WAITING, "approve")
    ask = run.question
    assert (ask["round"], ask["problem"], ask["retry"]) == (1, None, None)
    assert [o["id"] for o in ask["options"]] == ["option_1", "option_2", "option_3"]
    progress = [e.data for e in events if e.event == "progress"]
    phases = [p["phase"] for p in progress if p["stage"] == "propose_fixes"]
    assert {"ideas", "testing", "retest"} <= set(phases)
    assert run.cost_usd == pytest.approx(TURN_COST)  # one proposer call: the goal was met
    # The cards' lines and today's numbers come from the map as it is and its playtest.
    assert ask["today"]["spawn_a_win_rate"] == PLAYTESTS[0]["spawn_a_win_rate"]
    assert ask["today"]["kills_near_x"] == PLAYTESTS[0]["kills_near_x"]
    ids = {o["id"] for o in ask["options"]}
    assert all(
        lane["rule"] in (2, 5, 8, 11) and set(lane["options"]) <= ids for lane in ask["lanes"]
    )

    chosen = ask["options"][0]
    run = answer(settings, run.id, ask["interrupt_id"], chosen["id"], calls)  # a restarted server
    assert run.question["kind"] == "openings"  # the goal is met: a fence across the gap?
    assert run.question["today"]["spawn_a_win_rate"] == PLAYTESTS[-1]["spawn_a_win_rate"]
    run = answer(settings, run.id, run.question["interrupt_id"], "skip", calls)
    assert (run.status, run.stage) == (RunStatus.DONE, "scene")
    assert calls.nodes["propose_fixes"] == 1  # the resume did not run the round again
    assert len(round_parts.luna.seen) == 1 and run.cost_usd == pytest.approx(TURN_COST)

    state = with_runner(settings, lambda runner: runner.state(run.id))
    first, new = state["layout_versions"]
    assert new == {
        "version": 2,
        "stage": "apply",
        "note": chosen["label"],
        "layout": chosen["after"],
        "round": 1,
        "option": "option_1",
        "cost": chosen["cost"],
        "tested": {
            "normal": chosen["normal"]["a_win_rate"],
            "swapped": chosen["swapped"]["a_win_rate"],
            "spawn_a_win_rate": chosen["spawn_a_win_rate"],
        },
    }
    redone = apply_actions(PAPER, 1, parse_actions(1, chosen["actions"]))
    assert new["layout"] == redone.model_dump(mode="json") != first["layout"]
    assert [state[s]["layout_version"] for s in ("check", "playtest", "scene")] == [2, 2, 2]
    checked = json.loads(json.dumps(round_parts.check(new["layout"])["rules"]))  # tuples as lists
    assert state["check"]["rules"] == checked
    assert state["cost_usd"] == pytest.approx(TURN_COST)


def test_the_api_shows_the_approved_option_on_its_version(settings: Settings, round_parts) -> None:
    with TestClient(create_app(settings)) as client:
        run_id = client.post("/runs", json={"layout": PAPER.model_dump(mode="json")}).json()["id"]
        run = settle(client, run_id)
        option = run["question"]["options"][1]
        body = {"interrupt_id": run["question"]["interrupt_id"], "answer": option["id"]}
        assert client.post(f"/runs/{run_id}/answer", json=body).status_code == 202
        run = settle(client, run_id)
        body = {"interrupt_id": run["question"]["interrupt_id"], "answer": "skip"}  # no fence
        assert client.post(f"/runs/{run_id}/answer", json=body).status_code == 202
        run = settle(client, run_id)
    assert run["status"] == "done"
    assert run["versions"] == [
        {"version": 1, "stage": "drawn", "note": "Drawn", "round": None, "option": None,
         "cost": None, "tested": None},
        {"version": 2, "stage": "apply", "note": option["label"], "round": 1,
         "option": "option_2", "cost": option["cost"],
         "tested": {"normal": option["normal"]["a_win_rate"],
                    "swapped": option["swapped"]["a_win_rate"],
                    "spawn_a_win_rate": option["spawn_a_win_rate"]}},
    ]  # fmt: skip
    assert run["layout"] == option["after"]


@pytest.fixture
def parked_bots(round_parts) -> Iterator[SimpleNamespace]:
    """The bots' first play blocks until the node logs that it waits after a cancel."""
    gate = SimpleNamespace(playing=threading.Event(), release=threading.Event())

    def first_play() -> None:
        if len(round_parts.plays) == 1:
            gate.playing.set()
            assert gate.release.wait(30)

    class Parked(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            gate.release.set()

    round_parts.play = first_play
    parked = Parked(logging.INFO)
    logger = logging.getLogger("app.agent.graph")
    level = logger.level
    logger.setLevel(logging.INFO)
    logger.addHandler(parked)
    try:
        yield gate
    finally:
        gate.release.set()  # never leave the thread waiting: closing the loop joins it
        logger.removeHandler(parked)
        logger.setLevel(level)


def test_a_cancel_ends_the_round_at_its_next_step_and_a_continue_runs_it_again(
    settings: Settings, round_parts, parked_bots: SimpleNamespace
) -> None:
    async def cancel_in_the_bots(runner: PipelineRunner):
        run_id, graph_input = runner.create(layout=PAPER.model_dump(mode="json"))
        task = asyncio.create_task(runner.run(run_id, graph_input))
        try:
            assert await asyncio.to_thread(parked_bots.playing.wait, 30)
            task.cancel()  # what the server's shutdown does to a driver
            with pytest.raises(asyncio.CancelledError):
                await task
        finally:
            parked_bots.release.set()
        return await runner.view(run_id), runner.stages.list(run_id)

    run, rows = with_runner(settings, cancel_in_the_bots)
    assert run.status is RunStatus.STALLED
    assert [(r.stage, r.outcome) for r in rows][-1] == ("propose_fixes", "cancelled")
    assert rows[-1].cost_usd == pytest.approx(TURN_COST)  # the call made before the cancel
    assert len(round_parts.plays) == 1  # the round stopped after the play that was running

    round_parts.play = None
    run = with_runner(settings, lambda runner: runner.run(run.id, None))
    assert (run.status, run.question["round"]) == (RunStatus.WAITING, 1)
    assert len(round_parts.plays) > 1  # the bots play again: free
    assert len(round_parts.luna.seen) == 1  # call 1's kept answer, not a new call
    assert run.cost_usd == pytest.approx(TURN_COST)
    state = with_runner(settings, lambda runner: runner.state(run.id))
    assert state["cost_usd"] == pytest.approx(TURN_COST)  # the round's spend, counted once
    assert [o["id"] for o in run.question["options"]] == ["option_1", "option_2", "option_3"]


def test_a_retry_is_a_new_try_with_its_own_calls(settings: Settings, round_parts) -> None:
    round_parts.luna.script = [RuntimeError("provider down"), said(THREE_GOOD)]
    run, _ = start(settings, Calls())
    assert (run.question["problem"], run.question["retry"]) == ("failed", "retry")
    run = answer(settings, run.id, run.question["interrupt_id"], "retry")
    assert run.question["problem"] is None and len(run.question["options"]) == 3
    assert len(round_parts.luna.seen) == 2  # the failed call is not kept: the retry asks again
    memo = memo_for(run.id, 1, 0, settings), memo_for(run.id, 1, 1, settings)
    assert (memo[0].get(0), memo[1].get(0) is not None) == (None, True)


def test_a_retry_after_a_round_that_spent_its_budget_gets_a_fresh_one(
    settings: Settings, round_parts
) -> None:
    round_parts.luna = FakeLuna(script=[said("not json")] * 2 + [said(THREE_GOOD)], cost=0.012)
    run, _ = start(settings, Calls())
    assert (run.question["problem"], run.question["retry"]) == ("failed", "retry")
    assert run.cost_usd == pytest.approx(0.024)  # two calls: more than the $0.02 round budget
    run = answer(settings, run.id, run.question["interrupt_id"], "retry")
    assert run.question["problem"] is None and len(run.question["options"]) == 3
    assert len(round_parts.luna.seen) == 3  # the retry's call was not refused
    calls = CallStore(settings.runs_dir / "runs.sqlite").calls(run.id)
    assert [c.tag for c in calls] == ["fix round 1"] * 2 + ["fix round 1 try 1"]
    assert run.cost_usd == pytest.approx(0.036)  # the run's total counts both tries
    state = with_runner(settings, lambda runner: runner.state(run.id))
    assert state["cost_usd"] == pytest.approx(0.036)  # and so does the state's


def test_round_1_after_an_edit_asks_afresh_with_its_own_budget(
    settings: Settings, round_parts, monkeypatch: pytest.MonkeyPatch
) -> None:
    def same_rules(layout):  # the edit changes only the theme: the paper sample's rule results
        return round_parts.check({**layout, "theme": None})

    monkeypatch.setattr("app.agent.check_stage.check_layout", same_rules)
    round_parts.luna.script = [RuntimeError("provider down"), said(THREE_GOOD), said(THREE_GOOD)]
    run, _ = start(settings, Calls())
    run = answer(settings, run.id, run.question["interrupt_id"], "retry")  # pass 0 has a retry
    run = answer(settings, run.id, run.question["interrupt_id"], "stop")
    assert run.status is RunStatus.DONE
    edited = {**PAPER.model_dump(mode="json"), "theme": "desert"}

    async def save_and_run(runner: PipelineRunner):
        assert await runner.save_edit(run.id, edited, 1) == 2
        return await runner.run(run.id, None)

    run = with_runner(settings, save_and_run)
    assert (run.status, run.question["round"], run.question["problem"]) == (
        RunStatus.WAITING,
        1,
        None,
    )
    assert len(round_parts.luna.seen) == 3  # the old pass's round 1 was not replayed
    assert all(o["before"] == edited for o in run.question["options"])
    calls = CallStore(settings.runs_dir / "runs.sqlite").calls(run.id)
    assert calls[-1].tag == "fix round 1 after edit 1"  # try 0 of this pass: its own budget
    assert memo_for(run.id, 1, 0, settings, 1).get(0) is not None
    assert memo_for(run.id, 1, 1, settings).get(0) is not None  # the old pass's call stays


def test_a_memo_made_before_passes_is_read_as_pass_0(settings: Settings) -> None:
    path = settings.runs_dir / "runs.sqlite"
    path.parent.mkdir(parents=True)
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TABLE fix_calls (run_id TEXT NOT NULL, round INTEGER NOT NULL,"
            " try INTEGER NOT NULL, call INTEGER NOT NULL, proposed TEXT NOT NULL,"
            " PRIMARY KEY (run_id, round, try, call))"
        )
    db.close()
    proposed = Proposed(
        diagnosis="d", proposals=[], refusals=[], notes=[], cost_usd=0.0, model_calls=1,
        tool_calls=0,
    )  # fmt: skip
    data = json.dumps({**asdict(proposed), "proposals": []})
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO fix_calls VALUES ('run-1', 1, 0, 0, ?)", (data,))
    db.close()
    assert memo_for("run-1", 1, 0, settings).get(0) == proposed
    assert memo_for("run-1", 1, 0, settings, 1).get(0) is None  # another pass


def test_the_stub_round_is_the_default(
    settings: Settings, round_parts, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("FIX_ROUNDS")
    stub = Settings(_env_file=None, data_dir=settings.data_dir)
    assert stub.fix_rounds == "stub"
    run, _ = start(stub, Calls())
    assert [o["id"] for o in run.question["options"]] == ["move_spawn_b", "move_spawn_a"]
    assert round_parts.luna.seen == [] and round_parts.plays == [] and run.cost_usd == 0


def test_a_kept_call_reads_back_as_it_was_made(settings: Settings) -> None:
    out = memo_for("run-1", 1, 0, settings)
    proposed = Proposed(
        diagnosis="d",
        proposals=[Proposal(parse_actions(1, MOVE_B), [2], "Moves B (rule 2).")],
        refusals=["r"],
        notes=["n"],
        cost_usd=0.001,
        model_calls=2,
        tool_calls=1,
        dropped=[
            Dropped(
                read_actions([{"action": "move_objective", "to": [47.3, 29.6]}]),
                "wrong_kind",
                "that kind of change is for another round",
            )
        ],
    )
    out.put(0, proposed)
    assert out.get(0) == proposed and out.get(1) is None
    assert memo_for("run-1", 2, 0, settings).get(0) is None  # another round
    assert memo_for("run-2", 1, 0, settings).get(0) is None  # another run


def test_the_round_plays_real_bots_in_a_pool_from_its_thread(
    settings: Settings, round_parts, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rank_module, "_play", REAL_PLAY)
    monkeypatch.setattr(fix_stage, "WORKERS", 2)
    monkeypatch.setattr(fix_stage, "BOT_ROUNDS_PER_SIDE", 4)
    run, _ = start(settings, Calls())
    assert run.status is RunStatus.WAITING
    assert (run.question["kind"], run.question["round"]) == ("fix_round", 1)


def option(actions: list[dict], after: dict) -> dict:
    return {"id": "option_1", "actions": actions, "after": after}


MOVE_B = [{"action": "move_spawn", "spawn": "b", "to": [52.7, 18.7]}]


def test_apply_stores_what_the_actions_give() -> None:
    moved = apply_actions(PAPER, 1, parse_actions(1, MOVE_B)).model_dump(mode="json")
    assert fix_stage.applied(PAPER.model_dump(mode="json"), 1, option(MOVE_B, moved)) == moved


@pytest.mark.parametrize(
    "actions",
    [MOVE_B, [{"action": "move_objective", "to": [40.0, 30.0]}]],
    ids=["another layout", "refused"],
)
def test_apply_keeps_the_approved_after_when_the_actions_disagree(
    actions: list[dict], caplog: pytest.LogCaptureFixture
) -> None:
    approved = PAPER.model_copy(update={"theme": "desert"}).model_dump(mode="json")  # not what
    with caplog.at_level(logging.WARNING, logger="app.agent.fix_stage"):  # the actions give
        got = fix_stage.applied(PAPER.model_dump(mode="json"), 1, option(actions, approved))
    assert got == approved
    assert "kept as approved" in caplog.text


def test_a_random_round_runs_in_the_graph_with_no_model_and_no_spend(
    tmp_path: Path, round_parts
) -> None:
    round_parts.luna.script = [RuntimeError("the model must not be asked")]
    random_settings = Settings(_env_file=None, data_dir=tmp_path / "data", fix_rounds="random")
    run, _ = start(random_settings, Calls())
    ask = run.question
    assert (run.status, run.stage) == (RunStatus.WAITING, "approve")
    assert ask["problem"] is None and 1 <= len(ask["options"]) <= 3
    assert round_parts.luna.seen == [] and run.cost_usd == 0
    assert memo_for(run.id, 1, 0, random_settings).get(0) is None  # nothing kept: draws are free
    chosen = ask["options"][0]
    redone = apply_actions(PAPER, 1, parse_actions(1, chosen["actions"]))
    assert chosen["after"] == redone.model_dump(mode="json") != PAPER.model_dump(mode="json")
