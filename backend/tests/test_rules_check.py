"""check(layout): every rule, in order, fast enough for live editing."""

import time
from pathlib import Path

import pytest

from app.layout import Layout
from app.rules.base import load_rules
from app.rules.check import check

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLES = ["digital-sketch.layout.json", "paper-sketch.layout.json"]


def sample(name: str) -> Layout:
    return Layout.model_validate_json((FIXTURES / name).read_text())


@pytest.mark.parametrize("name", SAMPLES)
def test_check_runs_every_rule_in_order(name):
    results = check(sample(name))
    assert [r.id for r in results] == sorted(load_rules())


@pytest.mark.serial
@pytest.mark.parametrize("name", SAMPLES)
def test_check_is_under_200_ms_warm(name):
    layout = sample(name)
    check(layout)  # warm: imports and one-off setup are paid here
    best = float("inf")
    for _ in range(3):
        start = time.perf_counter()
        check(layout)
        best = min(best, time.perf_counter() - start)
    assert best < 0.2, f"{best * 1000:.0f} ms"
