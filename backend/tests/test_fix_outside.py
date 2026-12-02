"""A fix never moves the ground an `outside` answer names: an editor save would keep the answer."""

from functools import partial

import pytest

from app.agent import fix_stage, stubs
from app.agent.edit import kept_outside, taken
from app.bots import run
from app.fixes import rank as rank_module
from app.fixes import validate as validate_module
from app.fixes.actions import ActionRefused, apply_actions, parse_actions
from app.fixes.fences import AddFence, add_fence
from app.fixes.rank import BotRound
from app.fixes.validate import check_change, validated
from app.layout import Layout
from app.llm.cost import CostCallback
from app.rules.base import check
from app.rules.grid import Grid
from app.rules.map_area import map_area
from app.settings import Settings
from tests.test_fix_answer import answer as fix_answer
from tests.test_fix_answer import proposal
from tests.test_fix_propose import FakeLuna, said
from tests.test_map_area import SLANTED, THREE_QUESTIONS, answered
from tests.test_pipeline import answer, start_run, state_of
from tests.test_rules_geometry import make

BASE = answered(make(**SLANTED))  # the 3.2 m gap called outside: the answer takes 221 cells
(POINT,) = BASE.outside
THREE = answered(make(**THREE_QUESTIONS))  # 3 answers, two gaps into one area
FENCED = add_fence(BASE, AddFence(a=(6.0, 30.5), b=(8.0, 33.0)))
GROWS = "the change would take ground off the map beyond what was called outside"


def shorten(index: int, end: str, by: float) -> dict:
    return {"action": "shorten_wall", "index": index, "end": end, "by_m": by}


def gap(index: int, at: float, width: float) -> dict:
    return {"action": "open_gap", "index": index, "at_m": at, "width_m": width}


def add_wall(a, b) -> dict:
    return {"action": "add_wall", "a": a, "b": b}


def remove_wall(index: int) -> dict:
    return {"action": "remove_wall", "index": index}


def fix(before: Layout, *raw: dict, asked: Layout | None = None, round_no: int = 4) -> Layout:
    """The layout after, validated against the map the questions were asked on."""
    check = partial(check_change, asked=asked or before)
    return validated(before, round_no, parse_actions(round_no, list(raw)), None, check)[0]


def refusal(before: Layout, *raw: dict, asked: Layout | None = None, round_no: int = 4) -> str:
    with pytest.raises(ActionRefused) as err:
        fix(before, *raw, asked=asked, round_no=round_no)
    return str(err.value)


def off(layout: Layout) -> int:
    return int((~map_area(layout, Grid.from_layout(layout))).sum())


def survives_a_save(after: Layout, asked: Layout) -> bool:
    """An editor save with nothing changed keeps every answer and the map area."""
    saved = kept_outside(after, after, asked)
    grid = Grid.from_layout(after)
    same_area = (map_area(saved, grid) == map_area(after, grid)).all()
    return saved.outside == after.outside and bool(same_area)


# The example cases (the answer takes 221 cells; 3261 off the map, 3040 once that ground joins it).
# | # | Fix | The answer's ground | Expected |
# | A1 | O6: shorten the slant 1 m at the gap | 221 → 226 | refused (main: the save hands it back) |
# | A2 | shorten the left wall 0.5 m at the gap | 221 → 223 | refused |
# | A3 | a 2 m gap in the slant, still closed | 221 | valid |
# | A9 | a new wall far from the gap / the top wall removed | 221 | valid |
# | A12 | the openings fence across the gap | 221 (a cover) | valid |
# | A13 | that fence removed | 221 | valid, measured against the map as read |
# | A14 | fenced map: shorten the slant 1 m at the gap | 221 → 226 | refused |
# | A15 | after an edit shrank it to 209: shorten the slant 1 m | 215, within 221 | valid |
# | A11 | no answer: shorten the slant 1 m | – | valid, as on main |
# | T1–T4 | THREE_QUESTIONS: shorten wall 5, remove 4, 9 or 11 | one answer grows | refused |
GROWING = {
    "A1 O6: the slant shortened at the gap": (BASE, [shorten(2, "b", 1.0)], 226),
    "A1 by 0.5 m": (BASE, [shorten(2, "b", 0.5)], 224),
    "A2 the left wall shortened at the gap": (BASE, [shorten(3, "a", 0.5)], 223),
    "A14 the fenced gap widened": (FENCED, [shorten(2, "b", 1.0)], 226),
}


@pytest.mark.parametrize(("before", "raw", "cells"), GROWING.values(), ids=GROWING.keys())
def test_a_fix_that_grows_an_answered_region_is_refused(before, raw, cells) -> None:
    assert refusal(before, *raw, asked=BASE) == GROWS
    on_main = apply_actions(before, 4, parse_actions(4, raw))  # main took it
    assert int(taken(on_main.model_copy(update={"covers": []}), POINT).sum()) == cells
    assert not survives_a_save(on_main, BASE)  # and the next save handed the ground back


@pytest.mark.parametrize(
    "raw",
    [[shorten(5, "b", 1.0)], [remove_wall(4)], [remove_wall(9)], [remove_wall(11)]],
    ids=["T1 shorten 5", "T4 remove 4", "T3 remove 9", "T2 remove 11"],
)
def test_one_of_three_answers_growing_alone_is_refused(raw) -> None:
    assert refusal(THREE, *raw) == GROWS


KEEPING = {
    "A3 a 2 m gap in the slant": (BASE, [gap(2, 18.0, 2.0)]),
    "A9 a new wall far from the gap": (BASE, [add_wall([20.0, 15.0], [30.0, 15.0])]),
    "A9 the top wall removed": (BASE, [remove_wall(0)]),
    "A13 the fence removed": (FENCED, [{"action": "remove_cover", "index": 0}]),
}


@pytest.mark.parametrize(("before", "raw"), KEEPING.values(), ids=KEEPING.keys())
def test_a_fix_that_keeps_the_answered_ground_is_valid(before, raw) -> None:
    after = fix(before, *raw, asked=BASE)
    assert after.outside == BASE.outside and off(after) == off(BASE) == 3261
    assert survives_a_save(after, BASE)


def test_the_openings_fence_keeps_the_answer() -> None:
    check_change(BASE, FENCED)
    assert survives_a_save(FENCED, BASE) and off(FENCED) == 3261


def test_after_a_shrinking_edit_a_fix_may_grow_back_within_what_was_asked() -> None:
    walls = [*SLANTED["walls"][:2], ((45.0, 36.0), (7.0, 33.0)), SLANTED["walls"][3]]
    edit = make(**{**SLANTED, "walls": walls}).model_copy(update={"outside": BASE.outside})
    shrunk = kept_outside(edit, BASE)
    assert int(taken(shrunk, POINT).sum()) == 209
    after = fix(shrunk, shorten(2, "b", 1.0), asked=BASE)
    assert int(taken(after, POINT).sum()) == 215 and survives_a_save(after, BASE)
    # 211 cells, fewer than 221, but some beside the left wall that the question didn't show
    assert refusal(shrunk, shorten(3, "a", 1.0), asked=BASE) == GROWS


def test_with_no_answer_nothing_changes() -> None:
    plain = make(**SLANTED)
    after = fix(plain, shorten(2, "b", 1.0))
    assert after.outside == [] and off(after) == off(plain)


def test_a_round_measures_against_the_map_as_read(monkeypatch: pytest.MonkeyPatch) -> None:
    current = run(FENCED, rounds=2, seed=0, workers=1)
    monkeypatch.setattr(rank_module, "_play", lambda *_a, **_k: (0, current))
    remove = parse_actions(4, [{"action": "remove_cover", "index": 0}])
    with BotRound(FENCED, 4, current, rounds_per_side=1, workers=1, asked=BASE) as bots:
        assert bots.test([remove, parse_actions(4, [shorten(2, "b", 1.0)])]) == [None, GROWS]
    with BotRound(FENCED, 4, current, rounds_per_side=1, workers=1) as bots:
        assert bots.test([remove]) == [GROWS]  # against the fenced map the ground is new


def test_the_graph_hands_the_round_the_map_as_read(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = Settings(_env_file=None, data_dir=tmp_path / "data")
    seen: list = []
    real = stubs.propose_round

    def propose_round(*args):
        seen.append(args[-1])
        return real(*args)

    monkeypatch.setattr(stubs, "propose_round", propose_round)
    started = start_run(settings)
    answer(settings, started.id, started.question["interrupt_id"], "move_spawn_b")  # round 2
    versions = state_of(settings, started.id)["layout_versions"]
    assert len(versions) == 2 and seen == [versions[0]["layout"]] * 2


BACK = "the change would bring ground called outside back onto the map"
# | A4 | a 5 m gap in the slant, or the slant removed (also fenced) | joins the map | refused |
# | A7, A8 | a wall from the slant's end into that ground, or one inside it | drawn in | refused |
# | A7c | round 3: a crate in that ground | drawn in while it stands | refused |
JOINING = {
    "A4 a 5 m gap in the slant": (BASE, 4, [gap(2, 27.84, 5.0)]),
    "A4 the slant removed": (BASE, 4, [remove_wall(2)]),
    "A4 the slant removed behind the fence": (FENCED, 4, [remove_wall(2)]),
    "A7 a wall from the slant's end into that ground": (
        BASE,
        4,
        [add_wall([8.0, 33.0], [8.0, 37.0])],
    ),
    "A8 a wall inside that ground": (BASE, 4, [add_wall([20.0, 34.5], [20.0, 38.5])]),
    "A7c a crate in that ground": (
        BASE,
        3,
        [{"action": "add_cover", "centre": [15.0, 35.0], "size": [1.0, 1.0], "height": "low"}],
    ),
}


@pytest.mark.parametrize(("before", "round_no", "raw"), JOINING.values(), ids=JOINING.keys())
def test_a_fix_that_brings_answered_ground_back_onto_the_map_is_refused(
    before, round_no, raw
) -> None:
    assert refusal(before, *raw, asked=BASE, round_no=round_no) == BACK
    on_main = apply_actions(before, round_no, parse_actions(round_no, raw))
    assert off(on_main) < 3261  # main: the ground called outside joined the map at the fix


CLOSED = "the change would close off ground called outside the map"


def test_a_wall_across_the_answered_gap_is_refused() -> None:
    """A6: the map stays the same, but the answer would name nothing and a save would drop it."""
    raw = [add_wall([8.0, 33.0], [6.0, 30.5])]
    assert refusal(BASE, *raw) == CLOSED
    on_main = apply_actions(BASE, 4, parse_actions(4, raw))
    assert off(on_main) == 3261 and kept_outside(on_main, on_main, BASE).outside == []


def every_wall_action(layout: Layout) -> list[list[dict]]:
    out: list[list[dict]] = []
    for i, w in enumerate(layout.walls):
        length = ((w.b[0] - w.a[0]) ** 2 + (w.b[1] - w.a[1]) ** 2) ** 0.5
        out += [[shorten(i, end, by)] for end in "ab" for by in (0.5, 1.0, 2.0) if by < length]
        for share in (0.25, 0.5, 0.75):
            out += [
                [gap(i, share * length, width)]
                for width in (1.0, 3.0, 5.0)
                if min(share, 1 - share) * length - width / 2 >= 0.5
            ]
        out.append([remove_wall(i)])
    return out


def valid(layout: Layout, raws: list[list[dict]]) -> dict[str, Layout]:
    out = {}
    for raw in raws:
        try:
            out[str(raw)] = fix(layout, *raw)
        except ActionRefused:
            pass
    return out


def test_every_valid_wall_action_survives_an_unchanged_save(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every shorten, gap and removal on the slanted outline: refused, or kept by the next save."""
    raws = every_wall_action(BASE)
    now = valid(BASE, raws)
    assert all(survives_a_save(after, BASE) for after in now.values())
    for step in ("outside_answers", "answered_ground_stays_off", "answers_name_ground"):
        monkeypatch.setattr(validate_module, f"_check_{step}", lambda *_: None)
    on_main = valid(BASE, raws)
    # main: 5 more were valid, 3 growing the answer and 2 bringing its ground back; none survives
    assert set(now) < set(on_main) and len(on_main) - len(now) == 5
    assert not any(survives_a_save(on_main[k], BASE) for k in set(on_main) - set(now))


def test_an_unrelated_fix_is_not_blamed_for_ground_before_already_took() -> None:
    """A version that already took more than was asked (O6, a fix approved on main) still takes a
    fix elsewhere, but not one that takes more again."""
    o6 = apply_actions(BASE, 4, parse_actions(4, [shorten(2, "b", 0.5)]))
    assert int(taken(o6, POINT).sum()) == 224
    after = fix(o6, add_wall([20.0, 15.0], [30.0, 15.0]), asked=BASE)
    assert int(taken(after, POINT).sum()) == 224
    assert refusal(o6, shorten(2, "b", 0.5), asked=BASE) == GROWS  # 224 → 226
    wider = apply_actions(BASE, 4, parse_actions(4, [shorten(2, "b", 1.0)]))  # 226
    assert fix(wider, add_wall([20.0, 15.0], [30.0, 15.0]), asked=BASE).walls[-1].a == (20.0, 15.0)


REMOVE_FENCE = {"action": "remove_cover", "index": 0}


def luna_for(fake: FakeLuna):
    return lambda settings: (
        lambda ledger: fake.model_copy(update={"callbacks": [CostCallback(ledger)]})
    )


@pytest.mark.parametrize("as_read", [True, False], ids=["as read", "the version before"])
def test_the_real_round_measures_against_the_map_as_read(
    tmp_path, monkeypatch: pytest.MonkeyPatch, as_read: bool
) -> None:
    """A13 through `propose_round` and `run_fix_round`: the fence removed in a later round."""
    current = run(FENCED, rounds=2, seed=0, workers=1)
    reply = fix_answer(
        proposal(REMOVE_FENCE, ids=[1]),
        proposal(shorten(2, "b", 1.0), ids=[1]),
        proposal(add_wall({"x": 20.0, "y": 15.0}, {"x": 30.0, "y": 15.0}), ids=[1]),
    )
    monkeypatch.setattr(fix_stage, "luna", luna_for(FakeLuna(script=[said(reply)] * 2)))
    monkeypatch.setattr(fix_stage, "WORKERS", 1)
    monkeypatch.setattr(fix_stage, "BOT_ROUNDS_PER_SIDE", 2)
    monkeypatch.setattr(rank_module, "_play", lambda *_a, **_k: (0, current))
    settings = Settings(_env_file=None, data_dir=tmp_path / "data", openrouter_api_key="sk-FAKE")
    report = {"passed": False, "rules": [r.to_dict() for r in check(FENCED)]}
    playtest = {**current.to_dict(), "fair": False, "batches": [], "layout_version": 1}
    found, _ = fix_stage.propose_round(
        "run-455",
        4,
        FENCED.model_dump(mode="json"),
        report,
        playtest,
        0,
        lambda event: None,
        settings,
        0,
        BASE.model_dump(mode="json") if as_read else None,
    )
    removes = [o for o in found["options"] if o["actions"] == [REMOVE_FENCE]]
    assert bool(removes) == as_read  # against the fenced map its removal takes new ground
