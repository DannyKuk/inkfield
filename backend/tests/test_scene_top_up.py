"""Top-up: code adds low props round empty ground when the model placed only a few."""

import json
import math
from pathlib import Path

import numpy as np
import pytest

from app.agent import scene_stage
from app.layout import Layout
from app.scene.placement import TALL_M, Placement, Verdict, prop_top_m
from app.scene.props import PROPS, reach_m
from app.scene.themes import THEMES
from app.scene.top_up import MIN_PROPS, _next_spot, top_up

FIXTURES = Path(__file__).parent / "fixtures"
PAPER = Layout.model_validate(json.loads((FIXTURES / "paper-sketch.layout.json").read_text()))
THEME = THEMES["industrial"]
ONE = {
    "name": "crate",
    "params": {"x": 82.0, "y": 62.0, "rotation_deg": 0.0, "size": 0.5, "variant": "plain"},
}


@pytest.fixture(scope="module")
def placement() -> Placement:
    return Placement(PAPER, THEME)


def test_a_sparse_dressing_is_topped_up_to_the_wanted_count(placement):
    added = top_up(PAPER, placement, [ONE], THEME)
    assert len(added) == MIN_PROPS - 1
    assert [a["name"] for a in added[:3]] == ["crate", "sandbag_stack", "lamp"]


def test_every_added_prop_passes_the_placement_check_and_none_overlap(placement):
    props = [ONE, *top_up(PAPER, placement, [ONE], THEME)]
    for i, p in enumerate(props[1:], 1):
        assert placement.check(p["name"], p["params"]).allowed
        for q in props[:i]:
            reach = reach_m(p["name"], p["params"]) + reach_m(q["name"], q["params"])
            assert (
                math.dist(
                    (p["params"]["x"], p["params"]["y"]), (q["params"]["x"], q["params"]["y"])
                )
                >= reach
            )


def test_added_props_are_big_enough_to_read_from_far(placement):
    added = top_up(PAPER, placement, [ONE], THEME)
    assert {"lamp", "rock", "sandbag_stack"} <= {a["name"] for a in added}


def test_added_props_spread_round_the_ground(placement):
    xs = [p["params"]["x"] for p in top_up(PAPER, placement, [ONE], THEME)]
    ys = [p["params"]["y"] for p in top_up(PAPER, placement, [ONE], THEME)]
    assert max(xs) - min(xs) > 40 and max(ys) - min(ys) > 30


def test_the_same_dressing_is_topped_up_the_same_way(placement):
    assert top_up(PAPER, placement, [ONE], THEME) == top_up(PAPER, placement, [ONE], THEME)


def test_a_full_dressing_gets_nothing(placement):
    full = [ONE, *top_up(PAPER, placement, [ONE], THEME)]
    assert len(full) == MIN_PROPS
    assert top_up(PAPER, placement, full, THEME) == []
    assert top_up(PAPER, placement, [ONE], THEME, min_props=1) == []


def test_the_stage_tops_up_a_sparse_answer_only(monkeypatch):
    props = [ONE]
    assert len(scene_stage._topped_up(PAPER, props)) == MIN_PROPS
    assert scene_stage._topped_up(PAPER, []) == []  # the model placed none: the scene stays bare
    full = scene_stage._topped_up(PAPER, props)
    assert scene_stage._topped_up(PAPER, full) == full


def test_a_failing_top_up_keeps_the_models_props(monkeypatch, caplog):
    def broken(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(scene_stage, "top_up", broken)
    assert scene_stage._topped_up(PAPER, [ONE]) == [ONE]
    assert "top-up failed" in caplog.text


def test_the_paper_sample_is_topped_up_in_a_fixed_order_even_with_ties(placement):
    # two grid points tie for the farthest ground here; stable order picks the same one everywhere
    added = top_up(PAPER, placement, [ONE], THEME)
    got = [(a["name"], a["params"]["x"], a["params"]["y"]) for a in added]
    assert got == [
        ("crate", 0.0, 0.0),
        ("sandbag_stack", 66.0, 0.0),
        ("lamp", 18.0, 62.0),
        ("rock", 50.0, 52.0),
        ("barrel", 0.0, 34.0),
        ("crate", 32.0, 10.0),
        ("crate", 78.0, 32.0),
        ("sandbag_stack", 0.0, 54.0),
        ("lamp", 82.0, 12.0),
        ("rock", 46.0, 0.0),
        ("barrel", 70.0, 50.0),
    ]


class _AnyGround:
    def check(self, name, params):
        return Verdict(None, "")


CRATE = {"size": 1.0, "variant": "plain", "rotation_deg": 0.0}


def test_equal_distance_ground_goes_to_the_first_point_in_grid_order():
    placed = [(5.0, 0.0, 0.0)]
    farther = np.array([[0.0, 0.0], [10.0, 0.0], [5.0, 8.0]])  # 5 m, 5 m and 8 m away
    assert _next_spot(_AnyGround(), farther, placed, "crate", CRATE)["y"] == 8.0
    tie = np.array([[0.0, 0.0], [10.0, 0.0]])
    assert _next_spot(_AnyGround(), tie, placed, "crate", CRATE)["x"] == 0.0
    assert _next_spot(_AnyGround(), tie[::-1], placed, "crate", CRATE)["x"] == 10.0


@pytest.mark.parametrize("sample", ["dig" + "ital", "whiteboard"])
def test_the_other_samples_are_topped_up_to_the_wanted_count_too(sample):
    text = (FIXTURES / f"{sample}-sketch.layout.json").read_text()
    layout = Layout.model_validate(json.loads(text))
    place = Placement(layout, THEME)
    added = top_up(layout, place, [ONE], THEME)
    assert len(added) == MIN_PROPS - 1
    assert all(place.check(a["name"], a["params"]).allowed for a in added)


class _Tight:
    """The paper map's ground where only props with a small reach are allowed."""

    def __init__(self, inner: Placement, max_reach: float):
        self.inner, self.max_reach = inner, max_reach

    def check(self, name, params):
        if reach_m(name, params) > self.max_reach:
            return Verdict("near_wall", "")
        return self.inner.check(name, params)


def test_tight_ground_is_still_filled_with_small_low_props(placement):
    added = top_up(PAPER, _Tight(placement, 1.0), [ONE], THEME)
    assert len(added) == MIN_PROPS - 1
    assert {(a["name"], a["params"]["size"]) for a in added} == {("crate", 1.0)}
    assert all(a["params"]["variant"] == "plain" for a in added)  # low: top 1.0 m


def test_ground_near_openings_is_filled_with_low_props(placement):
    class NoTall:
        def check(self, name, params):
            if prop_top_m(name, PROPS[name].params.model_validate(params), THEME) > TALL_M:
                return Verdict("tall_near_opening", "")
            return placement.check(name, params)

    added = top_up(PAPER, NoTall(), [ONE], THEME)
    assert len(added) == MIN_PROPS - 1
    assert {a["name"] for a in added} <= {"sandbag_stack", "crate"}
