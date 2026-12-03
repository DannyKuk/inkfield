"""The barriers of a fix card's After layout, as the 3D preview asks for them."""

import pytest

from app.agent import check_stage
from app.layout import Layout
from tests.test_border import cards, without
from tests.test_map_area import sample

pytestmark = pytest.mark.real_stages


def barriers(layout: Layout | dict) -> list:
    data = layout if isinstance(layout, dict) else layout.model_dump(mode="json")
    return check_stage.check_layout(data)["barriers"]


def test_a_fence_card_keeps_the_edge_barriers_it_had():
    layout = sample("paper")
    now = barriers(layout)
    assert now
    options = cards(layout)["options"]
    assert len(options) >= 2
    for option in options:
        assert barriers(option["after"]) == now, option["id"]


def test_a_change_to_the_outline_changes_the_barriers_the_preview_must_ask_for():
    closed = sample("digital")
    assert barriers(closed) == []
    assert barriers(without(closed, [4, 5, 6]))
