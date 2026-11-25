"""Rules 4 (X has cover) and 6 (at least two routes to X): passing and failing layouts."""

from unittest import mock

from app.layout import Layout
from app.rules.base import RuleContext, load_rules, run_rule
from app.rules.config import load_config
from app.rules.routes import main_routes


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


def room(x0, y0, x1, y1):
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return [(corners[i], corners[i - 1]) for i in range(4)]


# --- rule 4 ---

OUTLINE = room(0.0, 0.0, 40.0, 14.0)


def test_rule4_passes_with_low_cover_next_to_x():
    r = run_rule(4, make(covers=[block(22.0, 4.0)]))
    assert r.passed and r.kind == "suggest" and r.id == 4
    assert r.value == 1.0 and r.threshold == 1.0
    assert "on foot" in r.explanation and r.location[0] == (20.0, 5.0)


def test_rule4_full_cover_counts_too():
    assert run_rule(4, make(covers=[block(22.0, 4.0, height="full")])).passed


def test_rule4_fails_without_cover():
    r = run_rule(4, make())
    assert not r.passed and r.value == 0.0
    assert "No cover" in r.explanation


def test_rule4_fails_when_the_cover_is_too_far():
    r = run_rule(4, make(covers=[block(30.0, 4.0)]))
    assert not r.passed and "No cover" in r.explanation


def test_rule4_fails_when_the_cover_is_shut_in_a_box_nobody_can_enter():
    r = run_rule(
        4,
        make(
            covers=[block(22.0, 4.0)], walls=OUTLINE + room(21.0, 3.0, 24.0, 7.0), size=(40.0, 14.0)
        ),
    )
    assert not r.passed and "No cover" in r.explanation


def test_rule4_cannot_measure_when_a_wall_splits_x_from_a_spawn():
    walls = [((30.0, 0.0), (30.0, 10.0))]
    r = run_rule(4, make(covers=[block(22.0, 4.0)], walls=walls))
    assert not r.passed and r.value is None and "blocks the way" in r.explanation


# X in a room with a door on the left; the map's outline keeps the ground around the room
X_ROOM = OUTLINE + [
    ((16.0, 4.0), (24.0, 4.0)),
    ((24.0, 4.0), (24.0, 10.0)),
    ((24.0, 10.0), (16.0, 10.0)),
    ((16.0, 10.0), (16.0, 8.5)),
    ((16.0, 5.5), (16.0, 4.0)),
]
IN_ROOM = dict(size=(40.0, 14.0), a=(2.0, 7.0), b=(8.0, 3.0), x=(20.0, 7.0))


def test_rule4_cover_just_outside_x_s_room_wall_is_a_long_walk_away():
    r = run_rule(4, make(covers=[block(24.5, 6.5)], walls=X_ROOM, **IN_ROOM))
    assert not r.passed and r.value == 0.0 and "on foot" in r.explanation


def test_rule4_cover_inside_x_s_room_counts():
    r = run_rule(4, make(covers=[block(21.0, 5.0)], walls=X_ROOM, **IN_ROOM))
    assert r.passed and r.value == 1.0


def test_rule4_cannot_measure_when_x_is_sealed_in_a_box():
    walls = OUTLINE + room(18.0, 3.0, 22.0, 7.0)
    r = run_rule(4, make(covers=[block(24.0, 4.0)], walls=walls, size=(40.0, 14.0)))
    assert not r.passed and r.value is None and "blocks the way" in r.explanation


def test_rule4_cannot_measure_when_x_is_buried():
    r = run_rule(4, make(covers=[block(18.0, 3.0, 4.0, 4.0, "full")]))
    assert not r.passed and r.value is None and "inside a wall or cover" in r.explanation


# --- rule 6 ---

# A wall across the map with two doors: two ways to X
TWO_DOORS = [((20.0, 0.0), (20.0, 3.0)), ((20.0, 7.0), (20.0, 13.0)), ((20.0, 17.0), (20.0, 20.0))]
TWO_DOORS_MAP = dict(size=(40.0, 20.0), a=(2.0, 10.0), b=(38.0, 10.0), x=(30.0, 10.0))
# One long corridor, X inside it: every walk to X shares the ground
CORRIDOR = [((0.0, 3.0), (40.0, 3.0)), ((0.0, 7.0), (40.0, 7.0))]
BIG = dict(size=(40.0, 40.0))
# X in a 12 m room with a single 2.5 m door
ONE_DOOR_ROOM = dict(
    walls=[
        ((14.0, 14.0), (26.0, 14.0)),
        ((26.0, 14.0), (26.0, 26.0)),
        ((26.0, 26.0), (14.0, 26.0)),
        ((14.0, 26.0), (14.0, 22.25)),
        ((14.0, 17.75), (14.0, 14.0)),
    ],
    a=(2.0, 20.0),
    b=(38.0, 5.0),
    x=(20.0, 20.0),
    **BIG,
)
# The map split by a wall with one door; X on the far side from both spawns
SPLIT_ONE_DOOR = dict(
    walls=[((20.0, 0.0), (20.0, 17.75)), ((20.0, 22.25), (20.0, 40.0))],
    a=(2.0, 20.0),
    b=(10.0, 30.0),
    x=(35.0, 20.0),
    **BIG,
)
# A 3 m wide, 10 m long tunnel is the only way through
TUNNEL = dict(
    walls=[
        ((15.0, 0.0), (15.0, 18.5)),
        ((15.0, 21.5), (15.0, 40.0)),
        ((25.0, 0.0), (25.0, 18.5)),
        ((25.0, 21.5), (25.0, 40.0)),
        ((15.0, 18.5), (25.0, 18.5)),
        ((15.0, 21.5), (25.0, 21.5)),
    ],
    a=(2.0, 20.0),
    b=(8.0, 30.0),
    x=(35.0, 20.0),
    **BIG,
)


def test_rule6_passes_in_the_open():
    r = run_rule(6, make())
    assert r.passed and r.kind == "suggest" and r.id == 6
    assert r.value == 0.0 and r.threshold == 1.0


def test_rule6_passes_with_two_doors():
    r = run_rule(6, make(walls=TWO_DOORS, **TWO_DOORS_MAP))
    assert r.passed and r.value <= r.threshold
    assert "second route" in r.explanation


def test_rule6_fails_in_a_single_corridor():
    r = run_rule(6, make(walls=CORRIDOR))
    assert not r.passed and r.value > r.threshold
    assert "one way in" in r.explanation


def test_rule6_fails_for_x_in_a_room_with_one_door():
    r = run_rule(6, make(**ONE_DOOR_ROOM))
    assert not r.passed and r.value > r.threshold


def test_rule6_fails_when_a_wall_with_one_door_splits_the_map():
    r = run_rule(6, make(**SPLIT_ONE_DOOR))
    assert not r.passed and r.value > r.threshold


def test_rule6_fails_for_a_single_tunnel():
    r = run_rule(6, make(**TUNNEL))
    assert not r.passed and r.value >= 10.0


def test_rule6_a_wide_opening_is_not_a_chokepoint():
    wide = dict(SPLIT_ONE_DOOR, walls=[((20.0, 0.0), (20.0, 14.0)), ((20.0, 26.0), (20.0, 40.0))])
    assert run_rule(6, make(**wide)).passed


def test_rule6_threshold_comes_from_config():
    cfg = load_config()
    assert run_rule(6, make(**ONE_DOOR_ROOM), cfg).passed is False
    cfg["objective_routes"]["max_shared_m"] = 20.0
    r = run_rule(6, make(**ONE_DOOR_ROOM), cfg)
    assert r.passed and r.threshold == 20.0


def test_rule6_a_second_route_that_is_far_longer_does_not_count():
    cfg = load_config()
    cfg["objective_routes"]["max_detour"] = 1.0  # the second walk can't be longer at all
    r = run_rule(6, make(), cfg)
    assert not r.passed and r.value is None
    assert "more than 1x as long" in r.explanation


def test_rule6_cannot_measure_when_x_is_sealed_off():
    r = run_rule(6, make(walls=room(18.0, 3.0, 22.0, 7.0)))
    assert not r.passed and r.value is None and "blocks the way" in r.explanation


def test_rule6_reads_the_shared_main_routes():
    ctx = RuleContext(make(walls=TWO_DOORS, **TWO_DOORS_MAP))
    with mock.patch("app.rules.base.main_routes", wraps=main_routes) as spy:
        rules = load_rules()
        rules[6](ctx)
        rules[7](ctx)
        rules[8](ctx)
    assert spy.call_count == 1


def split_with_two_doors(lower_y):
    """An 80 x 60 map split by a wall: a 2.5 m door on the direct line and a 4 m door lower."""
    walls = room(0.0, 0.0, 80.0, 60.0) + [
        ((40.0, 0.0), (40.0, 3.75)),
        ((40.0, 6.25), (40.0, lower_y - 2.0)),
        ((40.0, lower_y + 2.0), (40.0, 60.0)),
    ]
    return make(walls=walls, size=(80.0, 60.0), a=(5.0, 5.0), b=(75.0, 55.0), x=(75.0, 5.0))


def test_rule6_a_separate_second_door_passes_even_when_it_is_a_long_detour():
    for lower_y in (45.0, 50.0):
        r = run_rule(6, split_with_two_doors(lower_y))
        assert r.passed and r.value == 0.0, lower_y
