"""Rules 9 (passages wide enough) and 10 (no sealed areas): passing and failing layouts."""

import math
import time
from pathlib import Path

import pytest

from app.layout import Layout
from app.rules.base import RuleContext, load_rules, run_rule

FIXTURES = Path(__file__).parent / "fixtures"


def make(walls=(), covers=(), a=(1.0, 5.0), b=(19.0, 5.0), x=(10.0, 2.0), size=(40.0, 30.0)):
    return Layout.model_validate(
        {
            "version": 1,
            "size_m": list(size),
            "walls": [{"a": list(p), "b": list(q)} for p, q in walls],
            "covers": [{"points": pts, "height": h} for pts, h in covers],
            "markers": {"spawn_a": list(a), "spawn_b": list(b), "objective": list(x)},
        }
    )


def box(x0, y0, x1, y1):
    return [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]


def rect(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


OUTLINE = box(1.0, 1.0, 39.0, 29.0)
A, B = (3.0, 3.0), (37.0, 27.0)


def scene(walls=(), covers=(), **kw):
    """A closed outline with both spawns inside, plus the given walls and covers."""
    return make(walls=OUTLINE + list(walls), covers=covers, a=A, b=B, **kw)


def divider(door_m: float, top: float = 10.0):
    """A wall across the whole map at x = 20 with a door of `door_m` clear metres."""
    return [((20.0, 1.0), (20.0, top)), ((20.0, top + door_m + 0.4), (20.0, 29.0))]


# --- rule 9 -------------------------------------------------------------------------------------


def test_registry_has_rules_9_and_10():
    assert {9, 10} <= set(load_rules())


def test_rule9_passes_with_a_wide_door():
    r = run_rule(9, scene(divider(3.0)))
    assert r.passed and r.kind == "must" and r.id == 9
    assert r.value == 0.0 and r.threshold == 0.0 and r.location == []
    assert "at least 2.0 m" in r.explanation


def test_rule9_fails_with_a_narrow_door():
    r = run_rule(9, scene(divider(1.0)))
    assert not r.passed and r.value == 1.0
    assert "only 1.0 m" in r.explanation and "(20.0, 10.7)" in r.explanation
    assert r.location == [(20.0, 10.7)]


@pytest.mark.parametrize("offset", [0.0, 0.13, 0.25, 0.37, 0.5, 0.77])
def test_rule9_a_two_metre_door_passes_wherever_it_sits_on_the_grid(offset):
    assert run_rule(9, scene(divider(2.0, top=8.0 + offset))).passed
    assert not run_rule(9, scene(divider(1.8, top=8.0 + offset))).passed


def test_rule9_threshold_and_verdict_agree_after_rounding():
    for door in (1.94, 1.96, 2.0, 2.04):
        r = run_rule(9, scene(divider(door)))
        assert r.passed == (round(door, 1) >= 2.0)
        if not r.passed:
            assert f"only {round(door, 1)} m" in r.explanation


def test_rule9_closed_gaps_pass():
    corner = [((5.0, 5.0), (15.0, 5.0)), ((15.0, 5.0), (15.0, 12.0))]
    assert run_rule(9, scene(corner)).passed  # walls that meet


@pytest.mark.parametrize("door, narrow", [(0.3, False), (0.44, False), (0.46, True), (0.54, True)])
def test_rule9_a_gap_under_half_a_metre_counts_as_closed(door, narrow):
    r = run_rule(9, scene(divider(door)))
    assert r.passed != narrow
    if narrow:
        assert "only 0.5 m" in r.explanation


def test_rule9_a_jog_in_a_wall_is_not_a_gap():
    # walls 1 and 3 are 1 m apart, but wall 2 joins them
    jog = [((10.0, 5.0), (10.0, 9.0)), ((10.0, 9.0), (11.0, 9.0)), ((11.0, 9.0), (11.0, 14.0))]
    assert run_rule(9, scene(jog)).passed


@pytest.mark.parametrize("top", [5.0, 7.3, 10.0, 14.2, 20.6])
def test_rule9_a_wall_joining_the_door_jamb_does_not_hide_the_door(top):
    t_junction = divider(1.0, top) + [((20.0, top), (24.0, top))]
    r = run_rule(9, scene(t_junction))
    assert not r.passed and r.value == 1.0


@pytest.mark.parametrize("top", [5.0, 7.3, 10.0, 14.2, 20.6])
def test_rule9_cross_walls_at_both_jambs_count_the_door_once(top):
    cross = [((17.0, top), (23.0, top)), ((17.0, top + 1.4), (23.0, top + 1.4))]
    r = run_rule(9, scene(divider(1.0, top) + cross))
    assert not r.passed and r.value == 1.0 and len(r.location) == 1


def test_rule9_a_cover_in_the_way_fills_the_gap():
    blocker = [(rect(19.5, 10.2, 20.5, 11.2), "full")]  # plugs the 1.0 m door
    assert run_rule(9, scene(divider(1.0), covers=blocker)).passed


def rooms(clear: float):
    """Two rooms joined by a 10 m corridor `clear` metres wide."""
    low, high = 13.0 - clear / 2 - 0.2, 13.0 + clear / 2 + 0.2
    left = box(4, 8, 14, 18)[:1] + box(4, 8, 14, 18)[2:]
    left += [((14, 8), (14, low)), ((14, high), (14, 18))]
    right = box(24, 8, 34, 18)[:3] + [((24, 18), (24, high)), ((24, low), (24, 8))]
    return left + right + [((14, low), (24, low)), ((14, high), (24, high))]


def test_rule9_a_narrow_corridor_between_two_rooms_fails():
    layout = lambda clear: make(  # noqa: E731
        walls=OUTLINE + rooms(clear), a=(8.0, 13.0), b=(30.0, 13.0), x=(20.0, 5.0)
    )
    r = run_rule(9, layout(1.0))
    assert not r.passed and r.value == 1.0 and "only 1.0 m" in r.explanation
    assert run_rule(9, layout(2.4)).passed


def test_rule9_a_narrow_dead_end_corridor_fails():
    def corridor(clear):
        left, right = 20.0 - clear / 2 - 0.2, 20.0 + clear / 2 + 0.2
        return scene([((left, 1.0), (left, 9.0)), ((right, 1.0), (right, 9.0))])

    r = run_rule(9, corridor(1.0))
    assert not r.passed and r.value == 1.0
    assert run_rule(9, corridor(2.4)).passed


def test_rule9_covers_in_open_ground_are_not_passages():
    near = [(rect(10, 10, 12, 12), "full"), (rect(13, 10, 15, 12), "full")]
    assert run_rule(9, scene(covers=near)).passed  # free ground all round
    crate = [(rect(2.5, 5, 3.5, 6), "full")]
    assert run_rule(9, scene(covers=crate)).passed  # 1.3 m from the outline, easy to walk round


def test_rule9_a_row_of_covers_counts_its_inner_gaps():
    # seven 2 m crates 1 m apart: walking round the 20 m row is the long way, so the gaps count
    row = [(rect(10 + 3 * i, 14, 12 + 3 * i, 16), "full") for i in range(7)]
    r = run_rule(9, scene(covers=row))
    assert not r.passed and r.value == 4.0
    assert sorted(x for x, _ in r.location) == [15.5, 18.5, 21.5, 24.5]


def test_rule9_a_long_alley_between_a_wall_and_a_cover_fails():
    # 14 m of cover 1.3 m from the outline: the way through is the alley
    long_cover = [(rect(2.5, 5, 4.5, 19), "full")]
    r = run_rule(9, scene(covers=long_cover))
    assert not r.passed and "only 1.3 m" in r.explanation


def test_rule9_counts_each_passage_once():
    two = [((20.0, 1.0), (20.0, 6.0)), ((20.0, 7.4), (20.0, 15.0)), ((20.0, 16.4), (20.0, 29.0))]
    r = run_rule(9, scene(two))
    assert not r.passed and r.value == 2.0
    assert "2 passages" in r.explanation and len(r.location) == 2


def _ring_layout(n):
    def point(k):
        return 40 + 30 * math.cos(2 * math.pi * k / n), 35 + 30 * math.sin(2 * math.pi * k / n)

    ring = [(point(k), point(k + 1)) for k in range(n)]
    return make(walls=ring, a=(30.0, 35.0), b=(50.0, 35.0), x=(40.0, 30.0), size=(80.0, 70.0))


def _timed(layout):
    start = time.process_time()
    results = run_rule(9, layout), run_rule(10, layout)
    return time.process_time() - start, results


def test_rule9_a_ring_of_400_pieces_scales_linearly_and_is_clean():
    small, big = _ring_layout(40), _ring_layout(400)
    _timed(small)  # warm-up
    t_small = t_big = float("inf")
    for _ in range(5):  # alternate so a busy moment hits both sizes
        t_small = min(t_small, _timed(small)[0])
        t, (r9, r10) = _timed(big)
        t_big = min(t_big, t)
    assert r9.passed and r10.passed
    # CPU time, so load barely matters; 10x the pieces: linear is about 7x, quadratic 50x or more
    assert t_big < 20 * t_small + 0.02


@pytest.mark.parametrize("behind", [1.2, 1.5, 1.9, 2.3])
def test_rule9_a_crate_behind_the_door_does_not_hide_it(behind):
    crate = [(rect(20 + behind - 0.3, 10.4, 20 + behind + 0.3, 11.0), "full")]
    r = run_rule(9, scene(divider(1.0), covers=crate))
    assert not r.passed and r.value == 1.0 and "wide;" in r.explanation


def test_rule9_two_doors_across_a_room_are_two_passages():
    left = [((10.0, 10.0), (10.0, 14.3)), ((10.0, 15.7), (10.0, 20.0))]
    right = [((20.0, 10.0), (20.0, 14.3)), ((20.0, 15.7), (20.0, 20.0))]
    room_walls = [((10.0, 10.0), (20.0, 10.0)), ((10.0, 20.0), (20.0, 20.0))]
    r = run_rule(9, scene(left + right + room_walls))
    assert not r.passed and r.value == 2.0 and len(r.location) == 2


def test_rule9_two_doors_on_opposite_sides_of_a_hallway_are_two_passages():
    top = [((8.0, 13.3), (13.3, 13.3)), ((14.7, 13.3), (32.0, 13.3))]
    bottom = [
        ((8.0, 16.7), (19.3, 16.7)),
        ((20.7, 16.7), (32.0, 16.7)),
    ]  # 3.0 m hall, doors 6 m apart
    r = run_rule(9, scene(top + bottom))
    assert not r.passed and r.value == 2.0 and len(r.location) == 2


def slanted_outline(gap: float, outside: bool):
    """A four-sided outline whose top wall slants, with a gap `gap` m clear in its middle; with
    `outside` the user said the wedge of sheet above it is outside the map."""
    corners = [(5.0, 5.0), (35.0, 3.0), (37.0, 27.0), (3.0, 25.0)]
    (ax, ay), (bx, by) = corners[0], corners[1]
    length = math.hypot(bx - ax, by - ay)
    at = lambda d: (ax + (bx - ax) * d / length, ay + (by - ay) * d / length)  # noqa: E731
    half = length / 2
    walls = [(corners[0], at(half - gap / 2 - 0.2)), (at(half + gap / 2 + 0.2), corners[1])]
    walls += [(corners[k], corners[(k + 1) % 4]) for k in (1, 2, 3)]
    layout = make(walls=walls, a=(8.0, 20.0), b=(30.0, 20.0), x=(20.0, 15.0))
    return layout.model_copy(update={"outside": [(20.0, 3.2)]}) if outside else layout


@pytest.mark.parametrize("gap", [0.6, 1.0, 1.4])
def test_rule9_a_gap_in_the_outline_that_leads_off_the_map_is_no_passage(gap):
    assert run_rule(9, slanted_outline(gap, outside=True)).passed


def test_rule9_a_gap_in_the_outline_to_ground_still_on_the_map_counts():
    r = run_rule(9, slanted_outline(1.4, outside=False))  # markers walk the wedge until asked
    assert r.value == 1.0 and r.location == [(20.0, 4.0)]


def test_rule9_a_gap_in_a_straight_outline_at_the_sheet_edge_is_no_passage():
    outline = [((5, 5), (19, 5)), ((21, 5), (35, 5)), ((35, 5), (35, 25))]
    outline += [((35, 25), (5, 25)), ((5, 25), (5, 5))]  # 1.6 m gap
    hall = [((5, 7), (13.3, 7)), ((14.7, 7), (25.3, 7)), ((26.7, 7), (35, 7))]  # 1.6 m, 2 doors
    r = run_rule(9, make(walls=outline + hall, a=(8, 20), b=(30, 20), x=(20, 15)))
    assert r.value == 3.0 and {(14.0, 7.0), (26.0, 7.0)} <= set(r.location)


@pytest.mark.parametrize("name", ["paper-sketch", "digital-sketch"])
def test_rule9_on_the_samples(name):
    layout = Layout.model_validate_json((FIXTURES / f"{name}.layout.json").read_text())
    r = run_rule(9, layout)
    if name == "digital-sketch":
        assert r.passed and r.value == 0.0
    else:  # a low cover 1.7 m from the outer wall
        assert not r.passed and r.value == 1.0 and r.location == [(61.2, 17.4)]
        assert "only 1.7 m" in r.explanation


# --- rule 10 ------------------------------------------------------------------------------------


def room(door: bool, x0=20.0, y0=8.0, x1=30.0, y1=18.0):
    """A room inside the outline; with a door the left wall has a 2 m opening."""
    sides = box(x0, y0, x1, y1)
    if door:
        sides = sides[:3] + [((x0, y1), (x0, y0 + 6.0)), ((x0, y0 + 4.0), (x0, y0))]
    return sides


def test_rule10_fails_on_a_large_sealed_room():
    r = run_rule(10, scene(room(door=False)))
    assert not r.passed and r.kind == "must" and r.id == 10
    assert r.value > r.threshold == 50.0
    assert "room with a missing door, or a solid block" in r.explanation
    (x, y) = r.location[0]
    assert 20.0 < x < 30.0 and 8.0 < y < 18.0  # a point inside the room


def test_rule10_passes_when_the_room_has_a_door():
    r = run_rule(10, scene(room(door=True)))
    assert r.passed and r.value == 0.0 and r.location == []


def test_rule10_a_small_closed_shape_is_solid():
    r = run_rule(10, scene(box(20.0, 10.0, 24.0, 14.0)))  # about 9 m2 of floor inside the walls
    assert r.passed and 0.0 < r.value < r.threshold
    assert "solid" in r.explanation


@pytest.mark.parametrize("width, depth, area, flagged", [(8, 8, 49.0, False), (7, 9.5, 51.0, True)])
def test_rule10_is_decided_at_fifty_square_metres_of_floor(width, depth, area, flagged):
    r = run_rule(10, scene(box(20.0, 8.0, 20.0 + width, 8.0 + depth)))
    assert r.value == area
    assert r.passed != flagged


def test_rule10_covers_never_make_a_sealed_area():
    covers = [(rect(10, 8, 25, 22), "full")]
    r = run_rule(10, scene(covers=covers))
    assert r.passed and r.value == 0.0
    ring = [  # four low covers closing a 10 m square, no wall anywhere near it
        (rect(10, 10, 20, 11), "low"),
        (rect(19, 10, 20, 20), "low"),
        (rect(10, 19, 20, 20), "low"),
        (rect(10, 10, 11, 20), "low"),
    ]
    r = run_rule(10, scene(covers=ring))
    assert r.passed and r.value == 0.0


def test_rule10_floor_is_counted_without_the_covers_inside():
    big_cover = [(rect(21, 9, 29, 17), "full")]  # fills most of a sealed room
    r = run_rule(10, scene(room(door=False), covers=big_cover))
    assert r.passed and r.value < 50.0


def test_rule10_a_sealed_pocket_between_walls_counts():
    walls = [((1.0, 14.0), (12.0, 14.0)), ((12.0, 14.0), (12.0, 1.0))]  # closes a corner of the map
    r = run_rule(10, make(walls=OUTLINE + walls, a=(20.0, 20.0), b=B))
    assert not r.passed and r.location[0][0] < 12.0 and r.location[0][1] < 14.0


def test_rule10_slanted_outline_is_not_a_sealed_area():
    # a closed diamond: its four corners of the bounding box lie outside the map
    diamond = [((20, 1), (39, 15)), ((39, 15), (20, 29)), ((20, 29), (1, 15)), ((1, 15), (20, 1))]
    r = run_rule(10, make(walls=diamond, a=(15.0, 15.0), b=(25.0, 15.0)))
    assert r.passed and r.value == 0.0


def test_rule10_a_gap_in_the_outline_does_not_make_the_margin_a_room():
    gapped = [((1.0, 1.0), (19.0, 1.0)), ((21.0, 1.0), (39.0, 1.0))] + OUTLINE[1:]
    r = run_rule(10, make(walls=gapped, a=A, b=B, size=(60.0, 40.0)))
    assert r.passed


def test_rule10_both_spawn_areas_count_as_reachable():
    r = run_rule(10, scene([((20.0, 1.0), (20.0, 29.0))]))
    assert r.passed


def test_rule10_fails_when_both_spawns_are_buried():
    covers = [(rect(0.0, 0.0, 40.0, 30.0), "full")]
    r = run_rule(10, make(covers=covers, a=A, b=B))
    assert not r.passed and r.value is None and "inside a wall or cover" in r.explanation


@pytest.mark.parametrize("name", ["paper-sketch", "digital-sketch"])
def test_rule10_on_the_samples(name):
    layout = Layout.model_validate_json((FIXTURES / f"{name}.layout.json").read_text())
    r = run_rule(10, layout)
    assert r.passed and 0.0 < r.value < r.threshold


def _reference_seconds():
    best = float("inf")
    for _ in range(5):
        start = time.process_time()
        sum(i * i for i in range(300_000))
        best = min(best, time.process_time() - start)
    return best


@pytest.mark.parametrize("name", ["paper-sketch", "digital-sketch"])
def test_shape_rules_are_fast_on_the_samples(name):
    layout = Layout.model_validate_json((FIXTURES / f"{name}.layout.json").read_text())
    rules = load_rules()
    best = float("inf")
    for _ in range(5):
        ctx = RuleContext(layout)  # fresh each run: the geometry caches live on it
        start = time.process_time()
        for n in (9, 10):
            rules[n](ctx)
        best = min(best, time.process_time() - start)
    # CPU time against a fixed Python workload: about 65 ms on an idle machine
    assert best < 10 * _reference_seconds()
