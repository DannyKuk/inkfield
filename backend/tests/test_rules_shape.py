"""Rules 9 (passages wide enough) and 10 (no sealed areas): passing and failing layouts."""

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


def door_wall(door_m: float, top: float = 3.0):
    """A vertical wall at x = 10 with a door of `door_m` clear metres (ends are 0.4 m thick)."""
    return [((10.0, 0.0), (10.0, top)), ((10.0, top + door_m + 0.4), (10.0, 10.0))]


# --- rule 9 -------------------------------------------------------------------------------------


def test_registry_has_rules_9_and_10():
    assert {9, 10} <= set(load_rules())


def test_rule9_passes_with_a_wide_door():
    r = run_rule(9, make(walls=door_wall(3.0), size=(20.0, 10.0)))
    assert r.passed and r.kind == "must" and r.id == 9
    assert r.value == 0.0 and r.threshold == 0.0 and r.location == []
    assert "at least 2.0 m" in r.explanation


def test_rule9_fails_with_a_narrow_door():
    r = run_rule(9, make(walls=door_wall(1.2, top=4.0), size=(20.0, 10.0)))
    assert not r.passed and r.value == 1.0
    assert "only 1.2 m" in r.explanation and "(10.0, 4.8)" in r.explanation
    assert r.location == [(10.0, 4.8)]


@pytest.mark.parametrize("offset", [0.0, 0.13, 0.25, 0.37, 0.5, 0.77])
def test_rule9_a_two_metre_door_passes_wherever_it_sits_on_the_grid(offset):
    assert run_rule(9, make(walls=door_wall(2.0, top=3.0 + offset))).passed
    assert not run_rule(9, make(walls=door_wall(1.8, top=3.0 + offset))).passed


def test_rule9_threshold_and_verdict_agree_after_rounding():
    for door in (1.94, 1.96, 2.0, 2.04):
        r = run_rule(9, make(walls=door_wall(door)))
        assert r.passed == (round(door, 1) >= 2.0)
        if not r.passed:
            assert f"only {round(door, 1)} m" in r.explanation


def test_rule9_closed_gaps_pass():
    assert run_rule(9, make(walls=door_wall(0.3))).passed  # a seam nobody fits through
    corner = [((5.0, 5.0), (15.0, 5.0)), ((15.0, 5.0), (15.0, 12.0))]
    assert run_rule(9, make(walls=corner)).passed  # walls that meet


def test_rule9_a_jog_in_a_wall_is_not_a_gap():
    # walls 1 and 3 are 1 m apart, but wall 2 joins them
    jog = [((10.0, 0.0), (10.0, 4.0)), ((10.0, 4.0), (11.0, 4.0)), ((11.0, 4.0), (11.0, 10.0))]
    assert run_rule(9, make(walls=jog)).passed


def test_rule9_covers_too():
    near = [(rect(10, 5, 12, 7), "full"), (rect(13, 5, 15, 7), "full")]
    r = run_rule(9, make(covers=near))
    assert not r.passed and "only 1.0 m" in r.explanation
    apart = [(rect(10, 5, 12, 7), "full"), (rect(15, 5, 17, 7), "low")]
    assert run_rule(9, make(covers=apart)).passed
    wall_and_cover = make(
        walls=[((10.0, 0.0), (10.0, 10.0))], covers=[(rect(11.5, 3, 13, 5), "low")]
    )
    assert not run_rule(9, wall_and_cover).passed  # 1.3 m between the wall's face and the cover


def test_rule9_counts_and_orders_narrow_gaps():
    walls = [((10.0, 0.0), (10.0, 3.0)), ((10.0, 4.4), (10.0, 8.0)), ((10.0, 9.6), (10.0, 12.0))]
    r = run_rule(9, make(walls=walls))
    assert not r.passed and r.value == 2.0
    assert "2 passages" in r.explanation and "only 1.0 m" in r.explanation
    assert len(r.location) == 2


def test_rule9_a_cover_in_the_way_fills_the_gap():
    walls = [((10.0, 0.0), (10.0, 3.0)), ((10.0, 4.4), (10.0, 10.0))]
    blocker = [(rect(9.5, 3.2, 10.5, 4.2), "full")]  # plugs the 1.0 m door
    assert run_rule(9, make(walls=walls, covers=blocker)).passed


@pytest.mark.parametrize("name", ["paper-sketch", "digital-sketch"])
def test_rule9_on_the_samples(name):
    layout = Layout.model_validate_json((FIXTURES / f"{name}.layout.json").read_text())
    r = run_rule(9, layout)
    assert r.passed == (name == "digital-sketch")
    if not r.passed:
        assert "1.7 m" in r.explanation


# --- rule 10 ------------------------------------------------------------------------------------

OUTLINE = box(1.0, 1.0, 39.0, 29.0)
A, B = (3.0, 3.0), (37.0, 27.0)


def room(door: bool, x0=20.0, y0=8.0, x1=30.0, y1=18.0):
    """A room inside the outline; with a door the left wall has a 2 m opening."""
    sides = box(x0, y0, x1, y1)
    if door:
        sides = sides[:3] + [((x0, y1), (x0, y0 + 6.0)), ((x0, y0 + 4.0), (x0, y0))]
    return sides


def test_rule10_fails_on_a_large_sealed_room():
    r = run_rule(10, make(walls=OUTLINE + room(door=False), a=A, b=B))
    assert not r.passed and r.kind == "must" and r.id == 10
    assert r.value > r.threshold == 50.0
    assert "room with a missing door, or a solid block" in r.explanation
    (x, y) = r.location[0]
    assert 20.0 < x < 30.0 and 8.0 < y < 18.0  # a point inside the room


def test_rule10_passes_when_the_room_has_a_door():
    r = run_rule(10, make(walls=OUTLINE + room(door=True), a=A, b=B))
    assert r.passed and r.value == 0.0 and r.location == []


def test_rule10_a_small_closed_shape_is_solid():
    small = box(20.0, 10.0, 24.0, 14.0)  # about 11 m2 of floor inside the walls
    r = run_rule(10, make(walls=OUTLINE + small, a=A, b=B))
    assert r.passed and 0.0 < r.value < r.threshold
    assert "solid" in r.explanation


def test_rule10_covers_are_solid_blocks():
    covers = [(rect(10, 8, 25, 22), "full")]
    r = run_rule(10, make(walls=OUTLINE, covers=covers, a=A, b=B))
    assert r.passed and r.value == 0.0


def test_rule10_a_sealed_pocket_made_of_covers_and_walls_counts():
    # a big hollow cover ring closing a pocket against the outline's corner
    walls = OUTLINE + [((1.0, 14.0), (12.0, 14.0)), ((12.0, 14.0), (12.0, 1.0))]
    r = run_rule(10, make(walls=walls, a=(20.0, 20.0), b=B))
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
    split = OUTLINE + [((20.0, 1.0), (20.0, 29.0))]
    r = run_rule(10, make(walls=split, a=A, b=B))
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


@pytest.mark.parametrize("name", ["paper-sketch", "digital-sketch"])
def test_shape_rules_are_fast_on_the_samples(name):
    import time

    layout = Layout.model_validate_json((FIXTURES / f"{name}.layout.json").read_text())
    ctx = RuleContext(layout)
    rules = load_rules()
    start = time.perf_counter()
    for n in (9, 10):
        rules[n](ctx)
    assert time.perf_counter() - start < 0.1
