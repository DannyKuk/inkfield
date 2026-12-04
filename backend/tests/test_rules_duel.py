"""Rule 8's second check: the two ways to X don't duel across X from far away."""

import copy
from pathlib import Path

import numpy as np
import pytest

from app.layout import Layout
from app.rules.base import RuleContext, load_rules
from app.rules.config import load_config
from app.rules.duel import duel
from app.rules.rule_sightlines import DUEL_PASSES
from app.rules.sight import Sight
from tests.test_rules_sightlines import random_map
from tests.timing import best_cpu_seconds, reference_seconds

FIXTURES = Path(__file__).parent / "fixtures"
OUTLINE = [((0.5, 0.5), (79.5, 0.5)), ((79.5, 0.5), (79.5, 39.5))]
OUTLINE += [((79.5, 39.5), (0.5, 39.5)), ((0.5, 39.5), (0.5, 0.5))]
DUEL_SAYS = "Both teams' ways to X see each other across X"


def field(walls=(), covers=(), spawns=((5, 20), (75, 20)), x=(40, 20)) -> dict:
    """An 80 x 40 m field inside an outline: spawns 70 m apart, X in the middle."""
    return {
        "version": 1,
        "size_m": [80.0, 40.0],
        "walls": [{"a": list(a), "b": list(b)} for a, b in [*OUTLINE, *walls]],
        "covers": [{"points": [list(p) for p in pts], "height": h} for pts, h in covers],
        "markers": {"spawn_a": list(spawns[0]), "spawn_b": list(spawns[1]), "objective": list(x)},
    }


def box(x0, y0, x1, y1) -> list[tuple[float, float]]:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def sample(name: str) -> dict:
    return Layout.model_validate_json((FIXTURES / f"{name}.layout.json").read_text()).model_dump(
        mode="json"
    )


def round3(add_walls=(), drop_walls=(), add_covers=()) -> dict:
    """whiteboard-round-3 with walls dropped (by index) or added, and covers added."""
    layout = copy.deepcopy(sample("whiteboard-round-3"))
    layout["walls"] = [w for k, w in enumerate(layout["walls"]) if k not in drop_walls]
    layout["walls"] += [{"a": list(a), "b": list(b)} for a, b in add_walls]
    layout["covers"] += [{"points": [list(p) for p in pts], "height": "full"} for pts in add_covers]
    return layout


CORRIDOR = [((0.5, 18), (79.5, 18)), ((0.5, 22), (79.5, 22))]
SIDE_ROOM = [((0.5, 18), (38, 18)), ((42, 18), (79.5, 18)), ((0.5, 22), (79.5, 22))]
SIDE_ROOM += [((32, 18), (32, 4)), ((48, 18), (48, 4)), ((32, 4), (48, 4))]
BLOCKS = [box(30, 15, 34, 25), box(46, 15, 50, 25)]

# (case, layout, A in view, B in view, longest duel line or None); fails when both exceed 2 m
CASES = [
    ("1 open field", field(), 17, 18, 49.5),
    ("2 one corridor through X", field(CORRIDOR), 17, 18, 49.5),
    ("3 X in a room off the corridor", field(SIDE_ROOM, x=(40, 8)), 0, 0, None),
    ("4 full blocks beside X", field(covers=[(b, "full") for b in BLOCKS]), 22, 22, 53.5),
    ("5 low blocks beside X", field(covers=[(b, "low") for b in BLOCKS]), 22, 22, 54.8),
    ("6 one 2 x 2 m cover east of X", field(covers=[(box(45, 19, 47, 21), "full")]), 17, 19, 50.1),
    ("7 spawns 18 m from X", field(spawns=((22, 20), (58, 20))), 0, 0, None),
    ("8 whiteboard-round-3", sample("whiteboard-round-3"), 14, 14, 39.5),
    ("9 whiteboard-sketch", sample("whiteboard-sketch"), 11, 17, 38.8),
    ("10 arena", sample("arena"), 12, 20, 43.0),
    ("11 digital-sketch", sample("digital-sketch"), 11, 8, 30.3),
    ("12 paper-sketch", sample("paper-sketch"), 0, 0, None),
    (
        "13 one-lane copy",
        round3(add_walls=[((25.68, 47.813), (25.8, 50.9)), ((53.893, 11.333), (53.92, 8.1))]),
        14,
        14,
        39.5,
    ),
    (
        "14 two-lanes copy",
        round3(
            drop_walls={4, 11},
            add_walls=[
                ((53.893, 11.333), (53.86, 13.0)),
                ((53.79, 16.0), (53.573, 25.467)),
                ((25.68, 47.813), (25.6, 46.2)),
                ((25.46, 43.2), (24.987, 33.147)),
            ],
        ),
        14,
        14,
        36.8,
    ),
    (
        "15 a 2 x 2 m cover only moves the duel",
        round3(add_covers=[box(49, 26.6, 51, 28.6)]),
        14,
        10,
        35.4,
    ),
    ("a 1 x 4 m screen leaves 3 m", round3(add_covers=[box(46.5, 27, 47.5, 31)]), 11, 3, 30.6),
    ("a 2 x 6 m screen leaves 2 m", round3(add_covers=[box(48, 27, 50, 33)]), 2, 2, 22.3),
    ("a 2 x 6 m screen hides it", round3(add_covers=[box(47, 27, 49, 33)]), 0, 0, None),
    ("a 1 x 4 m screen hides it", round3(add_covers=[box(44.5, 28, 45.5, 32)]), 0, 0, None),
]


def measured(layout: dict):
    ctx = RuleContext(Layout.model_validate(layout))
    return ctx, duel(ctx, ctx.section("sightlines")["duel"])


@pytest.mark.parametrize("layout, a, b, longest", [c[1:] for c in CASES], ids=[c[0] for c in CASES])
def test_the_case_table(layout, a, b, longest):
    ctx, far = measured(layout)
    assert far.seen_m == {"A": a, "B": b}
    assert (None if far.longest_m is None else round(far.longest_m, 1)) == longest
    assert [len(far.stretches[t]) for t in "AB"] == [a, b]  # one spot per metre in view
    fails = min(a, b) > 2
    result = load_rules()[8](ctx)
    assert (DUEL_SAYS in result.explanation) == fails
    assert not (fails and result.passed)


def test_the_spots_still_counted_behind_the_2x2_cover_are_where_the_bots_die():
    _, far = measured(round3(add_covers=[box(49, 26.6, 51, 28.6)]))
    near = lambda team, p: min(np.hypot(x - p[0], y - p[1]) for x, y in far.stretches[team])  # noqa: E731
    assert near("B", (54.0, 28.9)) < 1.0 and near("A", (27.4, 31.1)) < 1.0


def test_the_longest_duel_line_runs_from_a_to_b_across_x_and_is_clear():
    layout = sample("whiteboard-round-3")
    ctx, far = measured(layout)
    a, b = far.longest
    x = np.array(layout["markers"]["objective"])
    along = np.subtract(b, a)
    t = np.clip(np.dot(x - a, along) / np.dot(along, along), 0, 1)
    assert np.hypot(*(np.add(a, t * along) - x)) <= 8.0
    assert np.hypot(*np.subtract(a, layout["markers"]["spawn_a"])) > 10.0
    assert ctx.sight.visible(a, b)


# --- how rule 8 combines its two checks -------------------------------------------------------


def rule8(layout: dict, max_line_m: float | None = None):
    config = load_config()
    if max_line_m is not None:
        config["sightlines"] = {**config["sightlines"], "max_line_m": max_line_m}
    return load_rules()[8](RuleContext(Layout.model_validate(layout), config))


def test_both_failing_names_both_and_keeps_the_long_line():
    result = rule8(sample("whiteboard-round-3"))
    assert not result.passed and result.value == 47.6 and result.threshold == 40.0
    long_text, duel_text = result.explanation.split(" Both teams'")
    assert long_text.startswith("The walk from spawn A to X has a clear line of sight 47.6 m")
    assert duel_text.startswith(" ways to X see each other across X from 22 m or more")
    assert "(A for 14 m of its walk, B for 14 m, longest line 39.5 m)" in duel_text
    assert np.hypot(*np.subtract(*result.location)) == pytest.approx(47.6, abs=0.05)


def test_only_the_duel_failing_marks_the_duel_line():
    layout = sample("whiteboard-round-3")
    result = rule8(layout, max_line_m=60.0)
    _, far = measured(layout)
    assert not result.passed and result.value == 47.6
    assert result.explanation.startswith(DUEL_SAYS)
    assert result.location == list(far.longest)


def test_only_the_long_line_failing_says_what_it_said_before():
    result = rule8(sample("paper-sketch"))
    assert not result.passed
    assert result.explanation == (
        "The walk from spawn A to X has a clear line of sight 49.1 m long; keep it under 40 m."
    )


def test_both_passing_says_both():
    result = rule8(field(SIDE_ROOM, x=(40, 8)), max_line_m=100.0)
    assert result.passed and result.explanation.endswith(DUEL_PASSES)


# --- sight for many pairs ---------------------------------------------------------------------


@pytest.mark.parametrize("seed", range(6))
def test_sight_for_pairs_is_the_same_as_one_by_one(seed):
    layout = random_map(40, seed, covers=6)
    sight = Sight.from_layout(layout)
    rng = np.random.default_rng(seed)
    starts, ends = rng.uniform((0, 0), (80, 60), size=(2, 400, 2))
    # points on wall ends and cover corners touch blockers: the stand-off must match too
    corners = [p for c in layout.covers for p in c.points] + [w.a for w in layout.walls]
    starts[:40] = np.array(corners)[rng.integers(len(corners), size=40)]
    want = [sight.visible(tuple(s), tuple(e)) for s, e in zip(starts, ends, strict=True)]
    assert sight.visible_pairs(starts, ends).tolist() == want


# --- speed ------------------------------------------------------------------------------------


@pytest.mark.serial
@pytest.mark.parametrize(
    "name", ["whiteboard-round-3", "whiteboard-sketch", "arena", "digital-sketch", "paper-sketch"]
)
def test_the_duel_check_is_fast_on_the_samples(name):
    layout = Layout.model_validate_json((FIXTURES / f"{name}.layout.json").read_text())
    cfg = load_config()["sightlines"]["duel"]

    def fresh():
        ctx = RuleContext(layout)
        _ = ctx.sight, ctx.map_grid  # built once and shared by every rule
        return ctx

    seconds, _ = best_cpu_seconds(lambda ctx: duel(ctx, cfg), fresh)
    print(f"\nduel check on {name}: {seconds * 1000:.0f} ms")
    # about 2 to 10 ms idle, against a whole-check budget of 200 ms
    assert seconds < 5 * reference_seconds()
