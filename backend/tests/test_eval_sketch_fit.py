"""The fit that places a photo's answer key over its reading: scale, turn and offset only."""

import json
from math import radians
from pathlib import Path

import numpy as np
import pytest

from app.evals import sketch_fit as fit
from app.evals.sketch_match import Plan, score
from app.layout import Layout

FIXTURES = Path(__file__).parent / "fixtures"
NAMES = sorted(p.name.removesuffix(".layout.json") for p in (FIXTURES / "eval_maps").glob("*.json"))


def key_of(name: str) -> Plan:
    return Plan.from_layout(
        Layout.model_validate_json((FIXTURES / "eval_maps" / f"{name}.layout.json").read_text())
    )


def ends(plan: Plan) -> np.ndarray:
    return np.array([p for w in plan.walls for p in w], float)


@pytest.mark.parametrize("name", NAMES)
def test_a_key_moved_by_a_known_scale_turn_and_offset_is_found_again(name: str) -> None:
    key = key_of(name)
    known = fit.Similarity(0.8, radians(5), 7.0, -3.0)
    reading = key.moved(known)
    found = fit.fit_key(key, reading)
    assert found.ok and found.reason == ""
    assert np.abs(found.map(ends(key)) - known(ends(key))).max() < 0.01
    assert found.scale == pytest.approx(0.8, abs=1e-3) and found.turn_deg == pytest.approx(
        5, abs=0.01
    )
    assert score(found_plan(key, found), reading).walls.fp == 0


def found_plan(key: Plan, found: fit.Fit) -> Plan:
    return fit.place(key, found.map)


def test_a_fit_that_turned_over_20_degrees_or_lost_the_walls_fails_with_its_reason() -> None:
    key = key_of("02-diagonals")
    turned = fit.judged(
        key, key.moved(fit.Similarity(1.0, radians(25), 0, 0)), fit.Similarity(1.0, radians(25))
    )
    assert not turned.ok and turned.reason == "turned"
    other = key_of("03-rooms").moved(fit.Similarity(1.0, 0.0, 200.0, 200.0))
    lost = fit.judged(key, other, fit.Similarity())
    assert not lost.ok and lost.reason == "kept" and lost.kept < 0.5


@pytest.mark.parametrize("sid", ["arena-digital", "lanes-tablet"])
def test_a_sketch_made_with_a_plain_scale_and_turn_is_fitted_to_its_known_warp(sid: str) -> None:
    truth = json.loads((FIXTURES / "eval_sketches" / f"{sid}.truth.json").read_text())
    key = Plan.from_layout(Layout.model_validate(truth["truth_map"]))
    image = Plan.from_layout(Layout.model_validate(truth["truth_image"]))
    found = fit.fit_key(key, image)
    assert found.ok
    assert np.abs(found.map(ends(key)) - ends(image)).max() < 0.1
