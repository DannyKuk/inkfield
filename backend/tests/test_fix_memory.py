"""The fix memory: records made by code, a store that embeds with its own vectors, errors that never
stop a run. No model is loaded or downloaded: a fake embedder and a temp folder."""

import hashlib
import json
import logging
import math
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from app.fixes.actions import parse_actions
from app.layout import Layout
from app.memory import record
from app.memory.fix_text import fix_line
from app.memory.problem import Roles, cause_tags, problem_of
from app.memory.service import FixMemory
from app.memory.store import FixStore
from app.rules.base import check

FIXTURES = Path(__file__).parent / "fixtures"
PAPER = Layout.model_validate_json((FIXTURES / "paper-sketch.layout.json").read_text())
NO_COVER_A = Layout.model_validate_json((FIXTURES / "planted-no-cover-a.layout.json").read_text())
X_NEAR_B = Layout.model_validate_json((FIXTURES / "planted-x-near-b.layout.json").read_text())
DIM = 8


class FakeEmbedder:
    """A fixed vector per text; keeps what it was asked."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.asked += texts
        out = []
        for text in texts:
            raw = hashlib.sha256(text.encode()).digest()[:DIM]
            norm = math.sqrt(sum(b * b for b in raw))
            out.append([b / norm for b in raw])
        return out


@pytest.fixture(autouse=True)
def chroma_cannot_embed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Chroma embeds a record that comes without a vector with its own MiniLM (a download)."""
    from chromadb.utils.embedding_functions import onnx_mini_lm_l6_v2

    def refuse(self, *args, **kwargs):
        raise AssertionError("Chroma embedded a record by itself")

    monkeypatch.setattr(onnx_mini_lm_l6_v2.ONNXMiniLM_L6_V2, "__call__", refuse)


def report_of(layout: Layout) -> dict[str, Any]:
    return {"rules": [r.to_dict() for r in check(layout)]}


def play(share: float, normal: float | None = None, swapped: float | None = None) -> dict:
    side = lambda rate: {"a_win_rate": share if rate is None else rate}  # noqa: E731
    return {"normal": side(normal), "swapped": side(swapped), "spawn_a_win_rate": share}


def card(layout: Layout, actions: list[dict], round_no: int, normal: float = 0.5) -> dict:
    parse_actions(round_no, actions)
    return {
        "id": "option_1",
        "cost": 3.0,
        "actions": actions,
        "normal": {"a_win_rate": normal},
        "swapped": {"a_win_rate": 0.5},
    }


def pending_for(layout: Layout, share: float, actions: list[dict], round_no: int = 3) -> dict:
    return record.begin(
        run_id="run1",
        pass_no=0,
        round_no=round_no,
        first_layout=layout.model_dump(mode="json"),
        layout=layout.model_dump(mode="json"),
        check=report_of(layout),
        playtest=play(share),
        card=card(layout, actions, round_no),
        version=2,
    )


COVERS = [
    {"action": "add_cover", "centre": [14, 20], "size": [1.6, 1.6], "height": "low"},
    {"action": "add_cover", "centre": [5, 29], "size": [1.6, 1.6], "height": "low"},
]


# -- the problem: numbers and cause tags --------------------------------------------------------


@pytest.mark.parametrize(
    ("layout", "share", "tags"),
    [
        (NO_COVER_A, 0.2, ["cover_with_winner"]),  # no cover on the losing side, 8 on the winner's
        (NO_COVER_A, 0.8, ["unfair_other"]),  # the mirror: the loser has the cover
        (X_NEAR_B, 0.2, ["x_nearer_winner"]),  # X is nearer the winner (spawn B)
        (X_NEAR_B, 0.5, []),  # a fair play has no side cause
        (PAPER, 0.5, ["rule_1", "rule_2", "rule_3", "rule_5", "rule_9"]),
    ],
)
def test_cause_tags_of_a_problem(layout: Layout, share: float, tags: list[str]) -> None:
    assert problem_of(layout, report_of(layout), play(share), 3)["tags"] == tags


def test_side_causes_come_from_rule_11_walks_and_cover_counts() -> None:
    cover = {"A": {"low": 0, "full": 0}, "B": {"low": 1, "full": 1}}
    walks = {"A": 30.0, "B": 27.0}  # the loser (A) walks further
    assert cause_tags([], "A", True, cover, walks, False) == ["cover_with_winner"]  # rule 11 holds
    assert cause_tags([], "A", True, cover, walks, True) == ["x_nearer_winner", "cover_with_winner"]
    assert cause_tags([], "B", True, cover, walks, True) == ["unfair_other"]  # B walks less
    cover["B"]["full"] = 0  # one cover more is not two
    assert cause_tags([], "A", True, cover, walks, True) == ["x_nearer_winner"]
    assert cause_tags([3], None, True, cover, walks, True) == ["rule_3", "unfair_other"]
    assert cause_tags([3], "A", False, cover, walks, True) == ["rule_3"]  # a fair play: no side


def mirror(layout: Layout) -> Layout:
    """Left to right, with the spawn letters swapped."""
    flip = lambda p: [layout.size_m[0] - p[0], p[1]]  # noqa: E731
    data = layout.model_dump(mode="json")
    m = data["markers"]
    data["markers"] = {
        "spawn_a": flip(m["spawn_b"]),
        "spawn_b": flip(m["spawn_a"]),
        "objective": flip(m["objective"]),
    }
    data["covers"] = [{**c, "points": [flip(p) for p in c["points"]]} for c in data["covers"]]
    data["walls"] = [{"a": flip(w["a"]), "b": flip(w["b"])} for w in data["walls"]]
    return Layout.model_validate(data)


def test_a_mirrored_problem_reads_the_same() -> None:
    a = problem_of(NO_COVER_A, report_of(NO_COVER_A), play(0.2), 3)
    assert a["text"] == (
        "Round 3, 60 x 40 m: the losing side won 20% (far); cover by side: the losing side none, "
        "the winning side 8 low; X is about as near for both sides; no must rule failed."
    )
    mirrored = mirror(NO_COVER_A)
    b = problem_of(mirrored, report_of(mirrored), play(0.8), 3)  # now spawn B is the one without
    assert (a["losing_side"], b["losing_side"]) == ("A", "B")
    assert a["walk_to_x_m"]["A"] != b["walk_to_x_m"]["B"]  # the grid sees a cell's difference...
    assert b["text"] == a["text"] and b["tags"] == a["tags"]  # ...the line does not


def test_the_line_says_which_side_x_is_nearer_when_rule_11_fails() -> None:
    a = problem_of(X_NEAR_B, report_of(X_NEAR_B), play(0.2), 3)
    assert "the winning side 3 full; X is nearer the winning side;" in a["text"]
    mirrored = mirror(X_NEAR_B)
    b = problem_of(mirrored, report_of(mirrored), play(0.8), 3)
    assert b["text"] == a["text"]
    fair = problem_of(X_NEAR_B, report_of(X_NEAR_B), play(0.5), 3)["text"]
    assert "X is nearer spawn B;" in fair


def test_a_failing_rule_reads_with_its_numbers_and_a_fair_play_by_spawn() -> None:
    text = problem_of(PAPER, report_of(PAPER), play(0.5), 1)["text"]
    assert text.startswith("Round 1, 80 x 60 m: the play is fair (spawn A won 50%); cover by side")
    assert "spawn A 1 low, spawn B 1 low; X is nearer spawn B;" in text
    assert "rule 3 (0 s against 5 s)" in text


# -- the fix in words ---------------------------------------------------------------------------


def line(layout: Layout, round_no: int, actions: list[dict], share: float | None = 0.2) -> str:
    rep = report_of(layout)
    roles = Roles(None if share is None else problem_of(layout, rep, play(share), 3)["losing_side"])
    return fix_line(layout, parse_actions(round_no, actions), rep, roles)


def test_covers_are_told_in_role_words_and_distances() -> None:
    assert line(NO_COVER_A, 3, COVERS) == (
        "add 2 low covers 1.6 x 1.6 m, 9 m from the losing side's spawn"
    )
    assert line(NO_COVER_A, 3, COVERS, share=None).endswith("9 m from spawn A")
    near_x = {**COVERS[0], "centre": [30, 24]}
    assert line(NO_COVER_A, 3, [COVERS[0], near_x]) == (
        "add 2 low covers 1.6 x 1.6 m: 9 m from the losing side's spawn; 4 m from X"
    )


def test_a_move_says_how_far_and_which_way_to_the_losing_side() -> None:
    to = {"action": "move_objective", "to": [22, 20]}
    assert line(NO_COVER_A, 2, [to]) == "move X 8 m, 8 m nearer the losing side's spawn"
    assert (
        line(NO_COVER_A, 2, [to], share=0.8)
        == "move X 8 m, 8 m farther from the losing side's spawn"
    )
    spawn = {"action": "move_spawn", "spawn": "b", "to": [57.7, 20]}
    assert line(NO_COVER_A, 1, [spawn], share=0.8) == (
        "move the losing side's spawn 2.7 m, 2.7 m farther from the winning side's spawn"
    )


def test_a_shape_near_a_failing_rules_spot_is_named_by_it() -> None:
    shrink = {"action": "resize_cover", "index": 1, "factor": 0.5}
    assert line(PAPER, 3, [shrink], share=0.5) == (
        "shrink a low cover beside the narrow passage to 50%"
    )
    far_one = {"action": "resize_cover", "index": 0, "factor": 0.7}
    assert line(PAPER, 3, [far_one], share=0.5) == "shrink a low cover 8.8 m from spawn A to 70%"


def test_a_line_has_no_coordinates_and_no_indices() -> None:
    actions = [
        {"action": "move_cover", "index": 1, "by": [-1, 2]},
        {"action": "set_cover_height", "index": 0, "height": "full"},
        {"action": "add_cover", "points": [[30, 22], [32, 22], [31, 24]], "height": "full"},
    ]
    text = line(PAPER, 3, actions, share=0.5)
    assert "(" not in text and "cover 0" not in text and "cover 1" not in text
    gap = {"action": "open_gap", "index": 4, "at_m": 3, "width_m": 2}
    walls = line(PAPER, 4, [{"action": "remove_wall", "index": 2}, gap], share=0.5)
    assert "wall 2" not in walls and "wall 4" not in walls and "(" not in walls


# -- the record: what happened after ------------------------------------------------------------


def finished(layout: Layout, before: float, after: float, after_check: dict | None = None) -> dict:
    pending = pending_for(layout, before, COVERS)
    return record.finish(pending, after_check or report_of(layout), play(after))


def test_a_fix_that_made_the_play_fair_helped_and_cured_the_side_cause() -> None:
    rec = finished(NO_COVER_A, 0.2, 0.5)
    out = rec["outcome"]
    assert (out["misses_before"], out["misses_after"]) == (2, 0)
    assert (out["helped"], out["goal_met"], out["fixed_tags"]) == (
        True,
        True,
        ["cover_with_winner"],
    )
    assert rec["id"] == "run1:0:3" and rec["round"] == 3 and rec["map_size_m"] == [60, 40]
    assert rec["problem"]["tags"] == ["cover_with_winner"]
    assert rec["fix"]["kinds"] == ["add_cover"] and rec["fix"]["cost"] == 3.0
    assert rec["fix"]["retest"] == {"normal": 0.5, "swapped": 0.5}


@pytest.mark.parametrize(
    ("before", "after", "helped", "fixed"),
    [
        (0.2, 0.3, True, ["cover_with_winner"]),  # 30 to 20 points: as many misses, much fairer
        (0.2, 0.37, True, ["cover_with_winner"]),  # far (2 misses) to unfair (1)
        (0.35, 0.38, True, ["cover_with_winner"]),  # exactly 3 points fairer
        (0.35, 0.37, False, []),  # 2 points fairer is not enough
        (0.3, 0.2, False, []),  # worse
    ],
)
def test_helped_is_the_card_rule_measured_after_the_fix(
    before: float, after: float, helped: bool, fixed: list[str]
) -> None:
    out = finished(NO_COVER_A, before, after)["outcome"]
    assert (out["helped"], out["fixed_tags"]) == (helped, fixed)


def test_a_rule_that_passes_after_the_fix_is_a_fixed_tag() -> None:
    rules = report_of(PAPER)["rules"]
    cured = {"rules": [{**r, "passed": True} if r["id"] in (3, 9) else r for r in rules]}
    pending = pending_for(PAPER, 0.5, [{"action": "move_spawn", "spawn": "b", "to": [50, 20]}], 1)
    out = record.finish(pending, cured, play(0.5))["outcome"]
    assert out["fixed_tags"] == ["rule_3", "rule_9"]
    assert out["failing_must"] == [1, 2, 5] and (out["misses_before"], out["misses_after"]) == (
        5,
        3,
    )
    assert out["helped"] is True


def test_the_map_id_is_the_as_drawn_layout_and_the_id_names_run_pass_and_round() -> None:
    drawn = PAPER.model_dump(mode="json")
    assert record.map_id(drawn) == record.map_id(json.loads(json.dumps(drawn)))
    assert record.map_id(drawn) != record.map_id(NO_COVER_A.model_dump(mode="json"))
    assert record.record_id("r", 1, 2) == "r:1:2"


# -- the store ----------------------------------------------------------------------------------


@pytest.fixture
def embedder() -> FakeEmbedder:
    return FakeEmbedder()


@pytest.fixture
def store(tmp_path: Path, embedder: FakeEmbedder) -> FixStore:
    return FixStore(tmp_path / "fix-memory", embedder)


def sample(run_id: str = "run1", after: float = 0.5) -> dict:
    pending = {**pending_for(NO_COVER_A, 0.2, COVERS), "run_id": run_id, "id": f"{run_id}:0:3"}
    return record.finish(pending, report_of(NO_COVER_A), play(after))


def test_the_store_gives_chroma_its_own_vector(store: FixStore, embedder: FakeEmbedder) -> None:
    rec = sample()
    store.upsert(rec)
    assert embedder.asked == [rec["problem"]["text"]]  # embedded here, once, from the problem text
    held = store._open().get(ids=[rec["id"]], include=["embeddings", "documents"])
    expected = embedder.embed([rec["problem"]["text"]])[0]
    assert held["embeddings"][0].tolist() == pytest.approx(expected, abs=1e-5)
    assert len(held["embeddings"][0]) == DIM  # not MiniLM's 384
    assert held["documents"] == [rec["problem"]["text"]]


def test_a_record_added_without_a_vector_is_caught(store: FixStore) -> None:
    """The guard of these tests: Chroma would embed by itself, and the fixture makes it fail."""
    with pytest.raises(AssertionError, match="embedded a record by itself"):
        store._open().upsert(ids=["x"], documents=["no vector"], metadatas=[{"k": True}])


def test_a_second_write_of_the_same_card_replaces_it(store: FixStore) -> None:
    store.upsert(sample(after=0.3))
    store.upsert(sample(after=0.5))
    assert store.count() == 1
    assert store.get("run1:0:3")["outcome"]["shares"]["pooled"] == 0.5
    store.upsert(sample(run_id="run2"))
    assert store.count() == 2


def test_a_record_reads_back_whole_and_its_tags_can_be_filtered(store: FixStore) -> None:
    rec = sample()
    store.upsert(rec)
    assert store.get(rec["id"]) == json.loads(json.dumps(rec))
    assert store.get("nothing") is None
    where = {"$and": [{"helped": True}, {"fixed_cover_with_winner": True}, {"round": 3}]}
    assert store._open().get(where=where)["ids"] == [rec["id"]]
    assert store._open().get(where={"cause_rule_3": True})["ids"] == []


def test_the_store_lives_in_its_folder_and_is_there_after_a_restart(
    tmp_path: Path, embedder: FakeEmbedder
) -> None:
    FixStore(tmp_path / "fix-memory", embedder).upsert(sample())
    assert any((tmp_path / "fix-memory").iterdir())
    assert FixStore(tmp_path / "fix-memory", FakeEmbedder()).count() == 1


# -- the service: it never stops a run ----------------------------------------------------------


def known(layout: Layout = NO_COVER_A) -> dict:
    return dict(
        run_id="run1",
        pass_no=0,
        round_no=3,
        first_layout=layout.model_dump(mode="json"),
        layout=layout.model_dump(mode="json"),
        check=report_of(layout),
        playtest=play(0.2),
        card=card(layout, COVERS, 3),
        version=2,
    )


def test_the_model_loads_at_the_first_store_not_before(tmp_path: Path) -> None:
    made: list[FakeEmbedder] = []
    memory = FixMemory(tmp_path / "m", lambda: made.append(FakeEmbedder()) or made[-1])
    pending = memory.begin(**known())
    assert pending is not None and made == []
    assert memory.keep(pending, report_of(NO_COVER_A), play(0.5)) is True
    assert memory.keep(pending, report_of(NO_COVER_A), play(0.5)) is True
    assert len(made) == 1 and FixStore(tmp_path / "m", FakeEmbedder()).count() == 1


def test_a_store_error_is_logged_and_the_run_goes_on(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    class Broken(FakeEmbedder):
        def embed(self, texts: list[str]) -> list[list[float]]:
            raise RuntimeError("disk full")

    memory = FixMemory(tmp_path / "m", Broken)
    pending = memory.begin(**known())
    with caplog.at_level(logging.WARNING, logger="app.memory"):
        assert memory.keep(pending, report_of(NO_COVER_A), play(0.5)) is False
    assert "run1:0:3 not stored (RuntimeError: disk full)" in caplog.text


def test_numbers_that_cannot_be_made_are_logged_and_give_no_record(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    memory = FixMemory(tmp_path / "m", FakeEmbedder)
    with caplog.at_level(logging.WARNING, logger="app.memory"):
        assert memory.begin(**{**known(), "card": {"actions": [{"action": "nope"}]}}) is None
    assert "no record made" in caplog.text


def test_without_the_model_memory_is_off_with_one_log_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from app.memory import service
    from app.memory.embedder import ModelMissing

    def missing():
        raise ModelMissing("BAAI/bge-m3 is not fetched")

    monkeypatch.setattr(service, "cached_folder", missing)
    memory = FixMemory(tmp_path / "m")
    with caplog.at_level(logging.INFO, logger="app.memory"):
        assert memory.begin(**known()) is None
        assert memory.begin(**known()) is None
        assert memory.keep({"id": "run1:0:3"}, {}, {}) is False
        asked = dict(run_id="n", round_no=3, layout=NO_COVER_A.model_dump(mode="json"))
        assert memory.similar(**asked, check=report_of(NO_COVER_A), playtest=play(0.2)) == []
    said = [r.getMessage() for r in caplog.records if r.name.startswith("app.memory")]
    assert said == [
        "fix memory is off: BAAI/bge-m3 is not fetched (python -m scripts.fetch_bge_m3)"
    ]
    assert not (tmp_path / "m").exists() and not memory.enabled


def test_memory_is_off_by_setting_and_for_stub_fix_rounds(tmp_path: Path) -> None:
    from app.settings import Settings

    def memory(**given: str) -> FixMemory:
        return FixMemory.from_settings(Settings(_env_file=None, data_dir=tmp_path, **given))

    assert not memory(fix_rounds="luna", fix_memory="off").enabled
    assert not memory(fix_rounds="stub", fix_memory="on").enabled  # a fixture card is no fix
    on = memory(fix_rounds="luna", fix_memory="on")
    assert on.enabled and on.store_dir == tmp_path.resolve() / "fix-memory"


def test_two_runs_reaching_the_first_embedding_together_load_the_model_once(
    tmp_path: Path,
) -> None:
    made: list[FakeEmbedder] = []

    def slow() -> FakeEmbedder:
        time.sleep(0.2)  # long enough for the second thread to arrive
        made.append(FakeEmbedder())
        return made[-1]

    from app.memory.service import _Lazy

    lazy = _Lazy(slow, lambda: None)
    start = threading.Barrier(2)

    def go() -> None:
        start.wait()
        lazy.embed(["a problem"])

    threads = [threading.Thread(target=go) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(made) == 1
