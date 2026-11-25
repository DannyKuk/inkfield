"""The rule framework: result type, shared context, registry (docs/decisions/rules.md).

A rule is a function `(ctx: RuleContext) -> RuleResult` registered with `@rule(...)` in its own
module `app/rules/rule_<name>.py`; `run_all` imports every such module, so adding a rule never
touches another rule's file.
"""

import importlib
import pkgutil
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from functools import cached_property
from typing import Literal

import numpy as np

from app.layout import Layout, Point
from app.rules.config import Config, load_config
from app.rules.grid import Grid
from app.rules.paths import distance_field
from app.rules.sight import Sight

Kind = Literal["must", "suggest"]


@dataclass(frozen=True)
class RuleResult:
    """One rule's finding. `value` is what was measured and `threshold` what it was held to, both
    in `unit`; yes/no rules use 1.0 for "yes" (for example "can see") against a threshold of 0.0.
    `passed` is the verdict (the comparison direction differs per rule). `location` is a list of
    points in metres for the UI to mark."""

    id: int
    name: str
    kind: Kind
    passed: bool
    value: float | None
    threshold: float | None
    unit: str
    explanation: str
    location: list[Point] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


class RuleContext:
    """A layout plus the geometry rules share, built once on first use."""

    def __init__(self, layout: Layout, config: Config | None = None):
        self.layout = layout
        self.config = config if config is not None else load_config()

    @cached_property
    def grid(self) -> Grid:
        return Grid.from_layout(self.layout)

    @cached_property
    def sight(self) -> Sight:
        return Sight.from_layout(self.layout, self.grid)

    @cached_property
    def longest_walk_m(self) -> float:
        """Longest walkable distance on the map, from spawn A's walkable area (two sweeps: farthest
        cell from spawn A, then farthest from that; a close lower bound of the area's diameter)."""
        field_a = distance_field(self.grid, self.layout.markers.spawn_a)
        far = np.unravel_index(
            int(np.argmax(np.where(np.isfinite(field_a), field_a, -1.0))), field_a.shape
        )
        field_far = distance_field(self.grid, self.grid.centre_of((int(far[0]), int(far[1]))))
        return float(np.max(np.where(np.isfinite(field_far), field_far, 0.0)))

    def section(self, key: str) -> dict:
        return self.config[key]


RuleFn = Callable[[RuleContext], RuleResult]
_REGISTRY: dict[int, RuleFn] = {}


def rule(rule_id: int) -> Callable[[RuleFn], RuleFn]:
    """Register a rule function under its number from docs/design.md section 6."""

    def register(fn: RuleFn) -> RuleFn:
        if rule_id in _REGISTRY and _REGISTRY[rule_id].__module__ != fn.__module__:
            raise ValueError(f"rule {rule_id} is registered twice")
        _REGISTRY[rule_id] = fn
        return fn

    return register


def load_rules() -> dict[int, RuleFn]:
    """Import every `rule_*.py` module next to this file; the registry by rule id."""
    import app.rules as package

    for info in pkgutil.iter_modules(package.__path__):
        if info.name.startswith("rule_"):
            importlib.import_module(f"app.rules.{info.name}")
    return dict(sorted(_REGISTRY.items()))


def run_rule(rule_id: int, layout: Layout, config: Config | None = None) -> RuleResult:
    return load_rules()[rule_id](RuleContext(layout, config))


def run_all(layout: Layout, config: Config | None = None) -> list[RuleResult]:
    ctx = RuleContext(layout, config)
    return [fn(ctx) for fn in load_rules().values()]
