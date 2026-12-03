"""Rules 3 (no spawn camping) and 11 (similar timing to X): passing and failing layouts."""

import json
from pathlib import Path

import pytest

from app.layout import Layout
from app.rules.base import load_rules, run_rule
from app.rules.config import load_config

FIXTURES = Path(__file__).parent / "fixtures"


def make(walls=(), covers=(), a=(1.0, 5.0), b=(19.0, 5.0), x=(10.0, 2.0), size=(20.0, 10.0)):
    return Layout.model_validate(
        {
            "version": 1,
            "size_m": list(size),
            "walls": [{"a": list(p), "b": list(q)} for p, q in walls],
            "covers": [{"points": pts, "height": h} for pts, h in covers],
            "markers": {"spawn_a": list(a), "spawn_b": list(b), "objective": list(x)},
        }
    )


def outline(w, h):
    return [((0.0, 0.0), (w, 0.0)), ((w, 0.0), (w, h)), ((w, h), (0.0, h)), ((0.0, h), (0.0, 0.0))]


# A long map cut by a wall with a gap at the bottom: the enemy has a long walk to the gap.
LONG = {
    "walls": [*outline(80.0, 10.0), ((40.0, 0.0), (40.0, 8.0))],
    "a": (2.0, 5.0),
    "b": (78.0, 5.0),
    "size": (80, 10),
}
# A short map cut by a wall with a gap at the top.
SHORT = [*outline(20.0, 10.0), ((10.0, 3.0), (10.0, 10.0))]
SEALED_A = [((0.0, 4.0), (4.0, 4.0)), ((4.0, 4.0), (4.0, 6.0)), ((4.0, 6.0), (0.0, 6.0))]
ROOM_X = [((8.0, 1.0), (12.0, 1.0)), ((12.0, 1.0), (12.0, 4.0)), ((12.0, 4.0), (8.0, 4.0))]
CLOSED_X = [*ROOM_X, ((8.0, 4.0), (8.0, 1.0))]
SOLID = [([[x - 3, 2.0], [x + 3, 2.0], [x + 3, 8.0], [x - 3, 8.0]], "full") for x in (10.0,)]


def test_config_has_timing_tables():
    cfg = load_config()
    assert cfg["spawn_camping"]["type"] == "must"
    assert cfg["spawn_camping"]["min_seconds"] == 5.0
    assert cfg["timing_to_x"]["type"] == "suggest"
    assert cfg["timing_to_x"]["max_difference"] == 0.10


def test_registry_has_rules_3_and_11():
    assert {3, 11} <= set(load_rules())


def test_rule3_passes_when_the_enemy_has_a_long_walk():
    r = run_rule(3, make(**LONG))
    assert r.passed and r.id == 3 and r.kind == "must" and r.unit == "s"
    assert r.value >= r.threshold == 5.0
    assert "at least" in r.explanation
    assert r.location[0] in (LONG["a"], LONG["b"])


def test_rule3_fails_when_an_enemy_reaches_a_view_of_a_spawn_quickly():
    r = run_rule(3, make(walls=SHORT))
    assert not r.passed
    assert r.value < r.threshold
    assert "only" in r.explanation and "sees spawn" in r.explanation
    spawn, spot = r.location
    assert spawn in ((1.0, 5.0), (19.0, 5.0)) and spot != spawn


def test_rule3_fails_in_the_open_where_the_spawns_see_each_other():
    r = run_rule(3, make())
    assert not r.passed and r.value == 0.0
    assert r.explanation.startswith("An enemy sees spawn ") and "right from spawn" in r.explanation
    assert "0.0 s" not in r.explanation


def test_rule3_gives_the_same_verdict_with_the_spawns_swapped():
    walls = [*outline(20.0, 10.0), ((14.0, 3.0), (14.0, 10.0))]
    one = run_rule(3, make(walls=walls, a=(1.0, 5.0), b=(18.0, 8.0)))
    two = run_rule(3, make(walls=walls, a=(18.0, 8.0), b=(1.0, 5.0)))
    assert one.value == two.value and one.passed == two.passed


def test_rule3_passes_when_no_enemy_can_reach_a_spot_that_sees_a_spawn():
    r = run_rule(3, make(walls=[*outline(20.0, 10.0), *SEALED_A], a=(2.0, 5.0)))
    assert r.passed and r.value is None
    assert "No enemy can walk" in r.explanation


def test_rule3_fails_when_a_spawn_is_buried_in_a_wall():
    r = run_rule(3, make(covers=SOLID, a=(10.0, 5.0)))
    assert not r.passed and r.value is None and "inside a wall" in r.explanation


def test_rule3_edge_of_the_threshold():
    layout = make(walls=SHORT)
    seconds = run_rule(3, layout).value

    def with_minimum(minimum):
        cfg = load_config()
        cfg["spawn_camping"]["min_seconds"] = minimum
        return run_rule(3, layout, cfg)

    assert with_minimum(seconds).passed  # exactly at the limit
    assert not with_minimum(round(seconds + 0.1, 1)).passed


def test_rule3_values_match_the_verdict():
    r = run_rule(3, make(walls=SHORT))
    assert r.value == round(r.value, 1)
    assert f"{r.value:.1f} s" in r.explanation


def test_rule11_passes_when_x_is_equally_far():
    r = run_rule(11, make(x=(10.0, 5.0)))
    assert r.passed and r.id == 11 and r.kind == "suggest" and r.unit == "%"
    assert r.value == 0.0 and r.threshold == 10.0
    assert "difference of 0.0%" in r.explanation
    assert r.location == [(1.0, 5.0), (19.0, 5.0), (10.0, 5.0)]


def test_rule11_fails_when_x_is_nearer_one_spawn():
    r = run_rule(11, make(x=(6.0, 5.0)))
    assert not r.passed
    assert r.value > r.threshold
    assert "spawn A is closer" in r.explanation
    assert not run_rule(11, make(x=(14.0, 5.0))).passed
    assert "spawn B is closer" in run_rule(11, make(x=(14.0, 5.0))).explanation


def test_rule11_counts_the_walk_not_the_straight_line():
    # X sits at the middle but a wall forces B on a long detour.
    walls = [*outline(20.0, 10.0), ((14.0, 3.0), (14.0, 10.0))]
    r = run_rule(11, make(walls=walls, x=(10.0, 5.0)))
    assert r.passed is False
    assert "spawn A is closer" in r.explanation


def test_rule11_edge_of_the_threshold():
    # Cell centres: A walks 9.0 m, B walks 10.0 m, exactly 10% of the slower walk: still passes.
    at_limit = run_rule(11, make(a=(1.0, 5.0), b=(20.0, 5.0), x=(10.0, 5.0), size=(21, 10)))
    assert at_limit.value == at_limit.threshold == 10.0
    assert at_limit.passed
    # A walks 9.0 m, B walks 11.0 m: 18.2%, fails.
    over = run_rule(11, make(a=(1.0, 5.0), b=(21.0, 5.0), x=(10.0, 5.0), size=(22, 10)))
    assert over.value == 18.2 and not over.passed


def test_rule11_fails_when_x_is_sealed_off():
    r = run_rule(11, make(walls=[*outline(20.0, 10.0), *CLOSED_X], x=(10.0, 2.0)))
    assert not r.passed and r.value is None and "blocks the way" in r.explanation


def test_rule11_fails_when_x_is_buried_in_a_wall():
    r = run_rule(11, make(covers=SOLID, x=(10.0, 5.0)))
    assert not r.passed and r.value is None and "inside a wall" in r.explanation


@pytest.mark.parametrize("name", ["digital", "paper"])
def test_timing_rules_run_on_the_samples(name):
    layout = Layout.model_validate(
        json.loads((FIXTURES / f"{name}-sketch.layout.json").read_text())
    )
    for rule_id in (3, 11):
        r = run_rule(rule_id, layout)
        assert r.explanation and r.to_dict()["id"] == rule_id
