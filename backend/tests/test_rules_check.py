"""check(layout): every rule, in order, fast enough for live editing."""

from pathlib import Path

import pytest

from app.layout import Layout
from app.rules.base import check
from tests.timing import best_cpu_seconds, reference_seconds

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLES = ["digital-sketch.layout.json", "paper-sketch.layout.json"]


def sample(name: str) -> Layout:
    return Layout.model_validate_json((FIXTURES / name).read_text())


@pytest.mark.parametrize("name", SAMPLES)
def test_check_runs_every_rule_in_order(name):
    results = check(sample(name))
    assert [r.id for r in results] == list(range(1, 12))


@pytest.mark.parametrize("name", SAMPLES)
def test_check_is_fast_enough_for_live_editing(name):
    seconds, _ = best_cpu_seconds(check, lambda: sample(name))  # a fresh layout each run
    # about 30 to 40 ms on an idle machine; the unit is a fixed Python workload run just now
    assert seconds < 12 * reference_seconds(), f"{seconds * 1000:.0f} ms"
