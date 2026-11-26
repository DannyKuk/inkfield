"""The check stage: every map rule run on the newest layout."""

from typing import Any

from app.layout import Layout
from app.rules.base import check


def check_layout(layout: dict[str, Any]) -> dict[str, Any]:
    """`passed` is true when every "must" rule holds; "suggest" rules never fail the check."""
    results = check(Layout.model_validate(layout))
    passed = all(r.passed for r in results if r.kind == "must")
    return {"passed": passed, "rules": [r.to_dict() for r in results]}
