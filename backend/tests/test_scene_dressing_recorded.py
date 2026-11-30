"""Both samples dressed on Luna's recorded answers. No model call."""

import pytest

from app.llm.cost import ledger_for
from app.scene.dressing import TAG
from app.scene.placement import Placement
from app.scene.props import PROPS
from app.scene.themes import THEMES
from tests.record_scene_dressing import dress_sample, sample
from tests.replay import replay_settings

RECORDED = {  # sample: (kept by name, cost in USD)
    "digital": ({"barrel": 12, "crate": 8, "lamp": 4}, 0.00184916),
    "paper": ({"barrel": 12, "crate": 10, "lamp": 2}, 0.002391965),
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
