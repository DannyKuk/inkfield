"""A wall cut never leaves a short piece standing alone: the case table of the decision."""

import json
import math
from pathlib import Path

import pytest

from app.bots import run
from app.fixes import rank as rank_module
from app.fixes.actions import (
    ActionRefused,
    OpenGap,
    ShortenWall,
    apply_actions,
    check_round,
    parse_actions,
    settle_cuts,
)
from app.fixes.answer import check_answer
from app.fixes.cards import card
from app.fixes.rank import BotRound
from app.fixes.variants import candidates
from app.layout import Layout, Wall
from app.rules.base import check

FIXTURES = Path(__file__).parent / "fixtures"
# The live case: wall 12, 12 m, both ends free.
LIVE = Layout.model_validate(json.loads((FIXTURES / "whiteboard-round-3.layout.json").read_text()))
MARKERS = {"spawn_a": (5.0, 55.0), "spawn_b": (75.0, 5.0), "objective": (60.0, 50.0)}
A = (20.0, 30.0)
CORNER = Wall(a=(20.0, 20.0), b=A)  # ends on end a: a corner
T_INTO = Wall(a=(20.8, 20.0), b=(20.8, 30.0))  # ends on the wall 0.8 m from end a
ON_FROM_A = Wall(a=(10.0, 30.0), b=A)  # the same drawn wall's next piece


def layout(length: float, *others: Wall) -> Layout:
    """Wall 0 runs from A to the right, `length` m; the other walls after it."""
    wall = Wall(a=A, b=(A[0] + length, A[1]))
    return Layout(version=1, size_m=(80.0, 60.0), walls=[wall, *others], covers=[], markers=MARKERS)


def gap(at_m: float, width_m: float, index: int = 0) -> dict:
    return {"action": "open_gap", "index": index, "at_m": at_m, "width_m": width_m}


def shorten(end: str, by_m: float) -> dict:
    return {"action": "shorten_wall", "index": 0, "end": end, "by_m": by_m}


def length(wall: Wall) -> float:
    return math.dist(wall.a, wall.b)


def settled(where: Layout, *raw: dict):
    return settle_cuts(where, parse_actions(4, list(raw)))


def refusal(where: Layout, *raw: dict) -> str:
    with pytest.raises(ActionRefused) as err:
        check_round(where, 4, parse_actions(4, list(raw)))
    return str(err.value)


def test_row_1_the_live_gap_takes_its_stub_with_it():
    asked = gap(1.5, 2)
    asked["index"] = 12
    assert "0.50 m standing alone (at least 2 m)" in refusal(LIVE, asked)
    (act,) = settled(LIVE, asked)
    assert act == ShortenWall(action="shorten_wall", index=12, end="a", by_m=2.5)
    after = apply_actions(LIVE, 4, [act])
    assert len(after.walls) == len(LIVE.walls)
    assert after.walls[12].b == LIVE.walls[12].b
    assert after.walls[12].a == pytest.approx((43.5, 37.318), abs=1e-3)


@pytest.mark.parametrize(
    ("row", "where", "cut", "expected"),
    [
        (2, layout(12), gap(2.5, 2), ("a", 3.5)),
        (5, layout(12, CORNER), gap(1.2, 2), ("a", 2.2)),
        (9, layout(5, CORNER), gap(2.5, 2), ("b", 3.5)),
        (10, layout(12), gap(4.5, 6), ("a", 7.5)),
    ],
)
def test_one_short_piece_snaps_to_a_shortening_from_its_end(row, where, cut, expected):
    (act,) = settled(where, cut)
    end, by_m = expected
    assert isinstance(act, ShortenWall), row
    assert (act.end, act.by_m) == (end, pytest.approx(by_m))
    check_round(where, 4, [act])
    left = apply_actions(where, 4, [act]).walls[0]
    assert length(left) == pytest.approx(length(where.walls[0]) - by_m)


@pytest.mark.parametrize(
    ("row", "where", "cut", "left"),
    [
        (3, layout(12), gap(3.0, 2), (2.0, 8.0)),
        (4, layout(12, CORNER), gap(1.5, 2), (0.5, 9.5)),
        (6, layout(12, T_INTO), gap(2.5, 2), (1.5, 8.5)),
        (7, layout(12, ON_FROM_A), gap(1.5, 2), (0.5, 9.5)),
    ],
)
def test_pieces_at_their_minimum_stay_as_asked(row, where, cut, left):
    actions = settled(where, cut)
    assert isinstance(actions[0], OpenGap), row
    check_round(where, 4, actions)
    after = apply_actions(where, 4, actions)
    assert len(after.walls) == len(where.walls) + 1
    assert (length(after.walls[0]), length(after.walls[1])) == pytest.approx(left)


def test_row_8_two_short_pieces_are_refused():
    where = layout(5)
    assert isinstance(settled(where, gap(2.5, 2))[0], OpenGap)
    reason = refusal(where, gap(2.5, 2))
    assert "leaves a piece of 1.50 m standing alone (at least 2 m)" in reason
    assert reason.endswith("; remove the wall instead")


def test_row_11_a_shortening_leaving_a_short_piece_alone_is_refused():
    reason = refusal(layout(6), shorten("b", 4.5))
    assert "leaves a piece of 1.50 m standing alone (at least 2 m); remove the wall instead" in (
        reason
    )
    assert settled(layout(6), shorten("b", 4.5))[0].action == "shorten_wall"
    check_round(layout(6), 4, parse_actions(4, [shorten("b", 4.0)]))


def test_a_joined_shortening_may_leave_half_a_metre():
    where = layout(6, CORNER)
    check_round(where, 4, parse_actions(4, [shorten("b", 5.5)]))
    assert "0.40 m (at least 0.5 m)" in refusal(where, shorten("b", 5.6))


def test_row_12_a_variant_leaving_a_stub_is_refused_not_snapped():
    where = layout(12)
    versions = candidates(parse_actions(4, [gap(3.0, 2)]))
    nearer = [v for v in versions if v[0].at_m == pytest.approx(2.0)]  # type: ignore[union-attr]
    assert len(nearer) == 1
    with pytest.raises(ActionRefused, match="1.00 m standing alone"):
        check_round(where, 4, nearer[0])


def test_a_wall_removed_by_the_same_proposal_joins_nothing():
    where = layout(12, CORNER)
    remove = {"action": "remove_wall", "index": 1}
    assert isinstance(settled(where, gap(1.5, 2))[0], OpenGap)
    (act, _) = settled(where, gap(1.5, 2), remove)
    assert act == ShortenWall(action="shorten_wall", index=0, end="a", by_m=2.5)


def test_row_13_a_corner_the_same_proposal_shortens_away_joins_nothing():
    where = layout(12, CORNER)
    away = {"action": "shorten_wall", "index": 1, "end": "b", "by_m": 3}
    assert "0.50 m standing alone (at least 2 m)" in refusal(where, gap(1.5, 2), away)
    act, _ = settled(where, gap(1.5, 2), away)
    assert act == ShortenWall(action="shorten_wall", index=0, end="a", by_m=2.5)
    after = apply_actions(where, 4, [act, parse_actions(4, [away])[0]])
    assert length(after.walls[0]) == pytest.approx(9.5)


def test_a_corner_the_same_proposal_cuts_still_joins_through_its_piece():
    where = layout(12, CORNER)
    elsewhere = gap(3.0, 2, index=1)  # wall 1 keeps the 6 m piece that meets wall 0
    actions = settled(where, gap(1.5, 2), elsewhere)
    assert isinstance(actions[0], OpenGap)
    check_round(where, 4, actions)


def test_a_wall_the_same_proposal_adds_can_join_a_piece():
    where = layout(12)
    corner = {"action": "add_wall", "a": (20.0, 25.0), "b": A}
    actions = settled(where, gap(1.5, 2), corner)
    assert isinstance(actions[0], OpenGap)
    check_round(where, 4, actions)


@pytest.mark.parametrize(("at_m", "end"), [(0.5, "a"), (11.5, "b")])
def test_row_14_a_gap_running_past_the_wall_end_snaps_to_that_end(at_m, end):
    where = layout(12)
    assert "leaves a piece of 0.00 m" in refusal(where, gap(at_m, 2))
    (act,) = settled(where, gap(at_m, 2))
    assert act == ShortenWall(action="shorten_wall", index=0, end=end, by_m=1.5)
    assert length(apply_actions(where, 4, [act]).walls[0]) == pytest.approx(10.5)


def corner_cuts(wall_1_at: float, width_m: float = 2) -> list[dict]:
    """Gaps in both walls of the corner at A: wall 0 at 1.5 m, 2 m wide; wall 1 as given."""
    return [gap(1.5, 2), gap(wall_1_at, width_m, index=1)]


@pytest.mark.parametrize(
    ("row", "wall_1_at", "wall_1_by"),
    [(15, 8.8, 2.2), (16, 8.5, 2.5)],
)
@pytest.mark.parametrize("flipped", [False, True])
def test_two_stubs_at_one_corner_both_snap_in_either_order(row, wall_1_at, wall_1_by, flipped):
    where = layout(12, CORNER)
    raw = corner_cuts(wall_1_at)[::-1] if flipped else corner_cuts(wall_1_at)
    got = {a.index: a for a in settled(where, *raw)}
    assert got[0] == ShortenWall(action="shorten_wall", index=0, end="a", by_m=2.5), row
    assert isinstance(got[1], ShortenWall) and got[1].end == "b"
    assert got[1].by_m == pytest.approx(wall_1_by)
    actions = list(got.values())
    check_round(where, 4, actions)
    after = apply_actions(where, 4, actions)
    assert (length(after.walls[0]), length(after.walls[1])) == pytest.approx((9.5, 10 - wall_1_by))


def test_row_16_two_half_metre_stubs_meeting_do_not_join_each_other():
    reason = refusal(layout(12, CORNER), *corner_cuts(8.5))
    assert reason.startswith("action 0: wall 0 is 12.0 m long")
    assert "0.50 m standing alone (at least 2 m)" in reason


def test_row_17_a_gap_running_past_a_wall_end_joins_nothing_beyond_it():
    # Wall 1's gap reaches 2 m past A, where there is no wall to join.
    reason = refusal(layout(12, CORNER), *corner_cuts(9.0, 6))
    assert reason.startswith("action 0: wall 0 is 12.0 m long")
    assert "0.50 m standing alone (at least 2 m)" in reason
    got = settled(layout(12, CORNER), *corner_cuts(9.0, 6))
    assert got[0] == ShortenWall(action="shorten_wall", index=0, end="a", by_m=2.5)
    assert got[1] == ShortenWall(action="shorten_wall", index=1, end="b", by_m=4.0)


def strokes(count: int) -> list[Wall]:
    """A crooked wall traced up from A in 0.6 m strokes."""
    ys = [A[1] - 0.6 * k for k in range(count + 1)]
    xs = [A[0] + (0.1 if k % 2 else 0.0) for k in range(count + 1)]
    return [Wall(a=(xs[k], ys[k]), b=(xs[k + 1], ys[k + 1])) for k in range(count)]


def test_a_piece_joined_to_a_crooked_wall_of_short_strokes_stays_as_asked():
    where = layout(12, *strokes(5))  # 3 m in all, every stroke 0.6 m
    actions = settled(where, gap(1.5, 2))
    assert isinstance(actions[0], OpenGap)
    check_round(where, 4, actions)
    after = apply_actions(where, 4, actions)
    assert (length(after.walls[0]), length(after.walls[1])) == pytest.approx((0.5, 9.5))


def test_a_piece_joined_to_short_strokes_under_two_metres_in_all_snaps():
    where = layout(12, *strokes(3))  # 1.8 m in all
    (act,) = settled(where, gap(1.5, 2))
    assert act == ShortenWall(action="shorten_wall", index=0, end="a", by_m=2.5)


def test_a_short_wall_that_touches_a_long_one_still_joins():
    short = Wall(a=A, b=(20.0, 28.39))  # 1.61 m, as the paper sample's shortest wall
    long = Wall(a=(20.0, 28.39), b=(10.0, 28.39))
    where = layout(12, short, long)
    assert isinstance(settled(where, gap(1.5, 2))[0], OpenGap)
    check_round(where, 4, parse_actions(4, [gap(1.5, 2)]))
    assert isinstance(settled(layout(12, short), gap(1.5, 2))[0], ShortenWall)


@pytest.mark.parametrize("flipped", [False, True])
def test_a_piece_held_only_through_a_stub_that_goes_is_judged_again(flipped):
    # Wall 2 holds wall 1's 0.3 m stub at the corner, and through it wall 0's 0.5 m piece.
    beside = Wall(a=(19.7, 29.6), b=(10.0, 29.6))
    where = layout(12, CORNER, beside)
    raw = [gap(1.5, 2), gap(8.7, 2, index=1)]
    got = {a.index: a for a in settled(where, *(raw[::-1] if flipped else raw))}
    assert isinstance(got[1], ShortenWall) and got[1].end == "b"
    assert got[1].by_m == pytest.approx(2.3)
    assert got[0] == ShortenWall(action="shorten_wall", index=0, end="a", by_m=2.5)
    check_round(where, 4, list(got.values()))


def test_a_gap_centred_off_the_wall_is_left_for_the_check_to_refuse():
    (act,) = settled(layout(12), gap(13, 2))
    assert isinstance(act, OpenGap)
    assert "leaves a piece" in refusal(layout(12), gap(13, 2))


def test_the_live_answer_plays_and_shows_as_the_shortening(monkeypatch):
    base = run(LIVE, rounds=10, seed=0, workers=1)
    monkeypatch.setattr(rank_module, "_play", lambda *_a, **_k: (3, base))
    raw = {
        "diagnosis": "A passage is too narrow.",
        "proposals": [
            {"actions": [gap(1.5, 2, index=12)], "rule_ids": [9], "reason": "Widens it (rule 9)."}
        ],
    }
    got = check_answer(4, LIVE, raw)
    assert got.refusals == [], got.refusals
    (proposal,) = got.proposals
    assert proposal.actions == [ShortenWall(action="shorten_wall", index=12, end="a", by_m=2.5)]
    with BotRound(LIVE, 4, base, check(LIVE), rounds_per_side=12, workers=1) as bots:
        assert bots.test([proposal.actions]) == [None]
    shown = card(1, bots.options[0], LIVE, [9])
    assert shown["label"].startswith("Shorten the wall ")
    assert shown["label"].endswith(" by 2.5 m")
