"""An approved fix card is stored once, after the playtest that follows it; nothing else is.

The paper sample's round 1 on fake model answers and fake bots (see test_pipeline_fix_round.py),
with a fake embedder and a temp store: no model, no download."""

import asyncio
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from app.agent.playtest_stage import PlaytestError
from app.agent.runs import PipelineRunner, RunStatus
from app.memory import lookup
from app.memory.service import FixMemory
from app.memory.store import FixStore
from app.settings import Settings
from tests import test_fix_memory as units
from tests import test_pipeline_fix_round as rounds
from tests.test_fix_memory import FakeEmbedder
from tests.test_fix_propose import said
from tests.test_fix_round import THREE_GOOD

pytestmark = pytest.mark.real_fixes
PAPER = rounds.PAPER
# The round tests' fixtures and the guard against Chroma's own embedding, used as they are.
settings, fair_play, round_parts = rounds.settings, rounds.fair_play, rounds.round_parts
chroma_cannot_embed = units.chroma_cannot_embed


class Memory:
    """A memory on a temp store and a fake embedder, and a way to look into the store."""

    def __init__(self, folder: Path) -> None:
        self.folder, self.made = folder, 0
        self.memory = FixMemory(folder, self._embedder)

    def _embedder(self) -> FakeEmbedder:
        self.made += 1
        return FakeEmbedder()

    def stored(self) -> list[str]:
        if not self.folder.exists():
            return []
        found = FixStore(self.folder, FakeEmbedder())._open().get()
        return sorted(found["ids"])

    def record(self, record_id: str) -> dict[str, Any]:
        record = FixStore(self.folder, FakeEmbedder()).get(record_id)
        assert record is not None
        return record


@pytest.fixture
def memory(tmp_path: Path) -> Memory:
    return Memory(tmp_path / "fix-memory")


def drive(
    settings: Settings,
    memory: FixMemory | None,
    *answers: str,
    created: Callable[[str], None] | None = None,
) -> Any:
    """Starts a run on the paper sample and gives each answer in turn; the last run view.
    `created(run_id)` is called before the run starts."""

    async def go() -> Any:
        async with PipelineRunner.open(settings, memory=memory) as runner:
            run_id, graph_input = runner.create(layout=PAPER.model_dump(mode="json"))
            if created:
                created(run_id)
            run = await runner.run(run_id, graph_input)
            for value in answers:
                if value == "option":
                    value = run.question["options"][0]["id"]
                run = await runner.answer(run_id, run.question["interrupt_id"], value)
            return run, await runner.state(run_id)

    return asyncio.run(go())


def test_an_approved_card_is_stored_once_after_the_playtest(
    settings: Settings, round_parts, memory: Memory
) -> None:
    (run, state) = drive(settings, memory.memory, "option", "skip")
    assert run.status == RunStatus.DONE
    assert memory.stored() == [f"{run.id}:0:1"]
    saved = memory.record(f"{run.id}:0:1")
    chosen = state["layout_versions"][1]
    assert saved["round"] == 1 and saved["run_id"] == run.id and saved["pass"] == 0
    assert saved["problem"]["band"] == "unfair" and saved["problem"]["losing_side"] == "A"
    assert saved["fix"]["kinds"] == ["move_spawn"] and saved["fix"]["cost"] == chosen["cost"]
    assert saved["fix"]["text"].startswith("move the losing side's spawn")
    outcome = saved["outcome"]  # the canned playtest after the fix is fair and the rules pass
    assert (outcome["helped"], outcome["goal_met"], outcome["band"]) == (True, True, "fair")
    assert state["fix_memory"] is None  # the pending record is spent
    assert memory.made == 1


def test_a_skip_and_a_stop_store_nothing(settings: Settings, round_parts, memory: Memory) -> None:
    round_parts.luna.script = [said(THREE_GOOD)] * 6
    run, _ = drive(settings, memory.memory, "skip", "stop")  # no change made, then no more fixes
    assert run.status == RunStatus.DONE and memory.stored() == []
    run, _ = drive(settings, memory.memory, "stop")
    assert run.status == RunStatus.DONE and memory.stored() == []
    assert memory.made == 0  # nothing to store: the model was never loaded


def test_a_retry_then_an_approval_stores_one(
    settings: Settings, round_parts, memory: Memory
) -> None:
    round_parts.luna.script = [RuntimeError("provider down")] + [said(THREE_GOOD)] * 2
    run, _ = drive(settings, memory.memory, "retry", "option", "skip")  # the first try failed
    assert memory.stored() == [f"{run.id}:0:1"]


def test_a_store_error_is_logged_and_the_run_goes_on(
    settings: Settings, round_parts, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    class Broken(FakeEmbedder):
        def embed(self, texts: list[str]) -> list[list[float]]:
            raise RuntimeError("disk full")

    with caplog.at_level(logging.WARNING, logger="app.memory"):
        run, state = drive(settings, FixMemory(tmp_path / "fm", Broken), "option", "skip")
    assert run.status == RunStatus.DONE and state["scene"]["layout_version"] == 2
    assert "not stored (RuntimeError: disk full)" in caplog.text
    assert state["fix_memory"] is None  # not tried again


def test_with_memory_off_the_run_is_as_before(
    settings: Settings, round_parts, tmp_path: Path
) -> None:
    run, state = drive(settings, FixMemory(None), "option", "skip")  # the default under tests too
    assert run.status == RunStatus.DONE and "fix_memory" not in state
    assert not (settings.data_dir / "fix-memory").exists()


def stalled_playtest(monkeypatch: pytest.MonkeyPatch, broken: list[bool]) -> None:
    """The playtest of the map after a fix fails while `broken[0]`; round 1's goes through."""
    from app.agent import playtest_stage

    real = playtest_stage.playtest_layout

    async def playtest_layout(layout, round_no, on_progress):
        if broken[0] and round_no > 1:
            raise playtest_stage.PlaytestError("the bots stopped")
        return await real(layout, round_no, on_progress)

    monkeypatch.setattr("app.agent.playtest_stage.playtest_layout", playtest_layout)


def after_failed_playtest(settings: Settings, memory: FixMemory, then: Callable) -> Any:
    """Approves round 1, whose playtest fails; `then(runner, run_id, state)` runs on that run."""

    async def go() -> Any:
        async with PipelineRunner.open(settings, memory=memory) as runner:
            run_id, graph_input = runner.create(layout=PAPER.model_dump(mode="json"))
            run = await runner.run(run_id, graph_input)
            with pytest.raises(PlaytestError):
                await runner.answer(run_id, run.question["interrupt_id"], "option_1")
            assert (await runner.view(run_id)).status == RunStatus.FAILED
            state = await runner.state(run_id)
            assert state["fix_memory"]["id"] == f"{run_id}:0:1"  # kept until a playtest follows
            return run_id, await then(runner, run_id, state)

    return asyncio.run(go())


def test_an_edit_after_a_failed_playtest_drops_the_pending_record(
    settings: Settings, round_parts, memory: Memory, monkeypatch: pytest.MonkeyPatch
) -> None:
    broken = [True]
    stalled_playtest(monkeypatch, broken)
    edited = {**PAPER.model_dump(mode="json"), "theme": "desert"}

    async def edit_and_go_on(runner: PipelineRunner, run_id: str, state: dict) -> dict:
        broken[0] = False
        assert await runner.save_edit(run_id, edited, 2) == 3
        assert (await runner.state(run_id))["fix_memory"] is None  # cleared by the save
        await runner.run(run_id, None)
        return await runner.state(run_id)

    _, state = after_failed_playtest(settings, memory.memory, edit_and_go_on)
    assert memory.stored() == [] and state["fix_memory"] is None


def test_a_stale_pending_record_is_not_stored_for_another_version(
    settings: Settings, round_parts, memory: Memory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The guard on its own: the old record is put back after the save."""
    broken = [True]
    stalled_playtest(monkeypatch, broken)
    edited = {**PAPER.model_dump(mode="json"), "theme": "desert"}

    async def edit_leaving_it(runner: PipelineRunner, run_id: str, state: dict) -> dict:
        broken[0] = False
        await runner.save_edit(run_id, edited, 2)
        config = {"configurable": {"thread_id": run_id}}
        await runner.graph.aupdate_state(
            config, {"fix_memory": state["fix_memory"]}, as_node="read"
        )
        await runner.run(run_id, None)
        return await runner.state(run_id)

    _, state = after_failed_playtest(settings, memory.memory, edit_leaving_it)
    assert memory.stored() == [] and state["fix_memory"] is None


def test_a_run_resumed_after_a_failed_playtest_stores_its_card_once(
    settings: Settings, round_parts, memory: Memory, monkeypatch: pytest.MonkeyPatch
) -> None:
    broken = [True]
    stalled_playtest(monkeypatch, broken)

    async def resume(runner: PipelineRunner, run_id: str, state: dict) -> dict:
        broken[0] = False
        await runner.run(run_id, None)  # the playtest runs, the record is stored
        return await runner.state(run_id)

    run_id, state = after_failed_playtest(settings, memory.memory, resume)
    assert memory.stored() == [f"{run_id}:0:1"] and state["fix_memory"] is None
    assert memory.made == 1


# -- the lookup: past fixes in the round's request ----------------------------------------------


def old_fix(folder: Path, run_id: str = "old", spawn: str = "b") -> dict[str, Any]:
    """A helped round 1 fix of a run for this problem, stored in `folder`."""
    drawn = PAPER.model_dump(mode="json")
    pending = units.record.begin(
        run_id=run_id,
        pass_no=0,
        round_no=1,
        first_layout=drawn,
        layout=drawn,
        check=rounds.rules_check(PAPER),
        playtest=rounds.PLAYTESTS[0],
        card=units.card(PAPER, [{"action": "move_spawn", "spawn": spawn, "to": [52.7, 18.7]}], 1),
        version=2,
    )
    passing = {"rules": [{**r, "passed": True} for r in rounds.rules_check(PAPER)["rules"]]}
    done = units.record.finish(pending, passing, units.play(0.5))
    FixStore(folder, FakeEmbedder()).upsert(done)
    return done


def first_request(settings: Settings, round_parts, memory: FixMemory | None) -> list[str]:
    round_parts.luna.seen.clear()
    drive(settings, memory, "option", "skip")
    return [m.content for m in round_parts.luna.seen[0][1]]


def test_the_request_is_the_same_with_an_empty_store_and_with_memory_off(
    settings: Settings, round_parts, memory: Memory
) -> None:
    off = first_request(settings, round_parts, FixMemory(None))
    empty = first_request(settings, round_parts, memory.memory)
    assert empty == off and "hints only" not in empty[1]


def test_a_past_fix_of_another_run_is_in_the_request_once_the_store_has_one(
    settings: Settings, round_parts, memory: Memory
) -> None:
    off = first_request(settings, round_parts, FixMemory(None))
    done = old_fix(memory.folder)
    got = first_request(settings, round_parts, memory.memory)
    assert got[:2] == off[:2]  # system text and the stable request are untouched
    assert "Fixes that helped other maps in this round" in got[2]
    assert f"- {lookup.shown_line(done)}" in got[2]
    assert len(round_parts.luna.seen) == 1  # the goal was met: no second call


def test_a_store_that_fails_leaves_the_request_as_it_was(
    settings: Settings, round_parts, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    off = first_request(settings, round_parts, FixMemory(None))
    (tmp_path / "broken").write_text("not a store")
    with caplog.at_level(logging.WARNING, logger="app.memory"):
        got = first_request(settings, round_parts, FixMemory(tmp_path / "broken", FakeEmbedder))
    assert got == off and "no past fixes shown" in caplog.text


def test_a_run_never_sees_its_own_earlier_fix_for_the_same_round(
    settings: Settings, round_parts, memory: Memory
) -> None:
    """The run's id reaches the lookup: its own stored fix for round 1 is left out."""
    other = old_fix(memory.folder, "other", "b")
    own: list[dict[str, Any]] = []
    round_parts.luna.seen.clear()
    drive(
        settings,
        memory.memory,
        "option",
        "skip",
        created=lambda run_id: own.append(old_fix(memory.folder, run_id, "a")),
    )
    request = round_parts.luna.seen[0][1][2].content
    assert lookup.shown_line(other) in request
    assert own[0]["fix"]["text"] != other["fix"]["text"]
    assert own[0]["fix"]["text"] not in request
