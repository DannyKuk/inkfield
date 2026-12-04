"""Options close in every change are one idea: the example cases of the near-duplicate rule."""

import json
import math
from pathlib import Path

import pytest

from app.bots import run
from app.fixes.actions import parse_actions
from app.fixes.near import near_duplicate
from app.fixes.rank import BotRound
from app.layout import Layout


def acts(round_no: int, *raw: dict) -> list:
    return parse_actions(round_no, list(raw))


def move_x(to):
    return {"action": "move_objective", "to": list(to)}


def move_spawn(spawn, to):
    return {"action": "move_spawn", "spawn": spawn, "to": list(to)}


def shrink(factor, index=1):
    return {"action": "resize_cover", "index": index, "factor": factor}


def cover(centre, size, height="low"):
    return {"action": "add_cover", "centre": list(centre), "size": list(size), "height": height}


def gap(at, width, index=9):
    return {"action": "open_gap", "index": index, "at_m": at, "width_m": width}


def test_row_1_x_moves_ending_within_a_metre_and_a_half_are_one_card():
    base = (30.0, 40.0)
    a = acts(2, move_x((base[0] + 1.9, base[1] - 2.1)))
    b = acts(2, move_x((base[0] + 1.9, base[1] - 2.2)))
    c = acts(2, move_x((base[0] + 2.5, base[1] - 2.1)))
    assert near_duplicate(a, b) and near_duplicate(a, c) and near_duplicate(b, c)


def test_row_2_shrinks_of_one_cover_are_one_card_whatever_the_amount():
    a, b, c = (acts(3, shrink(f)) for f in (0.5, 0.75, 0.8))
    assert near_duplicate(a, b) and near_duplicate(a, c) and near_duplicate(b, c)


def test_row_3_shrinking_and_growing_a_cover_are_two_cards():
    assert not near_duplicate(acts(3, shrink(0.7)), acts(3, shrink(1.2)))


def test_row_4_a_chain_is_compared_pair_by_pair_so_each_step_counts_alone():
    p = [acts(2, move_x((20.0 + 1.2 * i, 30.0))) for i in range(3)]
    assert near_duplicate(p[0], p[1]) and near_duplicate(p[1], p[2])
    assert not near_duplicate(p[0], p[2])


def test_row_6_moves_of_two_different_spawns_are_two_cards():
    assert not near_duplicate(
        acts(1, move_spawn("a", (23.0, 10.0))), acts(1, move_spawn("b", (23.0, 10.0)))
    )


def test_row_7_an_extra_action_makes_another_change():
    one = acts(1, move_spawn("b", (22.0, 10.0)))
    two = acts(1, move_spawn("b", (22.4, 10.0)), move_spawn("a", (5.0, 9.0)))
    assert not near_duplicate(one, two)


def test_actions_pair_in_any_order():
    a = acts(1, move_spawn("a", (5.0, 9.0)), move_spawn("b", (22.0, 10.0)))
    b = acts(1, move_spawn("b", (22.5, 10.5)), move_spawn("a", (5.5, 9.5)))
    assert near_duplicate(a, b)


def test_row_8_new_covers_need_the_same_height_a_near_centre_and_near_sides():
    first = acts(3, cover((51, 30), (2, 2)))
    assert near_duplicate(first, acts(3, cover((52, 30.5), (2, 2))))
    assert not near_duplicate(first, acts(3, cover((51, 30), (2, 2), "full")))
    assert not near_duplicate(first, acts(3, cover((51, 30), (2, 5))))
    assert not near_duplicate(first, acts(3, cover((53, 30), (2, 2))))


def test_row_9_gaps_of_one_wall_close_in_place_and_width_are_one_card():
    assert near_duplicate(acts(4, gap(10, 2)), acts(4, gap(11, 2.5)))
    assert not near_duplicate(acts(4, gap(10, 2)), acts(4, gap(10, 4)))
    assert not near_duplicate(acts(4, gap(10, 2)), acts(4, gap(10, 2, index=8)))


def test_new_walls_match_with_their_ends_either_way_round():
    def wall(a, b):
        return {"action": "add_wall", "a": list(a), "b": list(b)}

    first = acts(4, wall((10, 10), (10, 16)))
    assert near_duplicate(first, acts(4, wall((10.5, 16.5), (9.5, 10.5))))
    assert not near_duplicate(first, acts(4, wall((10, 10), (10, 19))))


def test_a_wall_shortened_at_the_same_end_is_one_card_at_the_other_end_two():
    def shorten(end, by):
        return {"action": "shorten_wall", "index": 3, "end": end, "by_m": by}

    assert near_duplicate(acts(4, shorten("a", 1.0)), acts(4, shorten("a", 3.0)))
    assert not near_duplicate(acts(4, shorten("a", 1.0)), acts(4, shorten("b", 1.0)))


def test_a_move_of_a_cover_is_close_by_where_it_ends():
    def by(dx, dy, index=1):
        return {"action": "move_cover", "index": index, "by": [dx, dy]}

    assert near_duplicate(acts(3, by(3.0, 0.0)), acts(3, by(3.5, 1.0)))
    assert not near_duplicate(acts(3, by(3.0, 0.0)), acts(3, by(3.0, 2.0)))
    assert not near_duplicate(acts(3, by(3.0, 0.0)), acts(3, by(3.0, 0.0, index=2)))


def test_different_kinds_are_never_close():
    assert not near_duplicate(acts(3, shrink(0.5)), acts(3, cover((51, 30), (2, 2))))


@pytest.mark.parametrize("distance, same", [(1.5, True), (1.6, False)])
def test_the_limit_is_a_metre_and_a_half_inclusive(distance, same):
    assert near_duplicate(acts(2, move_x((10, 10))), acts(2, move_x((10 + distance, 10)))) is same


# The whiteboard sample before its round 3, as in the live walkthrough.
WHITEBOARD = Layout.model_validate(
    json.loads((Path(__file__).parent / "fixtures" / "whiteboard-round-3.layout.json").read_text())
)


def best_of(round_no: int, proposals: list[list]) -> list[int]:
    now = run(WHITEBOARD, 100, 1, workers=1)
    with BotRound(WHITEBOARD, round_no, now, rounds_per_side=100, workers=1) as bots:
        assert bots.test(proposals) == [None] * len(proposals)
        return [o.proposal for o in bots.best()]


def test_whiteboard_round_2_three_x_moves_leave_one_and_free_two_places():
    px, py = WHITEBOARD.markers.objective
    moves = [(1.9, -2.1), (1.9, -2.2), (2.2, -2.1), (-6.0, 4.0), (5.0, 6.0)]
    proposals = [acts(2, move_x((px + dx, py + dy))) for dx, dy in moves]
    kept = best_of(2, proposals)
    assert kept[0] == 0 and sorted(kept) == [0, 3, 4]


def test_whiteboard_round_2_three_x_moves_keep_two_cards_when_the_best_versions_end_apart():
    px, py = WHITEBOARD.markers.objective
    moves = [(1.9, -2.1), (1.9, -2.2), (2.5, -2.1), (-6.0, 4.0), (5.0, 6.0)]
    proposals = [acts(2, move_x((px + dx, py + dy))) for dx, dy in moves]
    now = run(WHITEBOARD, 100, 1, workers=1)
    with BotRound(WHITEBOARD, 2, now, rounds_per_side=100, workers=1) as bots:
        assert bots.test(proposals) == [None] * len(proposals)
        best = bots.best()
    ends = {o.proposal: o.layout.markers.objective for o in best}
    assert [o.proposal for o in best] == [0, 2, 4]
    assert math.dist(ends[0], ends[2]) > 1.5


def test_whiteboard_round_3_three_shrinks_leave_one_and_free_two_places():
    proposals = [acts(3, shrink(f, index=2)) for f in (0.5, 0.75, 0.8)]
    proposals += [acts(3, shrink(0.6, index=3)), acts(3, shrink(1.3, index=3))]
    kept = best_of(3, proposals)
    assert kept[0] == 0 and sorted(kept) == [0, 3, 4]
