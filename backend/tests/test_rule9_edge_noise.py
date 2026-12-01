"""Rule 9 gives the same answer, and reads the same cells, when a map moves by a few ulps."""

import math
import random
from types import SimpleNamespace

import numpy as np
import pytest

from app.layout import Layout
from app.rules import rule_passage_width as pw
from app.rules.base import RuleContext, run_rule
from tests.test_rules_sightlines import random_map


def snapped(seed: int) -> dict:
    """A busy random map with covers on 0.5 m lines, walls on 0.05 m and the markers inside."""
    d = random_map(40, seed, covers=12).model_dump(mode="json")
    for c in d["covers"]:
        c["points"] = [[round(v * 2) / 2 for v in p] for p in c["points"]]
    for w in d["walls"]:
        w["a"] = [round(v * 20) / 20 for v in w["a"]]
        w["b"] = [round(v * 20) / 20 for v in w["b"]]
    d["markers"] = {"spawn_a": [30.0, 25.0], "spawn_b": [50.0, 35.0], "objective": [40.0, 30.0]}
    return d


def nudged_value(v: float, ulps: int) -> float:
    for _ in range(abs(ulps)):
        v = math.nextafter(v, math.inf if ulps > 0 else -math.inf)
    return v


def nudged(d: dict, rnd: random.Random) -> dict:
    def move(p):
        out = []
        for v in p:
            n = rnd.choice([-3, -2, -1, 1, 2, 3])
            if v <= 0 or v in (80.0, 60.0):  # stay on the sheet
                n = abs(n) if v <= 0 else -abs(n)
            for _ in range(abs(n)):
                v = math.nextafter(v, math.inf if n > 0 else -math.inf)
            out.append(v)
        return out

    d = {**d, "walls": [{"a": move(w["a"]), "b": move(w["b"])} for w in d["walls"]]}
    d["covers"] = [{**c, "points": [move(p) for p in c["points"]]} for c in d["covers"]]
    d["markers"] = {k: move(v) for k, v in d["markers"].items()}
    return d


# 159, 239, 322: a side's cell nearest the gap was picked by rounding; 484: a cell centre on a
# gap's line fell on one side or the other by rounding
@pytest.mark.parametrize("seed", [159, 239, 322, 484])
def test_rule9_is_the_same_after_float_noise(seed: int) -> None:
    d = snapped(seed)
    plain = run_rule(9, Layout.model_validate(d))
    noisy = run_rule(9, Layout.model_validate(nudged(d, random.Random(f"snap-{seed}"))))
    assert (noisy.passed, noisy.value) == (plain.passed, plain.value)


def walk_test(layout: Layout) -> pw.WalkTest:
    ctx = RuleContext(layout)
    cfg = ctx.section("passage_width")
    min_m, shut_m = cfg["min_width_m"], cfg["closed_below_m"]
    held, grid, on_map, _ = pw._held(ctx)  # as rule 9 reads it: a wall on every barrier line
    index = pw.build_index(pw.obstacles(held))
    gaps = pw.find_gaps(ctx, min_m, index)
    narrow = [g for g in gaps if shut_m <= round(g.width, 1) < min_m]
    seams = [g for g in gaps if round(g.width, 1) < shut_m]
    return pw.WalkTest(grid, on_map, index, narrow, seams, cfg)


# the walk test's window edge falls on a 0.5 m line on these maps
@pytest.mark.parametrize("seed", [206, 224, 270])
def test_the_walk_tests_window_is_the_same_after_float_noise(seed: int) -> None:
    d = snapped(seed)
    plain = walk_test(Layout.model_validate(d))
    noisy = walk_test(Layout.model_validate(nudged(d, random.Random(f"snap-{seed}"))))
    assert (noisy.origin, noisy.base.shape) == (plain.origin, plain.base.shape)


@pytest.mark.parametrize("ulps", [-3, -1, 0, 1, 3])
def test_a_fine_window_edge_on_a_cell_line_takes_the_same_cells(ulps: int) -> None:
    test = SimpleNamespace(base=np.zeros((200, 200), bool))
    edges = [nudged_value(v, ulps) for v in (1.2, 0.3, 5.0, 4.1)]
    assert pw.WalkTest._cells(test, *edges) == (3, 12, 41, 50)
