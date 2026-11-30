"""The open edges' closing search against the plain one it speeds up, on random loose outlines."""

import random
from pathlib import Path

import numpy as np
import pytest

import app.rules.border as border
from app.fixes.actions import ActionRefused
from app.fixes.fences import AddBorder, AddFence, _keeps_the_map, add_border, add_fence, openings
from app.layout import Layout
from app.rules.border import ON_LINE_M, at_the_box, open_edges
from app.rules.grid import WALL_THICKNESS_M, Grid, _mark_capsule
from app.rules.map_area import _reached, _wall_ends, cut_off_ground
from tests.test_rules_geometry import make

pytestmark = pytest.mark.real_stages
PAPER = Path(__file__).parent / "fixtures" / "paper-sketch.layout.json"


def reference(layout, grid, reached, beside, line, max_gap, config):
    """The plain search: nearest end first, a full walk per end, as first proven on the cases."""
    if not layout.walls:
        return grid, reached, []
    ends = _wall_ends(layout)
    asked = np.zeros(grid.shape, bool)
    for cut in cut_off_ground(layout, Grid.from_layout(layout), config):
        asked |= cut.region
    found = []
    for end in ends.ends[~ends.joined]:
        p = (float(end[0]), float(end[1]))
        s, d = line.project(p)
        if ON_LINE_M < d <= max_gap:
            found.append((d, p, line.at(s)))
    closings = []
    for _, p, foot in sorted(found):
        mark = np.zeros(grid.shape, bool)
        _mark_capsule(mark, grid.cell_m, p, foot, WALL_THICKNESS_M / 2)
        after = _reached(layout, grid.with_blocked(mark))
        lost = reached & ~after & ~mark
        if (lost & beside).any() and not (lost & asked).any():
            grid, reached = grid.with_blocked(mark), after
            closings.append((p, foot))
    return grid, reached, closings


def loose(seed: int) -> Layout | None:
    """A 40 x 20 m outline with a slanted left wall, a short right wall and strokes at the top."""
    rng = random.Random(seed)
    oy, ox = rng.uniform(0, 1), rng.uniform(0, 1)
    walls = [((5 + ox, 25 + oy), (45 + ox, 25 + oy))]
    walls.append(((45 + ox, 25 + oy), (45 + ox, 5 + oy + rng.uniform(0.3, 6))))
    walls.append(((5 + ox + rng.uniform(0, 3), 5 + oy + rng.uniform(0, 3)), (5 + ox, 25 + oy)))
    for _ in range(rng.randint(1, 5)):
        x, y = rng.uniform(6, 44) + ox, rng.uniform(5, 9) + oy
        walls.append(((x, y), (x + rng.uniform(-6, 6), y + rng.uniform(1, 8))))
    walls.append(((rng.uniform(10, 40) + ox, 5 + oy), (45 + ox, 5 + oy + rng.uniform(0.3, 3))))
    try:
        return make(
            size=(55.0, 35.0),
            walls=walls,
            a=(12 + ox, 18 + oy),
            b=(38 + ox, 20 + oy),
            x=(25 + ox, 22 + oy),
        )
    except ValueError:
        return None


REVIEWED = make(  # a closing here crosses the slanted left wall; the open edge must stay
    size=(55.0, 35.0),
    walls=[
        ((5.109583909283564, 25.376549785818487), (45.109583909283565, 25.376549785818487)),
        ((45.109583909283565, 25.376549785818487), (45.109583909283565, 7.44192364303885)),
        ((5.9310052470700665, 6.786006695798187), (5.109583909283564, 25.376549785818487)),
        ((23.090131377808962, 6.906302162263829), (18.312507200545802, 12.258346347222577)),
        ((11.104276307536823, 7.898119535778456), (7.255210453571893, 10.250278706703725)),
        ((7.495688044520822, 7.229209416377557), (9.9429276899513, 8.932234478656072)),
        ((11.080332383826134, 5.376549785818485), (45.109583909283565, 8.342568137992439)),
    ],
    a=(12.109583909283563, 18.376549785818487),
    b=(38.109583909283565, 20.376549785818487),
    x=(25.109583909283565, 22.376549785818487),
)
MAPS = [m for m in (loose(seed) for seed in range(300)) if m is not None] + [REVIEWED]


def test_the_closings_are_those_of_the_plain_search(monkeypatch):
    fast = border._closings
    seen = []

    def both(layout, grid, reached, *args):
        grid_f, reached_f, closings_f, _ = fast(layout, grid, reached, *args)
        grid_r, reached_r, closings_r = reference(layout, grid, reached, *args)
        seen.append(closings_r)
        assert closings_f == closings_r
        assert (reached_f == reached_r).all() and (grid_f.blocked == grid_r.blocked).all()
        return grid_f, reached_f, closings_f, _

    monkeypatch.setattr(border, "_closings", both)
    for layout in MAPS:
        border._open_edges.cache_clear()
        open_edges(layout)
    border._open_edges.cache_clear()
    assert len(seen) == len(MAPS) > 250 and sum(map(bool, seen)) > 50  # closings do happen


def fenced(layout: Layout) -> Layout | None:
    """Every open edge and gap fenced; None when a border fence would change the map area."""
    after = layout
    for e in open_edges(layout):
        nxt = add_border(after, AddBorder(points=list(e.points), ring=e.ring))
        try:
            _keeps_the_map(layout, nxt)
        except ActionRefused:
            return None
        after = nxt
    for a, b in openings(layout):
        after = add_fence(after, AddFence(a=a, b=b))
    return after


@pytest.mark.parametrize("start", range(0, 300, 50))
def test_fencing_every_edge_and_gap_seals_the_map(start):
    for layout in MAPS[start : start + 50]:
        after = fenced(layout)
        assert after is None or not at_the_box(after).any()


def test_the_reviewed_map_keeps_its_open_edge():
    assert at_the_box(REVIEWED).any()
    assert open_edges(REVIEWED)
    assert not at_the_box(fenced(REVIEWED)).any()


def test_a_border_fence_that_would_change_the_map_area_is_refused():
    paper = Layout.model_validate_json(PAPER.read_text())  # the bottom-left answered outside
    _keeps_the_map(paper, add_border(paper, AddBorder(points=[(30.0, 20.0), (32.0, 20.0)])))
    behind = add_border(paper, AddBorder(points=[(9.0, 46.5), (10.0, 46.5)]))  # drawn in there
    with pytest.raises(ActionRefused, match="back onto the map"):
        _keeps_the_map(paper, behind)
