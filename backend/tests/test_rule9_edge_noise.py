"""Rule 9 gives the same answer, and reads the same cells, when a map moves by a few ulps."""

import math
import random
from types import SimpleNamespace

import numpy as np
import pytest

from app.layout import Layout
from app.rules import gaps
from app.rules import rule_passage_width as pw
from app.rules.base import RuleContext, check, run_rule
from app.rules.grid import WALL_THICKNESS_M
from tests.test_rules_sightlines import random_map


def snapped(seed: int) -> dict:
    """A busy random map with covers on 0.5 m lines, walls on 0.05 m and the markers inside."""
    d = random_map(40, seed, covers=12).model_dump(mode="json")
    for c in d["covers"]:
        c["points"] = [[round(v * 2) / 2 for v in p] for p in c["points"]]
    for w in d["walls"]:
        w["a"] = [round(v * 20) / 20 for v in w["a"]]
        w["b"] = [round(v * 20) / 20 for v in w["b"]]
    d["markers"] = {"spawn_a": [30.0, 25.0], "spawn_b": [50.0, 35.0], "objective": [40.0, 30.0]}
    return d


def nudged_value(v: float, ulps: int) -> float:
    for _ in range(abs(ulps)):
        v = math.nextafter(v, math.inf if ulps > 0 else -math.inf)
    return v


def nudged(d: dict, rnd: random.Random) -> dict:
    def move(p):
        out = []
        for v in p:
            n = rnd.choice([-3, -2, -1, 1, 2, 3])
            if v <= 0 or v in (80.0, 60.0):  # stay on the sheet
                n = abs(n) if v <= 0 else -abs(n)
            for _ in range(abs(n)):
                v = math.nextafter(v, math.inf if n > 0 else -math.inf)
            out.append(v)
        return out

    d = {**d, "walls": [{"a": move(w["a"]), "b": move(w["b"])} for w in d["walls"]]}
    d["covers"] = [{**c, "points": [move(p) for p in c["points"]]} for c in d["covers"]]
    d["markers"] = {k: move(v) for k, v in d["markers"].items()}
    return d


# 159, 239, 322: a side's cell nearest the gap was picked by rounding; 484: a cell centre on a
# gap's line fell on one side or the other by rounding; 2, 6, 13, 14, 23: a width on a 0.05 m
# boundary or a tie along parallel faces read either way
@pytest.mark.parametrize("seed", [159, 239, 322, 484, 2, 6, 13, 14, 23])
def test_rule9_is_the_same_after_float_noise(seed: int) -> None:
    d = snapped(seed)
    plain = run_rule(9, Layout.model_validate(d))
    noisy = run_rule(9, Layout.model_validate(nudged(d, random.Random(f"snap-{seed}"))))
    assert (noisy.passed, noisy.value) == (plain.passed, plain.value)
    assert same_places(noisy.location, plain.location)


def same_places(found: list, expected: list) -> bool:
    """The same markers, exactly: an ulp never moves a shown position."""
    return sorted(found) == sorted(expected)


# r167: a strip's width exactly 0.45 m read as a seam or not; r313: a cut ending an ulp short of a
# strip's end left a strip of no length; s96: two edges' ends meeting an ulp apart made a strip of
# no length or none; i296: a lane exactly 1.95 m long read as 2 m or not; r566: a gap 0.15 m from a
# wall's centre line read as through it or not
@pytest.mark.parametrize("key", ["r167-0", "r313-1", "r566-1", "s96-0", "i296-0"])
def test_rule9_groups_the_same_after_float_noise(key: str) -> None:
    seed = int(key[1:].split("-")[0])
    if key[0] == "s":
        d = snapped(seed)
    else:
        d = random_map(40, seed, covers=12).model_dump(mode="json")
    if key[0] == "i":
        d["markers"] = {"spawn_a": [30.0, 25.0], "spawn_b": [50.0, 35.0], "objective": [40.0, 30.0]}
    plain = run_rule(9, Layout.model_validate(d))
    noisy = run_rule(9, Layout.model_validate(nudged(d, random.Random(key))))
    assert noisy.value == plain.value
    assert same_places(noisy.location, plain.location)


def walk_test(layout: Layout) -> pw.WalkTest:
    ctx = RuleContext(layout)
    cfg = ctx.section("passage_width")
    min_m, shut_m = cfg["min_width_m"], cfg["closed_below_m"]
    held, grid, on_map = pw._held(ctx)  # as rule 9 reads it: a wall on every barrier line
    index = pw.build_index(pw.obstacles(held))
    gaps = pw.find_gaps(ctx, min_m, index)
    narrow = [g for g in gaps if shut_m <= round(g.width, 1) < min_m]
    seams = [g for g in gaps if round(g.width, 1) < shut_m]
    return pw.WalkTest(grid, on_map, index, narrow, seams, cfg)


# the walk test's window edge falls on a 0.5 m line on these maps
@pytest.mark.parametrize("seed", [206, 224, 270])
def test_the_walk_tests_window_is_the_same_after_float_noise(seed: int) -> None:
    d = snapped(seed)
    plain = walk_test(Layout.model_validate(d))
    noisy = walk_test(Layout.model_validate(nudged(d, random.Random(f"snap-{seed}"))))
    assert (noisy.origin, noisy.base.shape) == (plain.origin, plain.base.shape)


@pytest.mark.parametrize("ulps", [-3, -1, 0, 1, 3])
def test_a_fine_window_edge_on_a_cell_line_takes_the_same_cells(ulps: int) -> None:
    test = SimpleNamespace(base=np.zeros((200, 200), bool))
    edges = [nudged_value(v, ulps) for v in (1.2, 0.3, 5.0, 4.1)]
    assert pw.WalkTest._cells(test, *edges) == (3, 12, 41, 50)


def crates_sharing_an_edge(left_y: float) -> dict:
    """Two 1 m crates, one on the other, the lower one's top left corner at `left_y`, and a wall
    whose round end lies over that corner."""
    return {
        "version": 1,
        "size_m": [30.0, 20.0],
        "walls": [{"a": [5.0, 11.0], "b": [9.9, 11.0]}],
        "covers": [
            {"points": [[10.0, 10.0], [11.0, 10.0], [11.0, 11.0], [10.0, 11.0]], "height": "full"},
            {
                "points": [[10.0, left_y], [11.0, 11.0], [11.0, 12.0], [10.0, 12.0]],
                "height": "full",
            },
        ],
        "markers": {"spawn_a": [3.0, 3.0], "spawn_b": [25.0, 15.0], "objective": [20.0, 5.0]},
    }


# the left corners up to 1e-6 m apart sort first (ties go leftmost) and the wall plugs them; the
# next candidate, the right corner where they meet exactly, divided by zero
@pytest.mark.parametrize(
    "left_y", [11.0, math.nextafter(11.0, math.inf), 11 + 2e-9, 11 + 1e-7, 11 + 4e-7]
)
def test_crates_that_touch_with_a_corner_a_little_off_are_closed(left_y: float) -> None:
    layout = Layout.model_validate(crates_sharing_an_edge(left_y))
    assert len(check(layout)) == 11
    result = run_rule(9, layout)  # no outline: a slit at the open edge counts elsewhere
    assert all(math.dist(p, (10.5, 11.0)) > 1.5 for p in result.location)


def crate(x0: float, y0: float, x1: float, y1: float) -> gaps.Obstacle:
    pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return gaps._obstacle([(*pts[k - 1], *p) for k, p in enumerate(pts)], 0.0, pts)


def wall(a: tuple[float, float], b: tuple[float, float]) -> gaps.Obstacle:
    return gaps._obstacle([(*a, *b)], WALL_THICKNESS_M / 2, None)


UP = math.nextafter(1.0, math.inf)
FACE = WALL_THICKNESS_M / 2


@pytest.mark.parametrize(
    ("first", "second", "width"),
    [
        (crate(0, 0, 1, 1), crate(0, 1, 1, 2), None),  # faces touch
        (crate(0, 0, 1, 1), crate(0, UP, 1, 2), None),  # faces an ulp apart
        (crate(0, 0, 1, 1), crate(1, 1, 2, 2), None),  # corners touch
        (crate(0, 0, 1, 1), crate(UP, UP, 2, 2), None),  # corners an ulp apart
        (crate(0, 0, 1, 1), crate(0.5, 0.5, 2, 2), None),  # overlap
        (wall((0, 0), (0, 2)), crate(FACE, 0, 1, 1), None),  # a wall's face on a crate
        (wall((0, 0), (0, 0)), crate(FACE * UP, 0, 1, 1), None),  # a post an ulp off a crate
        (crate(0, 0, 1, 1), crate(0, 1.3, 1, 2), 0.3),  # a seam
        (wall((0, 0), (0, 0)), crate(FACE + 1, -1, 2, 1), 1.0),  # beside a post
    ],
)
def test_touching_is_closed_within_float_noise(first, second, width) -> None:
    index = gaps.build_index([first, second])
    gap = gaps._narrowest_open(first, second, 2.0, index, (0, 1))
    assert (gap if gap is None else round(gap.width, 6)) == width


def u_round_a_triangle(tip_y: float) -> list[gaps.Obstacle]:
    """A U whose floor is at y 3, a triangle in it with its tip at `tip_y`, a post over the tip."""
    u = [
        (0.0, 0.0),
        (1.0, 0.0),
        (1.0, 3.0),
        (4.0, 3.0),
        (4.0, 0.0),
        (5.0, 0.0),
        (5.0, 4.0),
        (0.0, 4.0),
    ]
    tri = [(2.0, 1.0), (3.0, 1.0), (2.5, tip_y)]
    shapes = [gaps._obstacle([(*q[k - 1], *v) for k, v in enumerate(q)], 0.0, q) for q in (u, tri)]
    return [*shapes, wall((2.5, 3.0), (2.5, 3.0))]


# the touch (or a seam a hair off it, plugged by the post) closes the pair at the tip; the
# 1.0 m slits beside the triangle's base are still measured, one each side
@pytest.mark.parametrize("tip_y", [3.0, 3.0 - 1e-10, 3.0 - 1e-7])
def test_a_touch_leaves_the_slits_elsewhere_between_the_pair(tip_y: float) -> None:
    items = u_round_a_triangle(tip_y)
    found = gaps._open_gaps(items[0], items[1], 2.0, 0.5, gaps.build_index(items), (0, 1))
    assert sorted((round(g.width, 6), round(g.middle[0], 6)) for g in found) == [
        (1.0, 1.5),
        (1.0, 3.5),
    ]


@pytest.mark.parametrize(
    ("value", "digits", "expect"),
    [
        (1.95, 1, 2.0),  # halfway goes up: 1.95 m passes as 2.0
        (0.45, 1, 0.5),  # narrow, not closed
        (1.05, 1, 1.1),
        (22.55, 1, 22.6),
        (1.235, 2, 1.24),
        (1.94, 1, 1.9),
        (1.96, 1, 2.0),
        (0.44, 1, 0.4),
    ],
)
@pytest.mark.parametrize("ulps", [-3, -1, 0, 1, 3])
def test_a_rounding_within_float_noise_of_halfway_goes_up(value, digits, expect, ulps) -> None:
    assert gaps.rounded(nudged_value(value, ulps), digits) == expect


def lane(x: float, ulps: int) -> list[gaps.Obstacle]:
    """Two upright parallel walls, the right one at `x` with its ends moved across by `ulps`."""
    right = (nudged_value(x, ulps), 5.0), (nudged_value(x, -ulps), 15.0)
    return [wall((10.0, 5.0), (10.0, 15.0)), wall(*right)]


# the gap along a stretch of upright parallel faces is the topmost, whatever the ulps
@pytest.mark.parametrize("ulps", [-3, -2, -1, 0, 1, 2, 3])
def test_parallel_faces_give_the_same_gap_after_float_noise(ulps: int) -> None:
    items = lane(11.9, ulps)
    gap = gaps._narrowest_open(items[0], items[1], 2.0, gaps.build_index(items), (0, 1))
    assert gap is not None
    assert (round(gap.middle[1], 6), round(gap.width, 6)) == (5.0, 1.5)


# a gap of exactly 2.0 m is at the limit: no gap, however the width computes
@pytest.mark.parametrize("ulps", [-3, -1, 0, 1, 3])
def test_a_gap_of_two_metres_is_at_the_limit_after_float_noise(ulps: int) -> None:
    items = lane(nudged_value(12.4, ulps), 0)
    assert gaps._narrowest_open(items[0], items[1], 2.0, gaps.build_index(items), (0, 1)) is None


@pytest.mark.parametrize(
    ("value", "expect"), [(1.45, 1.5), (10.25, 10.3), (22.55, 22.6), (1.44, 1.4)]
)
@pytest.mark.parametrize("ulps", [-3, -1, 0, 1, 3])
def test_a_markers_shown_position_is_the_same_after_float_noise(value, expect, ulps) -> None:
    assert pw.shown(nudged_value(value, ulps)) == expect


@pytest.mark.parametrize("seed, count", [(27, 12), (42, 13), (161, 14), (226, 14)])
def test_floor_walls_and_the_maps_edge_shut_in_keeps_its_passages(seed: int, count: int) -> None:
    # a corner pocket between walls and the map's edge is a walled room, however a crack far
    # along the outline lets the margin round to it
    assert run_rule(9, random_map(40, seed, covers=12)).value == count


def shifted(layout: Layout, d: float) -> Layout:
    data = layout.model_dump(mode="json")
    move = lambda p: [p[0] + d, p[1] + d]  # noqa: E731
    data["walls"] = [{**w, "a": move(w["a"]), "b": move(w["b"])} for w in data["walls"]]
    data["covers"] = [{**c, "points": [move(p) for p in c["points"]]} for c in data["covers"]]
    data["markers"] = {k: move(v) for k, v in data["markers"].items()}
    data["outside"] = [move(p) for p in data["outside"]]
    return Layout.model_validate(data)


def test_floor_nobody_reaches_is_the_same_when_the_map_moves_5_cm() -> None:
    layout = random_map(40, 27, covers=12)
    assert run_rule(9, shifted(layout, 0.05)).value == run_rule(9, layout).value == 12


def test_floor_past_the_barrier_lines_lets_nobody_round_to_a_gap() -> None:
    # random map 42 moved 5 cm: floor left past the barrier lines must not carry the walls alone
    # round the map to the gap at the bottom edge, through a crack 8 m away
    result = run_rule(9, shifted(random_map(40, 42, covers=12), 0.05))
    assert result.value == 14 and (22.7, 59.4) in result.location
