"""The check stage: every map rule run on the newest layout."""

from typing import Any

from app.fixes.fence_gaps import scene_barriers
from app.layout import Layout
from app.rules.base import RuleContext, load_rules


def check_layout(layout: dict[str, Any]) -> dict[str, Any]:
    """`passed` is true when every "must" rule holds; "suggest" rules never fail the check.

    `barriers` are the lines (layout metres) where the scene stands its invisible wall."""
    parsed = Layout.model_validate(layout)
    ctx = RuleContext(parsed)
    results = [fn(ctx) for fn in load_rules().values()]
    passed = all(r.passed for r in results if r.kind == "must")
    barriers = scene_barriers(parsed, ctx.grid, ctx.on_map, ctx.config)
    return {
        "passed": passed,
        "rules": [r.to_dict() for r in results],
        "barriers": [[list(a), list(b)] for a, b in barriers],
    }
