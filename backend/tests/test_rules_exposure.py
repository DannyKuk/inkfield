"""Main routes and rules 7 and 8: one passing and one failing hand-built layout each."""

import math
from unittest import mock

import numpy as np

from app.layout import Layout
from app.rules.base import RuleContext, run_rule
from app.rules.routes import main_routes
from app.rules.sight import Sight


def make(walls=(), covers=(), a=(1.0, 5.0), b=(39.0, 5.0), x=(20.0, 5.0), size=(40.0, 10.0)):
    return Layout.model_validate(
        {
            "version": 1,
            "size_m": list(size),
            "walls": [{"a": list(p), "b": list(q)} for p, q in walls],
            "covers": [{"points": pts, "height": h} for pts, h in covers],
            "markers": {"spawn_a": list(a), "spawn_b": list(b), "objective": list(x)},
        }
    )


def block(x, y, w=1.0, h=1.0, height="low"):
    return ([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], height)


# Cover pieces beside the route every 6 m, none in the way
OFFSET_COVERS = [block(x, 5.5) for x in (5.0, 11.0, 14.0, 26.0, 29.0, 35.0)]


def test_main_routes_walk_each_spawn_to_x():
    routes = main_routes(RuleContext(make()).grid, make().markers)
    assert set(routes) == {"A", "B"}
    assert np.allclose(routes["A"].points[0], (1.25, 5.25), atol=0.5)
    assert np.allclose(routes["B"].points[-1], (20.25, 5.25), atol=0.5)
    assert 18.0 < routes["A"].length_m < 20.0


def test_main_routes_are_none_when_x_is_sealed_off():
    walls = [((18.0, 3.0), (22.0, 3.0)), ((22.0, 3.0), (22.0, 7.0))]
    walls += [((22.0, 7.0), (18.0, 7.0)), ((18.0, 7.0), (18.0, 3.0))]
    ctx = RuleContext(make(walls=walls))
    assert ctx.main_routes == {"A": None, "B": None}


def test_rules_7_and_8_share_one_set_of_routes():
    ctx = RuleContext(make())
    with mock.patch("app.rules.base.main_routes", wraps=main_routes) as spy:
        from app.rules.base import load_rules

        rules = load_rules()
        rules[7](ctx)
        rules[8](ctx)
    assert spy.call_count == 1
    assert ctx.main_routes is ctx.main_routes


def test_rule7_fails_on_a_long_open_crossing():
    r = run_rule(7, make())
    assert not r.passed and r.kind == "suggest" and r.id == 7
    assert r.value > r.threshold == 15.0
    assert "open for" in r.explanation and "no cover" in r.explanation
    assert len(r.location) == 2


def test_rule7_passes_with_cover_along_the_routes():
    r = run_rule(7, make(covers=OFFSET_COVERS))
    assert r.passed and r.value <= 15.0
    assert "No stretch" in r.explanation


def test_rule7_walls_count_as_cover():
    walls = [((0.0, 3.0), (40.0, 3.0)), ((0.0, 7.0), (40.0, 7.0))]
    assert run_rule(7, make(walls=walls)).passed


def test_rule7_cover_far_from_the_route_does_not_help():
    far = [block(x, 9.0) for x in (5.0, 11.0, 14.0, 26.0, 29.0, 35.0)]
    assert not run_rule(7, make(covers=far)).passed


def test_rule7_cannot_measure_when_x_is_sealed_off():
    walls = [((18.0, 3.0), (22.0, 3.0)), ((22.0, 3.0), (22.0, 7.0))]
    walls += [((22.0, 7.0), (18.0, 7.0)), ((18.0, 7.0), (18.0, 3.0))]
    r = run_rule(7, make(walls=walls))
    assert not r.passed and r.value is None and "blocks the way" in r.explanation


def test_rule7_cannot_measure_when_x_is_buried():
    r = run_rule(7, make(covers=[block(18.0, 3.0, 4.0, 4.0, "full")]))
    assert not r.passed and r.value is None and "inside a wall or cover" in r.explanation


HALL = dict(size=(60.0, 10.0), a=(1.0, 5.0), b=(59.0, 5.0), x=(30.0, 5.0))
# Tall screens across the hall, gaps alternating top and bottom: no line runs through three
SCREENS = [
    ((x, 3.0), (x, 10.0)) if i % 2 == 0 else ((x, 0.0), (x, 7.0))
    for i, x in enumerate((12.0, 24.0, 36.0, 48.0))
]


def test_rule8_fails_on_an_extreme_sightline():
    r = run_rule(8, make(**HALL))
    assert not r.passed and r.kind == "suggest" and r.id == 8
    assert r.value > r.threshold == 40.0
    assert "line of sight" in r.explanation and len(r.location) == 2


def test_rule8_passes_when_walls_break_the_view():
    r = run_rule(8, make(walls=SCREENS, **HALL))
    assert r.passed and r.value <= 40.0
    assert "No open line" in r.explanation


def test_rule8_full_cover_breaks_the_view_but_low_cover_does_not():
    def screens(height):
        return [
            ([[x - 0.5, y0], [x + 0.5, y0], [x + 0.5, y1], [x - 0.5, y1]], height)
            for (x, y0), (_, y1) in SCREENS
        ]

    assert run_rule(8, make(covers=screens("full"), **HALL)).passed
    assert not run_rule(8, make(covers=screens("low"), **HALL)).passed


def test_rule8_cannot_measure_when_x_is_sealed_off():
    walls = [((28.0, 3.0), (32.0, 3.0)), ((32.0, 3.0), (32.0, 7.0))]
    walls += [((32.0, 7.0), (28.0, 7.0)), ((28.0, 7.0), (28.0, 3.0))]
    r = run_rule(8, make(walls=walls, **HALL))
    assert not r.passed and r.value is None and "blocks the way" in r.explanation


def tilted_corridor(degrees, length=50.0, width=3.0, screen=False):
    """A closed corridor tilted off the axes, A at one end and B at the other."""
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))

    def at(along, across):
        return (4.0 + along * c - across * s, 4.0 + along * s + across * c)

    h = width / 2
    walls = [
        (at(0, -h), at(length, -h)),
        (at(0, h), at(length, h)),
        (at(0, -h), at(0, h)),
        (at(length, -h), at(length, h)),
    ]
    if screen:  # two walls across it with doors on opposite sides
        walls.append((at(length / 3, -h), at(length / 3, 0.0)))
        walls.append((at(2 * length / 3, h), at(2 * length / 3, 0.0)))
    x = at(length / 2, 0)
    return make(walls=walls, a=at(1.5, 0), b=at(length - 1.5, 0), x=x, size=(70.0, 30.0))


def test_rule8_catches_corridors_that_are_not_aligned_to_any_fixed_ray():
    for degrees in (7.5, 12.5, 17.5, 22.5):
        r = run_rule(8, tilted_corridor(degrees))
        assert not r.passed and r.value > 45.0, degrees


def test_rule8_value_matches_the_exact_sight_code():
    layout = tilted_corridor(12.5)
    r = run_rule(8, layout)
    start, end = r.location
    along = np.subtract(end, start) / np.hypot(*np.subtract(end, start))
    exact = Sight.exact(layout)
    assert exact.visible(start, tuple(np.add(end, -0.05 * along)))
    assert not exact.visible(start, tuple(np.add(end, 0.5 * along)))


def test_rule8_a_screen_across_a_tilted_corridor_breaks_the_line():
    r = run_rule(8, tilted_corridor(12.5, width=5.0, screen=True))
    assert r.value < 40.0 and "clear line of sight" not in r.explanation
    # a 27 m line still runs through both doors across X: the duel check fails it
    assert not r.passed and r.explanation.startswith("Both teams' ways to X see each other")


def test_rule7_with_nothing_to_hide_behind_is_open_everywhere():
    # the walk from A to X hugs the map's corner; it is still open ground, not "near cover"
    r = run_rule(7, make(size=(60.0, 10.0), a=(0.5, 0.5), b=(1.0, 0.5), x=(16.0, 0.5)))
    assert not r.passed and r.value > 15.0
