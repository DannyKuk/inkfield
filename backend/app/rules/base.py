"""The rule framework: result type, shared context, registry.

A rule is `(ctx: RuleContext) -> RuleResult`, registered with `@rule(...)` in its own module
`app/rules/rule_<name>.py`; `run_all` imports every such module.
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
from app.rules.routes import Route, main_routes
from app.rules.sight import Sight

Kind = Literal["must", "suggest"]


@dataclass(frozen=True)
class RuleResult:
    """One rule's finding: `value` measured against `threshold`, both in `unit`.

    Yes/no rules use 1.0 for "yes" against 0.0. `location` is points in metres for the UI."""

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
    def map_grid(self) -> Grid:
        """The walk grid cut to the bounding box of walls and markers (no walls: all of it)."""
        layout = self.layout
        if not layout.walls:
            return self.grid
        m = layout.markers
        xs = [p[0] for w in layout.walls for p in (w.a, w.b)] + [
            p[0] for p in (m.spawn_a, m.spawn_b, m.objective)
        ]
        ys = [p[1] for w in layout.walls for p in (w.a, w.b)] + [
            p[1] for p in (m.spawn_a, m.spawn_b, m.objective)
        ]
        pad = 0.2  # half a wall thickness
        centres = self.grid.centres
        outside = (
            (centres[..., 0] < min(xs) - pad)
            | (centres[..., 0] > max(xs) + pad)
            | (centres[..., 1] < min(ys) - pad)
            | (centres[..., 1] > max(ys) + pad)
        )
        return self.grid.with_blocked(outside)

    @cached_property
    def main_routes(self) -> dict[str, Route | None]:
        """Shortest walk from each spawn to X on the map grid, keyed "A" and "B"."""
        return main_routes(self.map_grid, self.layout.markers)

    @cached_property
    def longest_walk_m(self) -> float:
        """Longest walk in spawn A's area: two sweeps, a close lower bound."""
        grid = self.map_grid
        field_a = distance_field(grid, self.layout.markers.spawn_a)
        far = np.unravel_index(
            int(np.argmax(np.where(np.isfinite(field_a), field_a, -1.0))), field_a.shape
        )
        field_far = distance_field(grid, grid.centre_of((int(far[0]), int(far[1]))))
        return float(np.max(np.where(np.isfinite(field_far), field_far, 0.0)))

    def unplaced(self, **points: tuple[float, float]) -> list[str]:
        """Names of markers buried in a wall or cover (nothing can be measured for them)."""
        return [n for n, p in points.items() if self.grid.nearest_walkable(p) is None]

    def section(self, key: str) -> dict:
        return self.config[key]


def buried_text(names: list[str], consequence: str) -> str:
    """Sentence for markers buried in a wall or cover ("Spawn A sits inside ..., so ...")."""
    verb = "sits" if len(names) == 1 else "sit"
    subject = " and ".join(names)
    return f"{subject[0].upper()}{subject[1:]} {verb} inside a wall or cover, so {consequence}."


RuleFn = Callable[[RuleContext], RuleResult]
_REGISTRY: dict[int, RuleFn] = {}


def rule(rule_id: int) -> Callable[[RuleFn], RuleFn]:
    """Register a rule function under its rule number."""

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
