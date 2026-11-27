"""Read-only check tools Luna may call before proposing: rule check, sight, walking distance."""

import json
import math
from functools import cached_property
from typing import Any

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.fixes.actions import ROUND_KINDS, ActionRefused, apply_actions, parse_actions
from app.fixes.config import load_config
from app.layout import Layout, Point
from app.prompts import load_prompt
from app.rules.base import RuleContext, RuleResult, load_rules
from app.rules.paths import walk_distance

MAX_CALLS: int = load_config()["tools"]["max_calls"]
_OUT_OF_CALLS = "error: no more tool calls this round; propose now"
_BAD_INPUT = "error: wrong input shape; use the documented arguments"


class _RuleCheckArgs(BaseModel):
    actions: list[Any] = Field(description="the actions, in the format of a proposal")


class _PointsArgs(BaseModel):
    a: list[Any] = Field(description="[x, y] in metres")
    b: list[Any] = Field(description="[x, y] in metres")


def _number(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


def _run_rules(ctx: RuleContext) -> list[RuleResult]:
    return [fn(ctx) for fn in load_rules().values()]


def _rule_entry(now: RuleResult, was: RuleResult) -> dict:
    return {
        "id": now.id,
        "name": now.name,
        "kind": now.kind,
        "passed": now.passed,
        "value": _number(now.value),
        "was": _number(was.value),
        "threshold": _number(now.threshold),
        "unit": now.unit,
    }


class FixTools:
    """The tools bound to one layout and one round; `tools` is what goes to the model.

    Each call counts, errors included; past `max_calls` a tool returns an error and does nothing.
    Every bad input comes back as a short `error:` or `refused:` string, never an exception.
    """

    def __init__(self, layout: Layout, round_no: int, max_calls: int | None = None):
        self.layout = layout
        self.round_no = round_no
        self.max_calls = MAX_CALLS if max_calls is None else max_calls
        self.calls = 0

    @cached_property
    def _ctx(self) -> RuleContext:
        return RuleContext(self.layout)

    @cached_property
    def _baseline(self) -> dict[int, RuleResult]:
        return {r.id: r for r in _run_rules(self._ctx)}

    @cached_property
    def tools(self) -> list[StructuredTool]:
        kinds = ", ".join(ROUND_KINDS.get(self.round_no, ()))
        rule_check = load_prompt("tool_rule_check").render(kinds=kinds)
        return [
            self._tool("rule_check", rule_check, self.rule_check, _RuleCheckArgs),
            self._tool(
                "line_of_sight",
                load_prompt("tool_line_of_sight").render(),
                self.line_of_sight,
                _PointsArgs,
            ),
            self._tool(
                "walking_distance",
                load_prompt("tool_walking_distance").render(),
                self.walking_distance,
                _PointsArgs,
            ),
        ]

    def _tool(self, name: str, description: str, func, schema: type[BaseModel]) -> StructuredTool:
        return StructuredTool.from_function(
            func=func,
            name=name,
            description=description.strip(),
            args_schema=schema,
            handle_validation_error=lambda _: self._spend() or _BAD_INPUT,
        )

    def _spend(self) -> str | None:
        """None while calls are left (and counts this one), else the error to return."""
        if self.calls >= self.max_calls:
            return _OUT_OF_CALLS
        self.calls += 1
        return None

    def rule_check(self, actions: list[Any]) -> str:
        """Apply the actions to a copy of the layout; JSON of the rules that changed or fail."""
        if (out := self._spend()) is not None:
            return out
        try:
            after_layout = apply_actions(
                self.layout, self.round_no, parse_actions(self.round_no, actions)
            )
        except ActionRefused as err:
            return f"refused: {err}"
        after = {r.id: r for r in _run_rules(RuleContext(after_layout))}
        before = self._baseline
        fixed = [i for i in after if not before[i].passed and after[i].passed]
        broken = [i for i in after if before[i].passed and not after[i].passed]
        failing = [i for i in after if not after[i].passed]
        shown = sorted({*fixed, *broken, *failing})
        return json.dumps(
            {
                "failing_now": [i for i in before if not before[i].passed],
                "failing_after": failing,
                "fixed": fixed,
                "broken": broken,
                "rules": [_rule_entry(after[i], before[i]) for i in shown],
            },
            separators=(",", ":"),
        )

    def line_of_sight(self, a: list[Any], b: list[Any]) -> str:
        if (out := self._spend()) is not None:
            return out
        points = self._points(a=a, b=b)
        if isinstance(points, str):
            return points
        pa, pb = points
        grid = self._ctx.grid
        buried = [n for n, p in (("a", pa), ("b", pb)) if grid.standing_point(p) is None]
        if buried:
            return f"error: {' and '.join(buried)} sits inside a wall or cover"
        return json.dumps({"visible": self._ctx.sight.visible(pa, pb)})

    def walking_distance(self, a: list[Any], b: list[Any]) -> str:
        if (out := self._spend()) is not None:
            return out
        points = self._points(a=a, b=b)
        if isinstance(points, str):
            return points
        pa, pb = points
        grid = self._ctx.map_grid
        stuck = [n for n, p in (("a", pa), ("b", pb)) if grid.nearest_walkable(p) is None]
        if stuck:
            return f"error: {' and '.join(stuck)} is inside a wall or cover, or off the map area"
        metres = walk_distance(grid, pa, pb)
        if not math.isfinite(metres):
            return json.dumps({"walk_m": None, "reachable": False})
        return json.dumps({"walk_m": round(metres, 1), "reachable": True})

    def _points(self, **named: Any) -> tuple[Point, Point] | str:
        width, depth = self.layout.size_m
        parsed: list[Point] = []
        for name, raw in named.items():
            ok = (
                isinstance(raw, list | tuple)
                and len(raw) == 2
                and all(isinstance(v, int | float) and not isinstance(v, bool) for v in raw)
                and all(math.isfinite(v) for v in raw)
            )
            if not ok:
                return f"error: {name} must be [x, y] in metres"
            x, y = float(raw[0]), float(raw[1])
            if not (0 <= x <= width and 0 <= y <= depth):
                return f"error: {name} is off the map (x 0 to {width:g}, y 0 to {depth:g})"
            parsed.append((x, y))
        return parsed[0], parsed[1]
