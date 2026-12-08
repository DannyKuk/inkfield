"""The fix-memory eval's own parts, with no model and no bge-m3: mirroring, the two memories, the
transport's replay, miss and cap, and the seed store on a fake embedder."""

import json
from pathlib import Path

import httpx
import pytest

from app.layout import Layout
from app.llm.recording import Cassette, RecordingLeak, ReplayMiss, request_key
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


def request_of(body: dict) -> httpx.Request:
    return httpx.Request("POST", "https://x.test/chat", content=json.dumps(body).encode())


NEW = {"model": "openai/gpt-6-luna", "messages": [{"role": "user", "content": "new"}]}


def answer(cost: float | None = 0.002) -> dict:
    usage = {} if cost is None else {"cost": cost}
    return {"choices": [{"message": {"role": "assistant", "content": "ok"}}], "usage": usage}


class Inner(httpx.BaseTransport):
    """What the provider says; counts the requests it gets."""

    def __init__(self, status: int = 200, body: dict | None = None) -> None:
        self.status, self.body, self.sent = status, body if body is not None else answer(), 0

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.sent += 1
        return httpx.Response(self.status, json=self.body, request=request)


def keep(folder: Path, body: dict, status: int = 200, cost: float | None = 0.002) -> None:
    usage = {} if cost is None else {"cost": cost}
    Cassette(folder).put(
        {
            "key": request_key(body),
            "model": body["model"],
            "seconds": 1.5,
            "usage": usage,
            "http": {"status": status, "request": {"path": "/chat", "body": body}, "response": {}},
        }
    )


def test_a_recorded_request_replays_and_a_missing_one_is_noted_not_sent(tmp_path):
    keep(tmp_path, {"model": "m", "messages": []})
    tally = ev.Tally(cap=0.25)
    transport = ev.EvalTransport(Cassette(tmp_path), tally, live=False, worst=0.01, inner=Inner())
    transport.handle_request(request_of({"model": "m", "messages": []}))
    assert tally.spent == 0.0 and tally.needed == [] and tally.seconds[("", 0)] == 1.5
    with pytest.raises(ReplayMiss):
        transport.handle_request(request_of(NEW))
    assert tally.needed == [request_key(NEW)] and transport.inner.sent == 0


def test_a_live_request_past_the_cap_is_not_sent(tmp_path):
    tally = ev.Tally(cap=0.05, prior=0.045)
    inner = Inner()
    transport = ev.EvalTransport(Cassette(tmp_path), tally, live=True, worst=0.01, inner=inner)
    with pytest.raises(ev.CapReached):
        transport.handle_request(request_of(NEW))
    assert tally.capped and tally.spent == 0.045 and inner.sent == 0


def test_a_live_answer_is_saved_counted_and_then_replayed(tmp_path):
    tally, inner = ev.Tally(cap=0.25), Inner()
    transport = ev.EvalTransport(Cassette(tmp_path), tally, live=True, worst=0.01, inner=inner)
    transport.handle_request(request_of(NEW))
    assert tally.spent == pytest.approx(0.002) and inner.sent == 1
    transport.handle_request(request_of(NEW))  # the same request again is not paid for
    assert tally.spent == pytest.approx(0.002) and inner.sent == 1


@pytest.mark.parametrize("status", [429, 500, 503])
def test_an_error_answer_is_not_saved(tmp_path, status):
    tally, inner = ev.Tally(cap=0.25), Inner(status, {"error": "busy"})
    tally.label = "m/on/1"
    transport = ev.EvalTransport(Cassette(tmp_path), tally, live=True, worst=0.01, inner=inner)
    assert transport.handle_request(request_of(NEW)).status_code == status
    assert list(tmp_path.rglob("*.json")) == [] and tally.spent == 0.0
    assert tally.sent == {"m/on/1": 1}  # sent, so the run is live


@pytest.mark.parametrize(
    ("body", "billed"),
    [
        ({"error": {"message": "provider down", "code": 502}}, 0.0),  # no choices, no bill
        ({**answer(), "error": {"message": "rate limited"}}, 0.002),  # choices, an error, a bill
        ({"usage": {"cost": 0.002}}, 0.002),  # no choices, a bill
    ],
)
def test_an_error_object_in_a_200_is_not_saved_but_its_bill_counts(tmp_path, body, billed):
    ledger = tmp_path / ev.UNSAVED
    tally, inner = ev.Tally(cap=0.25), Inner(200, body)
    transport = ev.EvalTransport(
        Cassette(tmp_path), tally, live=True, worst=0.01, inner=inner, ledger=ledger
    )
    transport.handle_request(request_of(NEW))
    assert list(tmp_path.rglob("*.json")) == [] and not tally.stopped
    assert tally.spent == pytest.approx(billed)
    assert ev.paid_before(tmp_path, strict=True) == pytest.approx(billed)  # the next run sees it
    assert ledger.is_file() == bool(billed)


def test_a_paid_answer_that_cannot_be_saved_is_counted_and_written_to_the_ledger(tmp_path, capsys):
    ledger = tmp_path / ev.UNSAVED
    leaky = {**answer(0.002), "note": "sk-secret-value"}
    tally, inner = ev.Tally(cap=0.25), Inner(200, leaky)
    cassette = Cassette(tmp_path, ["sk-secret-value"])
    transport = ev.EvalTransport(cassette, tally, live=True, worst=0.01, inner=inner, ledger=ledger)
    with pytest.raises(RecordingLeak):
        transport.handle_request(request_of(NEW))
    assert tally.spent == pytest.approx(0.002) and tally.stopped and "not be saved" in tally.broken
    assert list(tmp_path.rglob("*.json")) == []
    assert "live request: $0.002000" in capsys.readouterr().out  # said before the save
    assert json.loads(ledger.read_text())["cost"] == 0.002
    assert ev.paid_before(tmp_path, strict=True) == pytest.approx(0.002)
    assert "sk-secret-value" not in ledger.read_text()


def test_an_error_answer_already_recorded_is_not_replayed(tmp_path):
    keep(tmp_path, NEW, status=429, cost=None)
    replay = ev.EvalTransport(Cassette(tmp_path), ev.Tally(cap=1), False, 0.01, inner=Inner())
    with pytest.raises(ReplayMiss):
        replay.handle_request(request_of(NEW))
    live = ev.EvalTransport(Cassette(tmp_path), ev.Tally(cap=1), True, 0.01, inner=Inner())
    live.handle_request(request_of(NEW))  # asked again, and now the good answer is kept
    assert Cassette(tmp_path).get(request_key(NEW))["http"]["status"] == 200


def test_a_paid_answer_without_a_cost_stops_the_eval(tmp_path):
    tally, inner = ev.Tally(cap=0.25), Inner(body=answer(cost=None))
    transport = ev.EvalTransport(Cassette(tmp_path), tally, live=True, worst=0.01, inner=inner)
    with pytest.raises(ev.CostMissing):
        transport.handle_request(request_of(NEW))
    assert tally.stopped and "usage.cost" in tally.broken
    other = {**NEW, "messages": []}
    with pytest.raises(ev.CostMissing):
        transport.handle_request(request_of(other))
    assert inner.sent == 1  # nothing more is sent


def test_what_earlier_invocations_paid_counts_against_the_cap(tmp_path):
    keep(tmp_path / "rep1", NEW, cost=0.1)
    keep(tmp_path / "rep2", {**NEW, "messages": []}, cost=0.12)
    keep(tmp_path / "rep2", {**NEW, "messages": [1]}, status=429, cost=0.5)  # an error: free
    assert ev.paid_before(tmp_path, strict=True) == pytest.approx(0.22)
    assert ev.paid_before(tmp_path / "none", strict=True) == 0.0
    keep(tmp_path / "rep3", {**NEW, "messages": [2]}, cost=None)
    with pytest.raises(RuntimeError, match="usage.cost"):
        ev.paid_before(tmp_path, strict=True)
    assert ev.paid_before(tmp_path, strict=False) == pytest.approx(0.22)


def test_the_live_mode_needs_record_mode(monkeypatch, tmp_path):
    monkeypatch.setenv("MODEL_MODE", "replay")
    with pytest.raises(SystemExit):
        ev.settings_for(True, tmp_path)


def test_the_live_settings_pin_luna_and_no_scene_dressing(monkeypatch, tmp_path):
    monkeypatch.setenv("MODEL_MODE", "record")
    monkeypatch.setenv("SCENE_DRESSING", "luna")
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("MODEL", "some/other-model")
    settings = ev.settings_for(True, tmp_path)
    assert settings.model_mode == "record" and settings.recordings_dir == tmp_path
    assert (settings.scene_dressing, settings.llm_provider) == ("off", "openrouter")
    assert settings.model == "openai/gpt-6-luna"


def test_the_eval_recordings_are_outside_the_tests_recordings():
    recorded = Path(__file__).parent / "fixtures" / "recorded"
    assert recorded not in ev.EVAL_DIR.parents and ev.EVAL_DIR != recorded
    assert ev.GAMES.parent == ev.EVAL_DIR
