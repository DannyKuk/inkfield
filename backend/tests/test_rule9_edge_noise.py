"""Rule 9 gives the same answer when every point of a map moves by a few ulps."""

import math
import random

import pytest

from app.layout import Layout
from app.rules.base import run_rule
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


# 159, 239, 322: a side's cell nearest the gap was picked by rounding; 206, 224, 270: the walk
# test's window edge fell on a cell line
@pytest.mark.parametrize("seed", [159, 239, 322, 206, 224, 270])
def test_rule9_is_the_same_after_float_noise(seed: int) -> None:
    d = snapped(seed)
    plain = run_rule(9, Layout.model_validate(d))
    noisy = run_rule(9, Layout.model_validate(nudged(d, random.Random(f"snap-{seed}"))))
    assert (noisy.passed, noisy.value) == (plain.passed, plain.value)
