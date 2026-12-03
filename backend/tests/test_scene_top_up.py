"""Top-up: code adds low props round empty ground when the model placed only a few."""

import json
import math
from pathlib import Path

import pytest

from app.agent import scene_stage
from app.layout import Layout
from app.scene.placement import TALL_M, Placement, prop_top_m
from app.scene.props import PROP_REACH_M, PROPS
from app.scene.themes import THEMES
from app.scene.top_up import MIN_PROPS, top_up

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
    assert [a["name"] for a in added[:3]] == ["crate", "barrel", "sandbag_stack"]


def test_every_added_prop_passes_the_placement_check_and_none_overlap(placement):
    props = [ONE, *top_up(PAPER, placement, [ONE], THEME)]
    for i, p in enumerate(props[1:], 1):
        assert placement.check(p["name"], p["params"]).allowed
        for q in props[:i]:
            reach = PROP_REACH_M[p["name"]] + PROP_REACH_M[q["name"]]
            assert (
                math.dist(
                    (p["params"]["x"], p["params"]["y"]), (q["params"]["x"], q["params"]["y"])
                )
                >= reach
            )


def test_added_props_are_low_so_no_sightline_rule_applies(placement):
    for p in top_up(PAPER, placement, [ONE], THEME):
        top = prop_top_m(p["name"], PROPS[p["name"]].params.model_validate(p["params"]), THEME)
        assert top <= TALL_M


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
