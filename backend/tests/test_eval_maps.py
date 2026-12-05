"""The hand-drawn eval maps: valid layouts, easy to copy by hand, fair or planted as described."""

import json
import math
from pathlib import Path

import pytest

from app.agent.check_stage import check_layout
from app.layout import Layout
from app.rules.base import RuleContext
from app.rules.gaps import find_gaps, rounded
from scripts.make_eval_maps import MAPS, OUT, SHIFT, H, W, layout_json, mirror, to_layout, turn
from scripts.make_eval_sheets import gaps, open_ends, seg_point, touching

NAMES = [m.name for m in MAPS]
PLANTED = [m for m in MAPS if m.base]
LOW_MAX_M, FULL_MIN_M = 5.0, 10.0  # longest side; the reader splits at 7.2 m
LOW_MIN_M = 2.2  # a smaller box drawn with a 1.5 mm pen reads as a letter
GAP_MIN_M = 6.0  # an open wall end from any wall it is not joined to
OPENING_M = 4.0  # rule 9's gaps under this, clear of the wall thickness, are openings
IGNORED_M = 5.5  # the scorer ignores reading gaps where key obstacles stand 4 to 5.5 m clear
SLIP_M = 0.5
OPEN_MIN_M = 3.5  # an open one: 3 m so two 0.5 m slips leave 2 m, and room to spare
NARROW_M = (1.0, 1.5)  # a narrow one: one 0.5 m slip either way keeps it narrow
NARROW = {"03-rooms": 2}  # the planned narrow openings; none elsewhere
CLEAR_M = 3.0  # markers from walls and covers
PIECE_MIN_M = 8.0  # joined walls this long or longer are not read as a letter
MOVE_CAP_M = 0.2 * (W + 2 * SHIFT)  # a fix may move a marker this far

Point = tuple[float, float]


def load(name: str) -> Layout:
    return Layout.model_validate_json((OUT / f"{name}.layout.json").read_text())


def parts(layout: Layout) -> tuple[list, list, dict]:
    walls = [(w.a, w.b) for w in layout.walls]
    covers = [(c.points, c.height) for c in layout.covers]
    m = layout.markers
    return walls, covers, {"A": m.spawn_a, "B": m.spawn_b, "X": m.objective}


def edges(points: list[Point]) -> list[tuple[Point, Point]]:
    return list(zip(points, points[1:] + points[:1], strict=True))


def crosses(a: Point, b: Point, c: Point, d: Point) -> bool:
    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    return side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0


def apart(s: tuple[Point, Point], t: tuple[Point, Point]) -> float:
    if crosses(*s, *t):
        return 0.0
    ends = [(p, t) for p in s] + [(p, s) for p in t]
    return min(math.dist(p, seg_point(p, *seg)) for p, seg in ends)


def longest_side(points: list[Point]) -> float:
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return max(max(xs) - min(xs), max(ys) - min(ys))


def canonical(layout: Layout, move=lambda p: p) -> tuple:
    """The layout as sets, every point moved; spawns kept apart from X."""

    def p(q: Point) -> Point:
        x, y = move((q[0] - SHIFT, q[1] - SHIFT))
        return (round(x, 6), round(y, 6))

    walls, covers, markers = parts(layout)
    return (
        frozenset(frozenset((p(a), p(b))) for a, b in walls),
        frozenset((frozenset(map(p, pts)), h) for pts, h in covers),
        frozenset({p(markers["A"]), p(markers["B"])}),
        p(markers["X"]),
    )


def symmetric(layout: Layout) -> bool:
    """A mirror or a half turn about the centre maps the map onto itself, spawn A onto B."""
    return any(canonical(layout) == canonical(layout, move) for move in (mirror, turn))


@pytest.mark.parametrize("name", NAMES)
def test_an_eval_map_is_a_valid_layout_as_written_by_its_script(name):
    layout = load(name)
    build = next(m for m in MAPS if m.name == name).build
    assert (OUT / f"{name}.layout.json").read_text() == layout_json(to_layout(build()))
    assert layout.size_m == (W + 2 * SHIFT, H + 2 * SHIFT)
    assert 8 <= len(layout.walls) <= 20 and len(layout.covers) <= 10


@pytest.mark.parametrize("name", NAMES)
def test_covers_are_clearly_small_or_large(name):
    for points, height in parts(load(name))[1]:
        side = longest_side(points)
        assert LOW_MIN_M - 1e-9 <= side <= LOW_MAX_M if height == "low" else side >= FULL_MIN_M


@pytest.mark.parametrize("name", NAMES)
def test_gaps_and_open_ends_are_clearly_wide(name):
    walls = parts(load(name))[0]
    for i, end in open_ends(walls):
        others = [w for j, w in enumerate(walls) if j not in touching(walls, i)]
        assert min(math.dist(end, seg_point(end, *w)) for w in others) >= GAP_MIN_M - 1e-9
    for i, s in enumerate(walls):
        near = touching(walls, i)
        assert all(apart(s, t) >= GAP_MIN_M - 1e-9 for j, t in enumerate(walls) if j not in near)


@pytest.mark.parametrize("name", NAMES)
def test_no_wall_piece_is_letter_sized(name):
    walls = parts(load(name))[0]
    seen: set[int] = set()
    for i in range(len(walls)):
        if i in seen:
            continue
        piece, todo = set(), [i]
        while todo:
            j = todo.pop()
            if j not in piece:
                piece.add(j)
                todo += touching(walls, j) - piece
        seen |= piece
        assert longest_side([p for j in piece for p in walls[j]]) >= PIECE_MIN_M


KEYS = [(m.name, m.build) for m in MAPS] + [(f"{m.name} base", m.base) for m in PLANTED]


@pytest.mark.parametrize(("name", "build"), KEYS, ids=[k for k, _ in KEYS])
def test_openings_are_clearly_open_or_planned_narrow(name, build):
    layout = to_layout(build())
    widths = [rounded(g.width, 2) for g in find_gaps(RuleContext(layout), OPENING_M)]
    narrow = [w for w in widths if w < OPEN_MIN_M]
    assert all(NARROW_M[0] <= w <= NARROW_M[1] for w in narrow), widths
    assert len(narrow) == NARROW.get(name.removesuffix(" base"), 0), widths


def test_a_two_sided_slip_never_turns_a_key_pair_into_an_opening_the_scorer_counts():
    assert IGNORED_M - 2 * SLIP_M >= OPENING_M


@pytest.mark.parametrize("name", NAMES)
def test_markers_stand_clear(name):
    walls, covers, markers = parts(load(name))
    for p in markers.values():
        segs = walls + [e for points, _ in covers for e in edges(points)]
        assert min(math.dist(p, seg_point(p, *s)) for s in segs) >= CLEAR_M


def test_the_set_has_what_the_reading_eval_needs():
    layouts = [load(n) for n in NAMES]
    heights = {c.height for lay in layouts for c in lay.covers}
    slanted = any(w.a[0] != w.b[0] and w.a[1] != w.b[1] for lay in layouts for w in lay.walls)
    assert heights == {"low", "full"} and slanted
    assert sum(bool(gaps(parts(lay)[0])) for lay in layouts) >= 4
    assert len(PLANTED) >= 3


@pytest.mark.parametrize("name", [m.name for m in MAPS if not m.base])
def test_a_fair_map_is_symmetric_and_passes_the_must_rules(name):
    layout = load(name)
    assert symmetric(layout)
    assert check_layout(layout.model_dump(mode="json"))["passed"]


@pytest.mark.parametrize("m", PLANTED, ids=lambda m: m.name)
def test_a_planted_map_is_its_fair_base_with_one_undoable_change(m):
    base, planted = to_layout(m.base()), load(m.name)
    assert symmetric(base) and not symmetric(planted)
    assert check_layout(base.model_dump(mode="json"))["passed"]
    b, p = canonical(base), canonical(planted)
    changed = [k for k in range(4) if b[k] != p[k]]
    assert len(changed) == 1
    if changed == [1]:  # covers removed, nothing else
        assert p[1] < b[1]
    else:
        before, after = parts(base)[2].values(), parts(planted)[2].values()
        moved = [math.dist(q, r) for q, r in zip(before, after, strict=True)]
        assert sum(d > 0 for d in moved) == 1 and max(moved) <= MOVE_CAP_M


def test_spawn_in_the_open_fails_its_must_rules():
    checked = check_layout(load("08-spawn-a-open").model_dump(mode="json"))
    failing = {r["id"] for r in checked["rules"] if not r["passed"] and r["kind"] == "must"}
    assert {3, 5} <= failing


def test_the_answer_keys_are_plain_json():
    for name in NAMES:
        data = json.loads(Path(OUT / f"{name}.layout.json").read_text())
        assert data["theme"] is None and data["outside"] == []
