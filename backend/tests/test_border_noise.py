"""Open edges and barrier lines are the drawing's when a map moves by a few ulps."""

import math
import random

import pytest

from app.fixes.fences import AddBorder, _candidates, borders, openings
from app.layout import Layout
from app.rules.base import RuleContext, run_rule
from app.rules.border import barrier_lines, box_corners, open_edges
from app.rules.grid import Grid
from app.rules.map_area import map_area
from tests.test_rule9_edge_noise import nudged
from tests.test_rule9_edge_noise import snapped as snapped_map
from tests.test_rules_sightlines import random_map


def lines(layout: Layout) -> list:
    """The barrier lines as rule 9 reads them: on the layout without approved fences."""
    base = layout.model_copy(update={"covers": [c for c in layout.covers if not c.fence]})
    grid = Grid.from_layout(base)
    config = RuleContext(base).config
    return barrier_lines(base, grid, map_area(base, grid, config), config)


def ends(found: list) -> set:
    return {(round(x, 2), round(y, 2)) for seg in found for x, y in seg}


def same_after_noise(d: dict, key: str) -> list:
    """The drawing's barrier lines, checked equal (and rule 9 too) under the nudge `key`."""
    plain, noisy = Layout.model_validate(d), Layout.model_validate(nudged(d, random.Random(key)))
    assert lines(noisy) == lines(plain)
    assert open_edges(noisy) == open_edges(plain)
    a, b = run_rule(9, plain), run_rule(9, noisy)
    assert (b.value, sorted(b.location)) == (a.value, sorted(a.location))
    return lines(plain)


# r2: a step 0.2 m from a wall's centre line; r43: a wall end as far from the top line as from the
# right one; r20, r52: two free ends as far from the line, closed in turn; r251: an end 0.4 m
# from a wall, joined or free; r469: a gap exactly 4 m, closed or open. As drawn, each keeps:
@pytest.mark.parametrize(
    ("key", "has", "lacks"),
    [
        ("r2-0", {(75.7, 58.33)}, {(75.75, 58.33)}),
        ("r43-0", {(79.5, 4.75)}, {(77.84, 3.89)}),
        ("r20-2", set(), {(53.3, 5.09)}),
        ("r52-2", set(), {(79.5, 26.39)}),
        ("r251-0", {(37.95, 59.5)}, {(42.37, 57.89)}),
        ("r469-0", {(40.39, 59.5), (36.39, 59.5)}, {(40.2, 59.5)}),
    ],
)
def test_a_random_map_keeps_its_barrier_lines_under_float_noise(key, has, lacks) -> None:
    d = random_map(40, int(key[1:].split("-")[0]), covers=12).model_dump(mode="json")
    found = ends(same_after_noise(d, key))
    assert has <= found
    assert not lacks & found


def u_open_at_the_top(*walls) -> dict:
    """A 40 x 30 m sheet: walls left, bottom and right (to y 6), the top open, and `walls`."""
    outline = [((2, 2), (2, 28)), ((2, 28), (38, 28)), ((38, 28), (38, 6))]
    return {
        "version": 1,
        "size_m": [40.0, 30.0],
        "walls": [{"a": list(a), "b": list(b)} for a, b in [*outline, *walls]],
        "covers": [],
        "markers": {"spawn_a": [6.0, 15.0], "spawn_b": [34.0, 15.0], "objective": [20.0, 20.0]},
    }


@pytest.mark.parametrize(
    ("name", "walls", "expected"),
    [
        # a wall crossing the top line at x 20: steps land exactly on both walls' faces
        (
            "step",
            [((20.0, 2.0), (20.0, 10.0)), ((20.0, 2.0), (38.0, 2.0))],
            [(2.15, 2.0), (19.8, 2.0)],
        ),
        # a free end at (36, 4), 2 m from the top line and from the right one
        ("corner", [((38.0, 5.0), (36.0, 4.0))], [(2.15, 2.0), (35.95, 2.0), (36.0, 4.0)]),
    ],
)
@pytest.mark.parametrize("t", range(6))
def test_an_edge_on_a_tie_ends_where_drawn_under_float_noise(name, walls, expected, t) -> None:
    d = u_open_at_the_top(*walls)
    if name == "step":
        d["walls"][2] = {"a": [38.0, 28.0], "b": [38.0, 2.0]}
    same_after_noise(d, f"{name}-{t}")
    (edge,) = open_edges(Layout.model_validate(d))
    assert [(round(x, 3), round(y, 3)) for x, y in edge.points] == expected


INSIDE = {"spawn_a": [30.0, 25.0], "spawn_b": [50.0, 35.0], "objective": [40.0, 30.0]}


def tie_map(key: str) -> dict:
    """random_map's seed as drawn (r), snapped (s) or with the markers inside (i)."""
    seed = int(key[1:].split("-")[0])
    if key[0] == "s":
        return snapped_map(seed)
    d = random_map(40, seed, covers=12).model_dump(mode="json")
    return d | {"markers": INSIDE} if key[0] == "i" else d


def same_with_own_points(found: list, drawn: list, layout: Layout) -> None:
    """Point lists equal within 1e-9 m; a point near a wall end or box corner is exactly it."""
    assert [len(f) for f in found] == [len(d) for d in drawn]
    for f, d in zip(found, drawn, strict=True):
        assert max(math.dist(p, q) for p, q in zip(f, d, strict=True)) < 1e-9
    own = [p for w in layout.walls for p in (w.a, w.b)] + box_corners(layout)
    for p in (p for f in found for p in f):
        assert all(p == e for e in own if math.dist(p, e) < 1e-6)  # stored as the layout's own


# a gap exactly 4 m long (r469, s469, i469) or an end 0.4 m from a wall (r251): the fence cards'
# gaps and edges read as drawn, with the layout's own end points
@pytest.mark.parametrize("key", ["r469-0", "s469-0", "i469-2", "r251-0"])
def test_the_fence_cards_read_as_drawn_under_float_noise(key) -> None:
    d = tie_map(key)
    plain, noisy = Layout.model_validate(d), Layout.model_validate(nudged(d, random.Random(key)))
    found, drawn = borders(noisy), borders(plain)
    assert [(e.ring, e.cells, e.length_m) for e in found] == [
        (e.ring, e.cells, e.length_m) for e in drawn
    ]
    same_with_own_points(stored(noisy), stored(plain), noisy)
    same_with_own_points(openings(noisy), openings(plain), noisy)


def stored(layout: Layout) -> list[list]:
    """The points each border card's fence would store."""
    found = [c.action for c in _candidates(layout) if isinstance(c.action, AddBorder)]
    return [list(map(tuple, a.points)) for a in found]


def test_a_border_card_stores_a_wall_end_with_many_decimals_as_drawn() -> None:
    end = (36.00000000012345, 3.50000000034567)
    layout = Layout.model_validate(u_open_at_the_top(((38.0, 5.0), end)))
    (points,) = stored(layout)
    assert end in points


def test_a_wall_on_the_edge_of_a_sheet_sized_to_ten_decimals_is_read() -> None:
    w = 39.9999999996
    d = u_open_at_the_top() | {"size_m": [w, 30.0]}
    d["walls"][1]["b"] = [w, 28.0]
    d["walls"][2] = {"a": [w, 28.0], "b": [w, 6.0]}
    layout = Layout.model_validate(d)
    assert len(borders(layout)) == 1
    assert run_rule(9, layout).value == 0


def card_points(action) -> list:
    if isinstance(action, AddBorder):
        return list(map(tuple, action.points))
    return [tuple(action.a), tuple(action.b)]


# ties at 0.05 m on a gap's width or middle, a gap's foot on another wall's end, a marker's
# distance on .x5: every card reads and is worded as drawn, and stores the layout's own points
@pytest.mark.parametrize(
    "key",
    "s10-0 s10-1 s1-1 i1-1 s505-1 s14-1 s20-0 s20-1 s21-0 s23-1 s15-0 s21-1 s23-0 s469-1 i21-0 "
    "i21-1 i23-0 i469-0 i469-1 r11-0 r17-1 r382-0".split(),
)
def test_every_fence_card_reads_as_drawn_under_float_noise(key) -> None:
    d = tie_map(key)
    plain, noisy = Layout.model_validate(d), Layout.model_validate(nudged(d, random.Random(key)))
    found, drawn = _candidates(noisy), _candidates(plain)
    assert [(c.label, c.where) for c in found] == [(c.label, c.where) for c in drawn]
    for c, e in zip(found, drawn, strict=True):
        holes = [getattr(x.action, "holes", []) for x in (c, e)]
        assert [v for h in holes[0] for v in h] == pytest.approx([v for h in holes[1] for v in h])
    same_with_own_points(
        [card_points(c.action) for c in found], [card_points(c.action) for c in drawn], noisy
    )
