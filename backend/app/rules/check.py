"""One call that checks a layout against every rule."""

from app.layout import Layout
from app.rules.base import RuleResult, run_all
from app.rules.config import Config


def check(layout: Layout, config: Config | None = None) -> list[RuleResult]:
    """Every rule's result in rule-number order, sharing one geometry context."""
    return run_all(layout, config)
