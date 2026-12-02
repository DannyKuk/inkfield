"""The fix-memory eval's own parts, with no model and no bge-m3: mirroring, the two memories, the
transport's replay, miss and cap, and the seed store on a fake embedder."""

import json
from pathlib import Path

import httpx
import pytest

from app.layout import Layout
from app.llm.recording import Cassette, ReplayMiss, request_key
from app.memory.problem import cover_counts
from app.memory.record import map_id
from app.memory.service import FixMemory
from app.rules.base import check
from tests import eval_fix_memory as ev
from tests.fix_runs import load_map
from tests.test_fix_memory import FakeEmbedder, chroma_cannot_embed  # noqa: F401


def must_failing(layout: dict) -> list[int]:
    rules = check(Layout.model_validate(layout))
    return [r.id for r in rules if r.kind == "must" and not r.passed]


@pytest.mark.parametrize("name", list(ev.VARIANTS))
def test_a_variant_is_a_new_map_with_the_same_kind_of_problem(name):
    original, variant = load_map(ev.VARIANTS[name]), ev.variant_map(name)
    Layout.model_validate(variant)
    assert map_id(variant) != map_id(original)
    assert must_failing(variant) == must_failing(original)
    # The spawns stay where they were; the covers and X are on the other side
    assert variant["markers"]["spawn_a"] == original["markers"]["spawn_a"]
    assert variant["markers"]["objective"][0] == pytest.approx(
        60 - original["markers"]["objective"][0]
    )
    assert len(variant["walls"]) == len(original["walls"])
    assert len(variant["covers"]) == len(original["covers"])


def test_no_cover_on_b_has_its_covers_beside_spawn_a():
    counts = cover_counts(Layout.model_validate(ev.variant_map("no-cover-b")))
    drawn = cover_counts(Layout.model_validate(load_map("no-cover-a")))
    assert counts["A"] == drawn["B"] and counts["B"] == drawn["A"]
    assert drawn["A"] == {"low": 0, "full": 0}


def test_mirroring_twice_gives_the_drawing_back():
    for name in ev.SEEDS:
        drawn = load_map(name)
        assert ev.mirror(ev.mirror(drawn)) == drawn


def test_a_mirrored_coordinate_carries_no_float_noise():
    assert ev.flip(40.2, 60.0) == 19.8
    assert ev.flip(55.0, 60.0) == 5.0


def test_the_seed_runs_memory_writes_and_never_looks_up(tmp_path):
    memory = ev.Seeder(tmp_path / "fm", FakeEmbedder)
    assert memory.similar(run_id="r", round_no=1, layout={}, check={}, playtest={}) == []
    assert ev.Frozen(tmp_path / "fm", FakeEmbedder).begin(run_id="r") is None
    assert isinstance(memory, FixMemory) and memory.enabled


def recorded_request() -> dict:
    folder = Path(__file__).parent / "fixtures" / "recorded"
    return json.loads(next(folder.rglob("*.json")).read_text())["http"]["request"]


def request_of(body: dict) -> httpx.Request:
    return httpx.Request("POST", "https://x.test/chat", content=json.dumps(body).encode())


def test_a_recorded_request_replays_and_a_missing_one_is_noted_not_sent(tmp_path):
    folder = Path(__file__).parent / "fixtures" / "recorded"
    tally = ev.Tally(cap=0.25)
    transport = ev.EvalTransport(Cassette(folder), tally, live=False, worst=0.01)
    transport.handle_request(request_of(recorded_request()["body"]))
    assert tally.spent == 0.0 and tally.needed == []
    other = {"model": "openai/gpt-6-luna", "messages": [{"role": "user", "content": "new"}]}
    with pytest.raises(ReplayMiss):
        transport.handle_request(request_of(other))
    assert tally.needed == [request_key(other)]


def test_a_live_request_past_the_cap_is_not_sent(tmp_path):
    tally = ev.Tally(cap=0.05, spent=0.045)
    transport = ev.EvalTransport(Cassette(tmp_path), tally, live=True, worst=0.01)
    with pytest.raises(ev.CapReached):
        transport.handle_request(request_of({"model": "m", "messages": []}))
    assert tally.capped and tally.spent == 0.045


def test_the_live_mode_needs_record_mode(monkeypatch, tmp_path):
    monkeypatch.setenv("MODEL_MODE", "replay")
    with pytest.raises(SystemExit):
        ev.settings_for(True, tmp_path)


def test_the_eval_recordings_are_outside_the_tests_recordings():
    recorded = Path(__file__).parent / "fixtures" / "recorded"
    assert recorded not in ev.EVAL_DIR.parents and ev.EVAL_DIR != recorded
    assert ev.GAMES.parent == ev.EVAL_DIR
