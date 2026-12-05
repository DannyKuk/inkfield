"""Which past fixes are shown: nine example problems, recomputed from records made by code, on a
temp store and a fake embedder (no model is loaded or fetched)."""

import logging
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple

import pytest

from app.fixes.answer import RoundLimits, fix_round_prompt
from app.layout import Layout
from app.memory import lookup, record
from app.memory.problem import problem_of
from app.memory.service import FixMemory
from app.memory.store import FixStore
from tests import test_fix_memory as units
from tests.test_fix_memory import NO_COVER_A, PAPER, X_NEAR_B, FakeEmbedder, card, mirror, play

chroma_cannot_embed = units.chroma_cannot_embed
NO_COVER_B = mirror(NO_COVER_A)
NOW = datetime(2026, 12, 2, tzinfo=UTC)
MAPS = {"P": PAPER, "N": NO_COVER_A, "X": X_NEAR_B}


def checked(layout: Layout, failing: Sequence[int]) -> dict[str, Any]:
    """The layout's real check with exactly these must rules failing."""
    rules = units.report_of(layout)["rules"]
    return {
        "rules": [
            {**r, "passed": r["id"] not in failing} if r["kind"] == "must" else r for r in rules
        ]
    }


class Fix(NamedTuple):
    """An approved fix as the table lists it: shares are the pooled spawn A win rate, in %."""

    name: str
    round: int
    before: tuple[Sequence[int], float]  # failing must rules, share
    actions: list[dict[str, Any]]
    after: tuple[Sequence[int], float]


def add(x: float, y: float, side: float, height: str = "low") -> dict[str, Any]:
    return {"action": "add_cover", "centre": [x, y], "size": [side, side], "height": height}


def move_x(to_x: float) -> dict[str, Any]:
    return {"action": "move_objective", "to": [to_x, 34 if to_x > 30 else 20]}


def spawn(which: str, x: float, y: float) -> dict[str, Any]:
    return {"action": "move_spawn", "spawn": which, "to": [x, y]}


def spawn_b_away(to_x: float) -> dict[str, Any]:
    return spawn("b", to_x, 18.7)


def wall(to_x: float, to_y: float) -> dict[str, Any]:
    return {"action": "add_wall", "a": [20, 28], "b": [to_x, to_y]}


def shrink(factor: float) -> dict[str, Any]:
    return {"action": "resize_cover", "index": 1, "factor": factor}


FIXES = [  # newest first; names are map, prompt version, round
    Fix("N-now-3", 3, ([], 9.6), [add(14, 20, 1.6), add(5, 29, 1.6), add(30, 24, 2)], ([], 29.5)),
    Fix("N-4k-3", 3, ([], 31.9), [add(14, 20, 1.3), add(5, 29, 1.6)], ([], 47.5)),
    Fix("N-v2-3", 3, ([], 31.9), [add(14, 20, 2), add(5, 29, 2), add(9, 24, 2)], ([], 54.6)),
    Fix("N-v1-3", 3, ([], 16.2), [add(14, 20, 2.4, "full")], ([], 23.1)),
    Fix("N-v2-1", 1, ([], 16.2), [spawn("b", 52.3, 20)], ([], 31.9)),
    Fix("N-4k-1", 1, ([], 16.8), [spawn("b", 52.3, 20)], ([], 31.9)),
    Fix("N-bx-1", 1, ([], 14.4), [spawn("b", 52.8, 20)], ([], 19.4)),
    Fix("X-now-1", 1, ([], 16.2), [spawn("a", 6.8, 20)], ([], 40.1)),
    Fix("X-now-2", 2, ([], 40.1), [move_x(43.5)], ([], 48.5)),
    Fix("X-4k-2", 2, ([], 30.7), [move_x(42.2)], ([], 48.9)),
    Fix("X-v2-2", 2, ([], 31.5), [move_x(42.8)], ([], 51.4)),
    Fix("X-v1-2", 2, ([], 33.4), [move_x(43.1)], ([], 51.8)),
    Fix("P-now-3", 3, ([1, 2, 3, 5, 9], 49.8), [shrink(0.5)], ([1, 2, 3, 5], 51.2)),
    Fix("P-scr-3", 3, ([3, 9], 50.0), [shrink(0.6)], ([3], 49.2)),
    Fix("P-4k-3", 3, ([3, 9], 49.1), [shrink(0.7)], ([3], 49.0)),
    Fix("P-v2-3", 3, ([3, 9], 48.5), [add(20, 29, 2, "full")], ([9], 47.3)),
    Fix(
        "P-bx-3",
        3,
        ([3, 9], 81.9),
        [add(20, 29, 2, "full"), add(44, 21, 2, "full"), add(42, 27, 1.6)],
        ([9], 51.2),
    ),
    Fix("P-v1-3", 3, ([3, 9], 49.9), [add(40, 25, 2), shrink(0.5)], ([3], 44.1)),
    Fix("P-bx-1", 1, ([1, 2, 3, 5, 9], 49.8), [spawn("a", 9, 25.9)], ([3, 5, 9], 22.9)),
    Fix("P-v1-1", 1, ([1, 2, 3, 5, 9], 52.5), [spawn_b_away(58)], ([3, 9], 49.9)),
    Fix("P-4k-1", 1, ([1, 2, 3, 5, 9], 51.9), [spawn_b_away(55)], ([3, 9], 49.1)),
    Fix("P-v2-1", 1, ([1, 2, 3, 5, 9], 52.5), [spawn_b_away(59)], ([3, 9], 46.8)),
    Fix("P-scr-1", 1, ([1, 2, 3, 5, 9], 49.8), [spawn_b_away(60)], ([3, 9], 21.9)),
    Fix("P-scr-2", 2, ([3, 9], 21.9), [move_x(41.4)], ([3, 9], 50.0)),
    Fix("P-bx-2", 2, ([3, 5, 9], 22.9), [move_x(31.8)], ([3, 9], 81.9)),
    Fix("P-v2-2", 2, ([3, 9], 46.8), [move_x(43.5)], ([3, 9], 48.5)),
    Fix(
        "P-4k-4", 4, ([3], 49.0), [wall(26, 29), {"action": "remove_wall", "index": 2}], ([], 51.1)
    ),
    Fix("P-v1-4", 4, ([3], 46.0), [wall(25, 28)], ([3], 50.0)),
]


def record_of(index: int, fix: Fix) -> dict[str, Any]:
    layout = MAPS[fix.name[0]]
    drawn = layout.model_dump(mode="json")
    pending = record.begin(
        run_id=fix.name,
        pass_no=0,
        round_no=fix.round,
        first_layout=drawn,
        layout=drawn,
        check=checked(layout, fix.before[0]),
        playtest=play(fix.before[1] / 100),
        card=card(layout, fix.actions, fix.round),
        version=2,
    )
    after = record.finish(
        pending,
        checked(layout, fix.after[0]),
        play(fix.after[1] / 100),
        now=NOW - timedelta(days=index),
    )
    return after


@pytest.fixture(scope="module")
def records() -> dict[str, dict[str, Any]]:
    return {fix.name: record_of(i, fix) for i, fix in enumerate(FIXES)}


@pytest.fixture
def store(tmp_path: Path, records: dict[str, dict[str, Any]]) -> FixStore:
    found = FixStore(tmp_path / "fix-memory", FakeEmbedder())
    for rec in records.values():
        found.upsert(rec)
    return found


def shown(
    store: FixStore,
    layout: Layout,
    must: Sequence[int],
    share: float,
    round_no: int,
    exclude: Sequence[str] = (),
    run_id: str = "now",
) -> list[str]:
    problem = problem_of(layout, checked(layout, must), play(share / 100), round_no)
    return [r["run_id"] for r in lookup.pick(store, problem, round_no, run_id, exclude)]


def test_a_map_without_cover_on_b_gets_the_cover_fixes_ranked_by_what_they_cured(store) -> None:
    got = shown(store, NO_COVER_B, [], 88.0, 3)
    # A fourth fix matched (v1's full cover, the smallest gain) but only three are shown; the
    # paper round 3 fixes cured rules 3 and 9, not the cover cause.
    assert got == ["N-4k-3", "N-v2-3", "N-now-3"]
    assert (
        lookup.ranked(store, problem_for(NO_COVER_B, [], 88.0, 3), store.helped(3, "now"))[3][
            "run_id"
        ]
        == "N-v1-3"
    )


def problem_for(layout: Layout, must: Sequence[int], share: float, round_no: int) -> dict:
    return problem_of(layout, checked(layout, must), play(share / 100), round_no)


def test_x_near_the_winner_gets_the_best_of_the_x_moves_only(store) -> None:
    # Four X moves and paper's P-scr-2 are one kind of fix: the best-ranked one is shown. Round 1
    # spawn moves are another round.
    assert shown(store, X_NEAR_B, [], 38.0, 2) == ["X-4k-2"]


def test_paper_round_3_gets_one_fix_for_each_rule_and_the_far_play_comes_last(store) -> None:
    # The shrink that cured rule 9 (three records are one kind), the cover along the screen that
    # cured rule 3, and the covers whose problem was also a far play. v1's shrink played worse
    # after approval and is never shown.
    assert shown(store, PAPER, [3, 9], 49.0, 3) == ["P-4k-3", "P-v2-3", "P-bx-3"]


def test_paper_round_1_gets_one_spawn_move_and_never_the_one_that_did_not_help(store) -> None:
    assert shown(store, PAPER, [1, 2, 3, 5, 9], 50.0, 1) == ["P-v1-1"]


def test_a_fix_that_did_not_help_is_stored_but_not_a_candidate(
    store, records: dict[str, dict[str, Any]]
) -> None:
    for name in ("P-bx-1", "P-v2-2", "P-v1-3"):
        assert records[name]["outcome"]["helped"] is False
        assert name not in {r["run_id"] for r in store.helped(records[name]["round"], "now")}
    assert store.count() == len(FIXES)


def test_rule_3_alone_in_round_4_finds_the_wall_not_round_3s_cover(store) -> None:
    # P-v2-3 cured rule 3 in round 3 (another round); P-v1-4 cured nothing.
    assert shown(store, PAPER, [3], 49.0, 4) == ["P-4k-4"]


def test_a_problem_no_past_fix_cured_finds_nothing(store) -> None:
    assert shown(store, PAPER, [10], 50.0, 1) == []


def test_no_cover_on_a_gets_the_spawn_move_and_not_the_x_near_b_moves(store) -> None:
    # Three moves of the winning side's spawn are one kind; X near B's moves cured a cause this
    # map does not have.
    assert shown(store, NO_COVER_A, [], 12.0, 1) == ["N-v2-1"]


def test_paper_round_2_gets_the_x_move_that_cured_a_rule_though_the_play_stayed_far(store) -> None:
    assert shown(store, PAPER, [1, 2, 3, 5, 9], 50.0, 2) == ["P-bx-2"]  # not P-v2-2 (no help)
    line = lookup.shown_line(store.get("P-bx-2:0:2"))
    assert (
        "After: the losing side won 81.9% (far); must rules still failing: rule 3, rule 9." in line
    )


def test_in_the_eval_a_map_never_sees_its_own_fixes(store, records) -> None:
    own = {n: record.map_id(MAPS[n].model_dump(mode="json")) for n in "PNX"}
    assert shown(store, PAPER, [3, 9], 49.0, 3, exclude=[own["P"]]) == []
    assert shown(store, NO_COVER_A, [], 12.0, 1, exclude=[own["N"]]) == []
    # X near B left out finds the paper X move that cured the same cause.
    assert shown(store, X_NEAR_B, [], 38.0, 2, exclude=[own["X"]]) == ["P-scr-2"]
    assert shown(store, X_NEAR_B, [], 38.0, 2) == ["X-4k-2"]  # in the app they are allowed


def test_fixes_of_the_current_run_are_not_shown(store) -> None:
    assert "N-4k-3" not in shown(store, NO_COVER_B, [], 88.0, 3, run_id="N-4k-3")


def test_the_order_is_the_same_whatever_order_the_store_gives(tmp_path, records) -> None:
    names = list(records)
    one, two = FixStore(tmp_path / "a", FakeEmbedder()), FixStore(tmp_path / "b", FakeEmbedder())
    for name in names:
        one.upsert(records[name])
    for name in reversed(names):
        two.upsert(records[name])
    for round_no, layout, must, share in [
        (3, PAPER, [3, 9], 49.0),
        (1, PAPER, [1, 2, 3, 5, 9], 50),
    ]:
        assert shown(one, layout, must, share, round_no) == shown(
            two, layout, must, share, round_no
        )


def test_the_embedding_then_the_newer_record_break_a_tie_in_the_code_keys(
    tmp_path, records
) -> None:
    problem = problem_for(X_NEAR_B, [], 38.0, 2)
    base = records["X-4k-2"]
    older = {**base, "id": "older:0:2", "run_id": "older", "stored_at": "2026-01-01T00:00:00+00:00"}
    closer = {**older, "id": "closer:0:2", "run_id": "closer"}
    closer["problem"] = {**base["problem"], "text": problem["text"]}  # the very same words
    store = FixStore(tmp_path / "t", FakeEmbedder())
    for rec in (base, older, closer):
        store.upsert(rec)
    ranked = lookup.ranked(store, problem, store.helped(2, "now"))
    assert [r["run_id"] for r in ranked] == ["closer", "X-4k-2", "older"]  # then newer first
    cosine = lambda r: lookup._cosine(  # noqa: E731
        store.embedder.embed([problem["text"]])[0], store.vectors([r["id"]])[r["id"]]
    )
    assert cosine(ranked[0]) == pytest.approx(1.0) and cosine(ranked[1]) < 1.0


# -- what the prompt shows ----------------------------------------------------------------------


def test_a_shown_line_reads_problem_fix_after(store) -> None:
    line = lookup.shown_line(store.get("N-4k-3:0:3"))
    assert line == (
        "Round 3, 60 x 40 m: the losing side won 31.9% (far); cover by side: the losing side none, "
        "the winning side 8 low; X is about as near for both sides; no must rule failed. "
        "Fix: add a low cover 1.3 x 1.3 m, 9 m from the losing side's spawn; add a low cover "
        "1.6 x 1.6 m, 9 m from the losing side's spawn. "
        "After: the losing side won 47.5%; no must rule failed."
    )


def test_a_line_has_one_row_and_no_coordinates_in_its_fix(store, records) -> None:
    for rec in records.values():
        line = lookup.shown_line(rec)
        assert "\n" not in line and "(" not in line.split("Fix:")[1].split("After:")[0]


# -- the request --------------------------------------------------------------------------------

LIMITS = RoundLimits()


def request(past: Sequence[str] = (), round_no: int = 3) -> tuple[str, str]:
    return joined(round_no, PAPER, "MAP TEXT", LIMITS, ["a refusal"], past)


def joined(*args: Any) -> tuple[str, str]:
    system, stable, this_round = fix_round_prompt(*args)
    return system, f"{stable}\n\n{this_round}"


def test_with_no_past_fixes_the_request_has_no_trace_of_them() -> None:
    system, text = request()
    assert (system, text) == joined(3, PAPER, "MAP TEXT", LIMITS, ["a refusal"])
    assert text.endswith(
        "\n\nFixes the checks refused earlier in this round (do not repeat them):\n- a refusal"
    )
    assert "hints" not in text and "Past" not in text and "\n\n\n" not in text


def test_past_fixes_are_one_section_in_the_request_and_the_system_text_is_the_same() -> None:
    system, plain = request()
    with_past_system, text = request(["Round 3: one.", "Round 3: two."])
    assert with_past_system == system
    block = text[len(plain.split("\n\nFixes the checks")[0]) :].split("\n\nFixes the checks")[0]
    assert block.startswith("\n\nFixes that helped other maps")
    assert block.endswith("\n- Round 3: one.\n- Round 3: two.")
    assert text.replace(block, "", 1) == plain  # nothing else moved


# -- the service ---------------------------------------------------------------------------------


def seeded(tmp_path: Path, records: dict[str, dict[str, Any]], embedder: Any = FakeEmbedder):
    memory = FixMemory(tmp_path / "fix-memory", embedder)
    store = FixStore(tmp_path / "fix-memory", FakeEmbedder())
    for rec in records.values():
        store.upsert(rec)
    return memory


def lines(memory: FixMemory, layout: Layout, must: Sequence[int], share: float, rnd: int) -> list:
    return memory.similar(
        run_id="now",
        round_no=rnd,
        layout=layout.model_dump(mode="json"),
        check=checked(layout, must),
        playtest=play(share / 100),
    )


def test_the_service_gives_the_lines_of_the_picked_fixes(tmp_path, records) -> None:
    memory = seeded(tmp_path, records)
    got = lines(memory, NO_COVER_B, [], 88.0, 3)
    assert len(got) == 3
    assert all(line.startswith("Round 3, 60 x 40 m:") and " Fix: " in line for line in got)


def test_an_empty_or_missing_store_gives_no_lines_and_loads_nothing(tmp_path) -> None:
    made: list[Any] = []
    memory = FixMemory(tmp_path / "none", lambda: made.append(1) or FakeEmbedder())
    assert lines(memory, NO_COVER_B, [], 88.0, 3) == [] and made == []
    assert not (tmp_path / "none").exists()  # a lookup creates no store
    FixStore(tmp_path / "empty", FakeEmbedder())._open()
    assert lines(FixMemory(tmp_path / "empty", FakeEmbedder), NO_COVER_B, [], 88.0, 3) == []


def test_memory_off_looks_nothing_up(tmp_path) -> None:
    assert lines(FixMemory(None), NO_COVER_B, [], 88.0, 3) == []


def test_an_embedder_error_gives_no_lines_and_one_log_line(
    tmp_path, records, caplog: pytest.LogCaptureFixture
) -> None:
    class Broken(FakeEmbedder):
        def embed(self, texts: list[str]) -> list[list[float]]:
            raise RuntimeError("model gone")

    twin = {**records["X-4k-2"], "id": "twin:0:2", "run_id": "twin"}
    memory = seeded(tmp_path, {**records, "twin": twin}, Broken)  # a tie asks for the embedding
    with caplog.at_level(logging.WARNING, logger="app.memory"):
        got = lines(memory, X_NEAR_B, [], 38.0, 2)
        assert lines(memory, X_NEAR_B, [], 38.0, 2) == []  # not looked up again, not said again
    assert got == []
    said = [r.getMessage() for r in caplog.records if r.name.startswith("app.memory")]
    assert said == ["fix memory: no past fixes shown (RuntimeError: model gone)"]
    assert request(got) == request()  # the request as it was


def test_a_store_that_cannot_be_opened_gives_no_lines(tmp_path) -> None:
    (tmp_path / "fix-memory").write_text("not a store")
    memory = FixMemory(tmp_path / "fix-memory", FakeEmbedder)
    assert lines(memory, NO_COVER_B, [], 88.0, 3) == []


def test_the_service_leaves_out_the_maps_it_is_told_to(tmp_path, records) -> None:
    own = record.map_id(PAPER.model_dump(mode="json"))
    seeded(tmp_path, records)
    memory = FixMemory(tmp_path / "fix-memory", FakeEmbedder, exclude_map_ids=[own])
    assert lines(memory, PAPER, [3, 9], 49.0, 3) == []
    assert lines(FixMemory(tmp_path / "fix-memory", FakeEmbedder), PAPER, [3, 9], 49.0, 3)
