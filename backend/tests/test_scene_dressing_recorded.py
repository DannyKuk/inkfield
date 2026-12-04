"""Both samples dressed on Luna's recorded answers. No model call."""

import pytest

from app.llm.cost import ledger_for
from app.scene.dressing import TAG
from app.scene.placement import Placement
from app.scene.props import (
    BARREL_RADIUS_M,
    CRATE_SIZE_M,
    LAMP_HEIGHT_M,
    PROPS,
    ROCK_RADIUS_M,
    SANDBAG_LENGTH_M,
)
from app.scene.themes import THEMES
from tests.record_scene_dressing import dress_sample, sample
from tests.replay import replay_settings

SIZE_LIMITS = {
    "crate": ("size", CRATE_SIZE_M),
    "barrel": ("radius", BARREL_RADIUS_M),
    "sandbag_stack": ("length", SANDBAG_LENGTH_M),
    "lamp": ("height", LAMP_HEIGHT_M),
    "rock": ("radius", ROCK_RADIUS_M),
}
RECORDED = {  # sample: (kept by name, cost in USD)
    "digital": ({"barrel": 7, "crate": 12, "lamp": 5}, 0.00177138),
    "paper": ({"barrel": 8, "crate": 13, "lamp": 3}, 0.001754685),
}


@pytest.mark.parametrize("name", list(RECORDED))
def test_the_recorded_dressing_replays_and_every_kept_prop_is_allowed(name, tmp_path):
    settings = replay_settings(data_dir=tmp_path)
    layout = sample(name)
    before = layout.model_dump()
    out = dress_sample(name, settings)
    kept, cost = RECORDED[name]
    assert (out.stopped, out.model_calls, out.refused) == (None, 2, [])
    assert {n: sum(p["name"] == n for p in out.props) for n in kept} == kept
    assert len(out.props) == sum(kept.values())
    assert out.cost_usd == pytest.approx(cost)
    calls = ledger_for(f"dress-{name}", settings).store.calls(f"dress-{name}")
    assert [c.tag for c in calls] == [TAG, TAG]
    assert sum(c.cost_usd for c in calls) == pytest.approx(cost)
    assert layout.model_dump() == before
    placement = Placement(layout, THEMES[out.theme])
    for prop in out.props:
        assert placement.check(prop["name"], prop["params"]).allowed
        assert PROPS[prop["name"]].run(THEMES[out.theme], prop["params"])


@pytest.mark.parametrize("name", list(RECORDED))
def test_the_recorded_props_are_big_ones(name, tmp_path):
    out = dress_sample(name, replay_settings(data_dir=tmp_path))
    big = [p for p in out.props if _is_big(p)]
    assert len(big) >= 0.75 * len(out.props)


def _is_big(prop) -> bool:
    """In the upper half of its tool's size range."""
    p, limits = prop["params"], SIZE_LIMITS[prop["name"]]
    key, (lo, hi) = limits
    return p[key] >= (lo + hi) / 2
