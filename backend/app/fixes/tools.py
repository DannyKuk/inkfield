"""Read-only check tools Luna may call before proposing: rule check, sight, walking distance."""

import json
import math
from functools import cached_property
from typing import Any

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field, field_validator

from app.fixes.actions import (
    ROUND_KINDS,
    ActionRefused,
    apply_actions,
    parse_actions,
    removed_covers,
)
from app.fixes.answer import plain_action
from app.fixes.config import load_config
from app.fixes.validate import check_spots
from app.layout import Layout, Point
from app.prompts import load_prompt
from app.rules.base import RuleContext, RuleResult, load_rules
from app.rules.paths import walk_distance

MAX_CALLS: int = load_config()["tools"]["max_calls"]
_OUT_OF_CALLS = "error: no more tool calls for this answer; propose now"
_MAX_TEXT = 300  # the longest error or rule explanation sent back to the model
_BAD_INPUT = "error: wrong input shape; use the documented arguments"


class _RuleCheckArgs(BaseModel):
    actions: str = Field(description="a JSON list of 1 to 3 actions")

    @field_validator("actions", mode="before")
    @classmethod
    def _list_as_text(cls, value: Any) -> Any:
        """A real JSON list is turned into text; the declared schema stays text."""
        return json.dumps(value) if isinstance(value, list) else value


class _PointsArgs(BaseModel):
    from_x: float = Field(description="metres")
    from_y: float = Field(description="metres")
    to_x: float = Field(description="metres")
    to_y: float = Field(description="metres")


def _clip(text: str) -> str:
    return text if len(text) <= _MAX_TEXT else text[: _MAX_TEXT - 3] + "..."


def _number(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


def _run_rules(ctx: RuleContext) -> list[RuleResult]:
    return [fn(ctx) for fn in load_rules().values()]


def _rule_entry(now: RuleResult, was: RuleResult) -> dict:
    entry = {
        "id": now.id,
        "name": now.name,
        "kind": now.kind,
        "passed": now.passed,
        "value": _number(now.value),
        "was": _number(was.value),
        "threshold": _number(now.threshold),
        "unit": now.unit,
    }
    if not now.passed:
        entry["why"] = _clip(now.explanation)
    return entry


class FixTools:
    """The tools bound to one layout and one round; `tools` is what goes to the model.

    Each call counts, errors included; past `max_calls` a tool returns an error and does nothing.
    Every bad input comes back as a short `error:` or `refused:` string, never an exception.
    """

    def __init__(
        self,
        layout: Layout,
        round_no: int,
        max_calls: int | None = None,
        asked: Layout | None = None,
    ):
        self.layout = layout
        self.asked = asked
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

    def rule_check(self, actions: str) -> str:
        """Apply the JSON list of actions to a copy of the layout; JSON of the rules that fail."""
        if (out := self._spend()) is not None:
            return out
        try:
            raw = json.loads(actions)
        except ValueError, RecursionError, TypeError:
            return "error: actions must be a JSON list of action objects"
        try:
            if isinstance(raw, list):
                raw = [plain_action(a) for a in raw]  # the answer's shape works too
            typed = parse_actions(self.round_no, raw)
            after_layout = apply_actions(self.layout, self.round_no, typed)
        except ActionRefused as err:
            return _clip(f"refused: {err}")
        except RecursionError, ValueError:  # deep nesting, or an int too long to print
            return "error: actions could not be read"
        after = {r.id: r for r in _run_rules(RuleContext(after_layout))}
        before = self._baseline
        fixed = [i for i in after if not before[i].passed and after[i].passed]
        broken = [i for i in after if before[i].passed and not after[i].passed]
        failing = [i for i in after if not after[i].passed]
        shown = sorted({*fixed, *broken, *failing})
        report: dict[str, Any] = {
            "failing_now": [i for i in before if not before[i].passed],
            "failing_after": failing,
            "fixed": fixed,
            "broken": broken,
            "rules": [_rule_entry(after[i], before[i]) for i in shown],
        }
        try:  # the spot checks validation runs before the rules
            check_spots(
                self.layout, after_layout, self.asked, removed_covers(typed), overlaps=False
            )
        except ActionRefused as err:
            report["breaks"] = _clip(str(err))
        return json.dumps(report, separators=(",", ":"))

    def line_of_sight(self, from_x: Any, from_y: Any, to_x: Any, to_y: Any) -> str:
        if (out := self._spend()) is not None:
            return out
        points = self._points(from_=(from_x, from_y), to=(to_x, to_y))
        if isinstance(points, str):
            return points
        pa, pb = points
        grid = self._ctx.grid
        buried = [n for n, p in (("from", pa), ("to", pb)) if grid.standing_point(p) is None]
        if buried:
            return f"error: {' and '.join(buried)} point sits inside a wall or cover"
        return json.dumps({"visible": self._ctx.sight.visible(pa, pb)})

    def walking_distance(self, from_x: Any, from_y: Any, to_x: Any, to_y: Any) -> str:
        if (out := self._spend()) is not None:
            return out
        points = self._points(from_=(from_x, from_y), to=(to_x, to_y))
        if isinstance(points, str):
            return points
        pa, pb = points
        grid = self._ctx.map_grid
        stuck = [n for n, p in (("from", pa), ("to", pb)) if grid.nearest_walkable(p) is None]
        if stuck:
            return f"error: {' and '.join(stuck)} point is inside a wall or cover, or off the map"
        metres = walk_distance(grid, pa, pb)
        if not math.isfinite(metres):
            return json.dumps({"walk_m": None, "reachable": False})
        return json.dumps({"walk_m": round(metres, 1), "reachable": True})

    def _points(self, **named: tuple[Any, Any]) -> tuple[Point, Point] | str:
        width, depth = self.layout.size_m
        parsed: list[Point] = []
        for name, raw in named.items():
            name = name.rstrip("_")
            if not all(isinstance(v, int | float) and not isinstance(v, bool) for v in raw):
                return f"error: {name} must be numbers in metres"
            try:
                x, y = float(raw[0]), float(raw[1])
            except OverflowError:
                return f"error: {name} is off the map"
            if not (math.isfinite(x) and math.isfinite(y)):
                return f"error: {name} must be numbers in metres"
            if not (0 <= x <= width and 0 <= y <= depth):
                return f"error: {name} is off the map (x 0 to {width:g}, y 0 to {depth:g})"
            parsed.append((x, y))
        return parsed[0], parsed[1]
