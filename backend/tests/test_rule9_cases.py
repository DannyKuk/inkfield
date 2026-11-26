"""Rule 9 against the example layouts of what counts as one passage."""

import pytest

from app.rules.base import run_rule
from tests.rule9_cases import CASES, MAIN_WRONG, matched


@pytest.mark.parametrize(
    "case",
    [
        pytest.param(
            c,
            id=c.id,
            marks=[pytest.mark.xfail(strict=True, reason=MAIN_WRONG[c.id])]
            if c.id in MAIN_WRONG
            else [],
        )
        for c in CASES
    ],
)
def test_rule9_case(case):
    r = run_rule(9, case.layout())
    assert matched(r.location, case.expect), f"{len(r.location)} markers at {r.location}"


def test_every_known_failure_names_a_case():
    assert set(MAIN_WRONG) <= {c.id for c in CASES}
