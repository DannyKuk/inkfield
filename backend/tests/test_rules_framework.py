"""Rule framework and rules 1, 2 and 5: one passing and one failing hand-built layout each."""

from pathlib import Path

import pytest

from app.layout import Layout
from app.rules.base import load_rules, run_all, run_rule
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


# A wall across the middle with a gap at the top: spawns can't see each other but can walk.
DIVIDER = [((10.0, 3.0), (10.0, 10.0))]


def test_config_loads_with_commented_thresholds():
    cfg = load_config()
    assert cfg["spawn_distance"]["min_fraction"] == 0.6
    assert {cfg[k]["type"] for k in ("spawn_distance", "spawns_hidden", "objective_hidden")} == {
        "must"
    }
    text = (Path(__file__).parents[2] / "config" / "rules.toml").read_text()
    assert "# Spawn-to-spawn walking distance" in text


def test_registry_has_rules_1_2_5():
    assert {1, 2, 5} <= set(load_rules())


def test_rule1_passes_when_spawns_are_far_apart():
    r = run_rule(1, make())
    assert r.passed and r.kind == "must" and r.id == 1
    assert r.value >= r.threshold > 0
    assert "apart" in r.explanation and r.location == [(1.0, 5.0), (19.0, 5.0)]


def test_rule1_fails_when_spawns_are_close():
    r = run_rule(1, make(a=(8.0, 5.0), b=(12.0, 5.0)))
    assert not r.passed
    assert r.value < r.threshold
    assert "only" in r.explanation


def test_rule1_fails_when_a_wall_seals_a_spawn_off():
    walls = [((0.0, 4.0), (4.0, 4.0)), ((4.0, 4.0), (4.0, 6.0)), ((4.0, 6.0), (0.0, 6.0))]
    r = run_rule(1, make(walls=walls, a=(2.0, 5.0)))
    assert not r.passed and r.value is None and "blocks the way" in r.explanation
    assert r.threshold is None  # the same whichever spawn is sealed
    swapped = run_rule(1, make(walls=walls, b=(2.0, 5.0), a=(19.0, 5.0)))
    assert swapped.threshold is None


def test_rule2_passes_when_a_wall_blocks_the_view():
    r = run_rule(2, make(walls=DIVIDER, x=(10.0, 1.0)))
    assert r.passed and r.value == 0.0 and r.threshold == 0.0


def test_rule2_fails_in_the_open():
    r = run_rule(2, make())
    assert not r.passed and r.value == 1.0
    assert "can see each other" in r.explanation


def test_rule2_low_cover_does_not_block_sight():
    low = [([[9.5, 0.0], [10.5, 0.0], [10.5, 10.0], [9.5, 10.0]], "low")]
    assert not run_rule(2, make(covers=low)).passed
    full = [([[9.5, 0.0], [10.5, 0.0], [10.5, 10.0], [9.5, 10.0]], "full")]
    assert run_rule(2, make(covers=full)).passed


def test_rule5_passes_when_x_is_hidden_from_both_spawns():
    # X sits behind a pocket between two walls
    walls = [((8.0, 0.0), (8.0, 4.0)), ((12.0, 0.0), (12.0, 4.0))]
    r = run_rule(5, make(walls=walls, x=(10.0, 1.0)))
    assert r.passed and r.value == 0.0 and "Neither" in r.explanation


def test_rule5_fails_when_a_spawn_sees_x():
    r = run_rule(5, make(walls=[((10.0, 0.0), (10.0, 1.0))], x=(10.0, 8.0), a=(1.0, 8.0)))
    assert not r.passed and r.value >= 1.0
    assert "spawn A" in r.explanation
    assert r.location[0] == (10.0, 8.0) and (1.0, 8.0) in r.location


def test_run_all_returns_results_in_rule_order_and_serialises():
    results = run_all(make(walls=DIVIDER, x=(10.0, 1.0)))
    assert [r.id for r in results] == sorted(r.id for r in results)
    assert {1, 2, 5} <= {r.id for r in results}
    assert all(
        set(r.to_dict()) >= {"id", "kind", "passed", "value", "threshold", "explanation"}
        for r in results
    )


@pytest.mark.parametrize("name", ["paper-sketch", "digital-sketch"])
def test_rules_run_on_the_samples(name):
    layout = Layout.model_validate_json((FIXTURES / f"{name}.layout.json").read_text())
    for r in run_all(layout):
        assert r.explanation


def test_rule1_ignores_the_margin_outside_a_gapped_outline():
    box = [((5, 5), (15, 5)), ((15, 5), (15, 15)), ((15, 15), (5, 15)), ((5, 15), (5, 5))]
    gapped = [((5, 5), (9, 5)), ((11, 5), (15, 5))] + box[1:]
    kw = {"size": (30.0, 20.0), "a": (6.0, 14.0), "b": (14.0, 6.0), "x": (10.0, 10.0)}
    closed = run_rule(1, make(walls=box, **kw))
    gap = run_rule(1, make(walls=gapped, **kw))
    assert gap.threshold == closed.threshold
    assert gap.threshold < 12  # the 30 x 20 margin would give ~25


def test_rule1_threshold_and_verdict_agree_after_rounding():
    for bx in (11.0, 11.4, 11.6, 12.0, 12.5, 13.0):
        r = run_rule(1, make(a=(1.0, 5.0), b=(bx, 5.0)))
        assert r.passed == (r.value >= r.threshold)
        if not r.passed:
            assert f"{r.value:.1f} m" in r.explanation and f"{r.threshold:.1f} m" in r.explanation


BURIED = [(([[0.0, 2.0], [6.0, 2.0], [6.0, 8.0], [0.0, 8.0]]), "full")]


@pytest.mark.parametrize("rule_id", [1, 2, 5])
def test_must_rules_fail_when_a_spawn_is_buried_in_cover(rule_id):
    r = run_rule(rule_id, make(covers=BURIED, a=(3.0, 5.0)))
    assert not r.passed and r.value is None
    assert "Spawn A sits inside a wall or cover" in r.explanation


def test_rule5_fails_when_x_is_buried():
    r = run_rule(5, make(covers=BURIED, x=(3.0, 5.0), a=(12.0, 5.0)))
    assert not r.passed and r.value is None and "X sits inside" in r.explanation


def test_two_buried_markers_use_the_plural():
    r = run_rule(5, make(covers=BURIED, a=(3.0, 5.0), x=(2.0, 4.0)))
    assert r.explanation.startswith("Spawn A and X sit inside a wall or cover, so ")
