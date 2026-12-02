"""Rounding to 1e-9 m reads a drawn value, and its float noise, as drawn."""

import math
import random

import pytest

from app.layout import Layout
from app.rules.snap import snap, snapped
from tests.test_rule9_edge_noise import nudged, nudged_value
from tests.test_rules_sightlines import random_map

VALUES = [0.0, 0.05, 0.1, 1.45, 2.23, 3.89, 12.345678912, 77.84, 79.5, 123.456789, 249.999999999]


@pytest.mark.parametrize("v", VALUES)
def test_a_value_with_at_most_9_decimals_rounds_to_itself(v: float) -> None:
    assert snap(v) == v


@pytest.mark.parametrize("v", VALUES)
@pytest.mark.parametrize("ulps", [-3, -2, -1, 1, 2, 3])
def test_its_ulp_nudges_round_back_to_it(v: float, ulps: int) -> None:
    if v == 0.0 and ulps < 0:
        ulps = -ulps  # stays on the sheet
    assert snap(nudged_value(v, ulps)) == v


def test_random_values_round_to_themselves_and_their_nudges_back() -> None:
    rnd = random.Random(0)
    for _ in range(20000):
        v = round(rnd.uniform(0, 250), rnd.randint(0, 9))
        assert snap(v) == v
        assert snap(math.nextafter(v, math.inf)) == v
        assert snap(nudged_value(v, -3) if v else v) == v


def test_a_drawn_layout_reads_as_itself_and_a_nudged_one_as_drawn() -> None:
    d = random_map(40, 43, covers=12).model_dump(mode="json")
    d["outside"] = [[12.34, 56.78]]
    drawn = Layout.model_validate(d)
    noisy = Layout.model_validate(nudged(d, random.Random("r43-0")) | {"outside": d["outside"]})
    assert snapped(drawn) == drawn
    assert snapped(noisy) == drawn
    assert noisy != drawn  # the copy is rounded, the layout itself is not
