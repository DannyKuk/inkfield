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


def test_rule4_passes_with_low_cover_next_to_x():
    r = run_rule(4, make(covers=[block(22.0, 4.0)]))
    assert r.passed and r.kind == "suggest" and r.id == 4
    assert r.value == 1.0 and r.threshold == 1.0
    assert "can walk to" in r.explanation and r.location[0] == (20.0, 5.0)


def test_rule4_full_cover_counts_too():
    assert run_rule(4, make(covers=[block(22.0, 4.0, height="full")])).passed


def test_rule4_fails_without_cover():
    r = run_rule(4, make())
    assert not r.passed and r.value == 0.0
    assert "no cover within 8 m" in r.explanation


def test_rule4_fails_when_the_cover_is_too_far():
    r = run_rule(4, make(covers=[block(30.0, 4.0)]))
    assert not r.passed and "no cover within 8 m" in r.explanation


def test_rule4_fails_when_the_cover_cannot_be_reached():
    # a cover shut inside a walled box that nobody can enter
    r = run_rule(4, make(covers=[block(22.0, 4.0)], walls=room(21.0, 3.0, 24.0, 7.0)))
    assert not r.passed and "can't be walked to from both spawns" in r.explanation


def test_rule4_fails_when_only_one_spawn_can_reach_the_cover():
    # a wall splits the map in two; x and the cover sit on spawn A's side only
    walls = [((30.0, 0.0), (30.0, 10.0))]
    r = run_rule(4, make(covers=[block(22.0, 4.0)], walls=walls))
    assert not r.passed and "both spawns" in r.explanation


def test_rule4_cannot_measure_when_x_is_buried():
    r = run_rule(4, make(covers=[block(18.0, 3.0, 4.0, 4.0, "full")]))
    assert not r.passed and r.value is None and "inside a wall or cover" in r.explanation


# --- rule 6 ---

# A wall across the map with two doors: two ways to X
TWO_DOORS = [((20.0, 0.0), (20.0, 3.0)), ((20.0, 7.0), (20.0, 13.0)), ((20.0, 17.0), (20.0, 20.0))]
TWO_DOORS_MAP = dict(size=(40.0, 20.0), a=(2.0, 10.0), b=(38.0, 10.0), x=(30.0, 10.0))
# One long corridor, X inside it: every walk to X shares the ground
CORRIDOR = [((0.0, 3.0), (40.0, 3.0)), ((0.0, 7.0), (40.0, 7.0))]


def test_rule6_passes_with_two_routes_that_share_little():
    r = run_rule(6, make(walls=TWO_DOORS, **TWO_DOORS_MAP))
    assert r.passed and r.kind == "suggest" and r.id == 6
    assert r.value <= r.threshold == 50.0
    assert "two routes" in r.explanation


def test_rule6_fails_in_a_single_corridor():
    r = run_rule(6, make(walls=CORRIDOR))
    assert not r.passed and r.value > r.threshold
    assert "share" in r.explanation


def test_rule6_threshold_comes_from_config():
    cfg = load_config()
    cfg["objective_routes"]["max_overlap"] = 0.0
    walls = TWO_DOORS + [((30.0, 3.0), (30.0, 17.0))]  # a screen after the doors: shared ground
    strict = run_rule(6, make(walls=walls, **TWO_DOORS_MAP), cfg)
    assert strict.threshold == 0.0
    cfg["objective_routes"]["max_overlap"] = 1.0
    assert run_rule(6, make(walls=CORRIDOR), cfg).passed


def test_rule6_a_second_route_that_is_far_longer_does_not_count():
    cfg = load_config()
    cfg["objective_routes"]["max_detour"] = 1.0  # the second walk can't be longer at all
    r = run_rule(6, make(), cfg)
    assert not r.passed and r.value == 100.0
    assert "no second route" in r.explanation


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
