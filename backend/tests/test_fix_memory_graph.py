"""An approved fix card is stored once, after the playtest that follows it; nothing else is.

The paper sample's round 1 on fake model answers and fake bots (see test_pipeline_fix_round.py),
with a fake embedder and a temp store: no model, no download."""

import asyncio
import logging
from pathlib import Path
from typing import Any

import pytest

from app.agent.runs import PipelineRunner, RunStatus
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


def drive(settings: Settings, memory: FixMemory | None, *answers: str) -> Any:
    """Starts a run on the paper sample and gives each answer in turn; the last run view."""

    async def go() -> Any:
        async with PipelineRunner.open(settings, memory=memory) as runner:
            run_id, graph_input = runner.create(layout=PAPER.model_dump(mode="json"))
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
