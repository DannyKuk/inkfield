"""Scene dressing: Luna places props through the prop tools; code keeps only the allowed ones."""

import logging
import math
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from pydantic import ValidationError

from app.layout import Layout
from app.llm.cost import BudgetExceeded, RunLedger, UnknownPrice, ledger_for, price_of
from app.llm.factory import bind_tools, make_llm
from app.llm.recording import RecordingError, RecordingLeak, ReplayMiss
from app.prompts import load_prompt, prompt_sections
from app.scene.placement import CLEAR_M, OPENING_CLEAR_M, TALL_M, Placement
from app.scene.props import PROPS, REACH_TEXT, prop_tool_schemas, reach_m
from app.scene.themes import THEMES, Theme
from app.settings import REPO_ROOT, Settings, get_settings

log = logging.getLogger(__name__)

CONFIG_PATH = REPO_ROOT / "config" / "scene_dressing.toml"
TAG = "scene dressing"  # the ledger tag of the dressing's model calls
SETUP_FAULTS = (ReplayMiss, UnknownPrice, RecordingError, RecordingLeak)
_MAX_TEXT = 200  # the longest error sent back to the model
OVERLAP = "overlaps_prop"
OVERLAP_TEXT = "It would overlap a prop placed earlier."

LlmFor = Callable[[RunLedger], BaseChatModel]


def load_config(path: Path | None = None) -> dict[str, dict[str, Any]]:
    with (path or CONFIG_PATH).open("rb") as f:
        return tomllib.load(f)


_CONFIG = load_config()
MAX_TURNS: int = _CONFIG["dressing"]["max_turns"]
MAX_PROPS: int = _CONFIG["dressing"]["max_props"]
BUDGET_USD: float = _CONFIG["dressing"]["budget_usd"]
MAX_OUTPUT_TOKENS: int = _CONFIG["dressing"]["max_output_tokens"]


@dataclass(frozen=True)
class Dressing:
    theme: str  # the theme the placements were checked for
    props: list[dict[str, Any]]  # kept: {"name", "params"}, params as the tool takes them
    refused: list[dict[str, Any]]  # dropped: {"name", "params", "reason"}; bad calls have no params
    cost_usd: float  # this dressing's model spend on the run's ledger
    model_calls: int
    tool_calls: int
    stopped: str | None = None  # why it ended early (budget, a failed request); None otherwise
    notes: list[str] = field(default_factory=list)  # the model's closing words, for the logs


def _g(value: float) -> str:
    return f"{round(value, 2):g}"


def _clip(text: str) -> str:
    return text if len(text) <= _MAX_TEXT else text[: _MAX_TEXT - 3] + "..."


def _theme_of(layout: Layout, theme: str | None) -> Theme:
    return THEMES[theme or layout.theme or "industrial"]


def _probe(x: float, y: float) -> dict[str, Any]:
    """Params for the hint's probe prop at (x, y): low, the smallest size."""
    name = _CONFIG["hint"]["probe"]
    small = {
        "crate": {"size": 0.4, "variant": "plain"},
        "barrel": {"radius": 0.2, "height": 0.6, "variant": "plain"},
        "sandbag_stack": {"length": 0.8, "layers": 1, "variant": "straight"},
        "rock": {"radius": 0.3, "variant": "slab"},
    }[name]
    return {"x": x, "y": y, "rotation_deg": 0.0, **small}


def _largest_rectangle(grid: np.ndarray) -> tuple[int, int, int, int, int]:
    """(cells, row0, col0, row1, col1) of the largest all-true rectangle, ends inclusive."""
    best = (0, 0, 0, 0, 0)
    heights = np.zeros(grid.shape[1], int)
    for r, row in enumerate(grid):
        heights = np.where(row, heights + 1, 0)
        stack: list[int] = []
        for c in range(len(heights) + 1):
            h = heights[c] if c < len(heights) else 0
            while stack and heights[stack[-1]] >= h:
                top = stack.pop()
                left = stack[-1] + 1 if stack else 0
                cells = int(heights[top]) * (c - left)
                if cells > best[0]:
                    best = (cells, r - int(heights[top]) + 1, left, r, c - 1)
            stack.append(c)
    return best


def free_ground(
    layout: Layout, placement: Placement, theme: Theme
) -> list[tuple[float, float, float, float]]:
    """Rectangles (x0, x1, y0, y1) of centres where the probe prop is allowed, largest first."""
    hint = _CONFIG["hint"]
    step, width, depth = hint["step_m"], *layout.size_m
    m = theme.floor_margin_m
    xs = np.arange(0.0, min(width + m, 500.0) + 1e-9, step)
    ys = np.arange(0.0, min(depth + m, 500.0) + 1e-9, step)
    name = hint["probe"]
    ok = np.array(
        [[placement.check(name, _probe(float(x), float(y))).allowed for x in xs] for y in ys]
    )
    areas = []
    while len(areas) < hint["max_areas"]:
        cells, r0, c0, r1, c1 = _largest_rectangle(ok)
        if cells < hint["min_cells"]:
            break
        areas.append((float(xs[c0]), float(xs[c1]), float(ys[r0]), float(ys[r1])))
        ok[r0 : r1 + 1, c0 : c1 + 1] = False
    return areas


def _pt(p: tuple[float, float]) -> str:
    return f"({_g(p[0])}, {_g(p[1])})"


def describe_for_dressing(
    layout: Layout, areas: list[tuple[float, float, float, float]]
) -> tuple[str, str]:
    """(map, free) text: the layout's parts, and the free-ground rectangles."""
    lines = ["Walls (centre lines):"]
    lines += [f"- {_pt(w.a)} to {_pt(w.b)}" for w in layout.walls] or ["- none"]
    lines.append("Covers (corners):")
    covers = [f"- {c.height}: " + ", ".join(_pt(p) for p in c.points) for c in layout.covers]
    lines += covers or ["- none"]
    m = layout.markers
    lines.append(
        f"Spawn A {_pt(m.spawn_a)}, spawn B {_pt(m.spawn_b)}, objective X {_pt(m.objective)}."
    )
    free = [f"- x {_g(x0)} to {_g(x1)}, y {_g(y0)} to {_g(y1)}" for x0, x1, y0, y1 in areas]
    return "\n".join(lines), "\n".join(free) or "- none found"


def dressing_prompt(
    layout: Layout,
    theme: Theme,
    areas: list[tuple[float, float, float, float]],
    max_props: int = MAX_PROPS,
    max_turns: int = MAX_TURNS,
) -> tuple[str, str]:
    """(system, request) for the dressing."""
    width, depth = layout.size_m
    margin = theme.floor_margin_m
    map_text, free = describe_for_dressing(layout, areas)
    text = load_prompt("scene_dressing").render(
        theme=theme.name,
        width=_g(width),
        depth=_g(depth),
        floor_x=_g(width + margin),
        floor_y=_g(depth + margin),
        margin=_g(margin),
        clear_m=_g(CLEAR_M),
        tall_m=_g(TALL_M),
        opening_m=_g(OPENING_CLEAR_M),
        reaches="; ".join(f"{name} {text}" for name, text in REACH_TEXT.items()),
        probe=_CONFIG["hint"]["probe"],
        probe_reach=_g(reach_m(_CONFIG["hint"]["probe"], _probe(0.0, 0.0))),
        max_props=max_props,
        max_turns=max_turns,
        map=map_text,
        free=free,
    )
    sections = prompt_sections(text)
    return sections["system"], sections["request"]


class _Placer:
    """Checks each tool call; keeps the allowed props and answers every call in text."""

    def __init__(self, layout: Layout, theme: Theme, placement: Placement, max_props: int):
        self.layout, self.theme, self.placement = layout, theme, placement
        self.max_props = max_props
        self.props: list[dict[str, Any]] = []
        self.refused: list[dict[str, Any]] = []
        self.calls = 0

    def place(self, name: str, args: Any) -> str:
        self.calls += 1
        if name not in PROPS:
            self.refused.append({"name": name, "params": None, "reason": "unknown_tool"})
            return f"error: no such tool; use one of {', '.join(PROPS)}"
        if len(self.props) >= self.max_props:
            self.refused.append({"name": name, "params": None, "reason": "too_many"})
            return f"error: {self.max_props} props are placed already; stop placing"
        try:
            PROPS[name].run(self.theme, args)  # the limits a tool call must keep
            params = PROPS[name].params.model_validate(args)
        except ValidationError as err:
            self.refused.append({"name": name, "params": None, "reason": "bad_params"})
            fields = "; ".join(
                f"{'.'.join(str(p) for p in e['loc']) or 'input'}: {e['msg']}" for e in err.errors()
            )
            return _clip(f"error: not placed, {fields}")
        values = params.model_dump()
        verdict = self.placement.check(name, params)
        reason, text = verdict.reason, verdict.text
        if reason is None and self._overlaps(name, values):
            reason, text = OVERLAP, OVERLAP_TEXT
        if reason is not None:
            self.refused.append({"name": name, "params": values, "reason": reason})
            return f"refused ({reason}): {text} Not placed."
        self.props.append({"name": name, "params": values})
        return (
            f"placed: {name} at {_pt((values['x'], values['y']))} "
            f"({len(self.props)} of {self.max_props})"
        )

    def _overlaps(self, name: str, p: Mapping[str, Any]) -> bool:
        return any(
            math.dist((p["x"], p["y"]), (q["params"]["x"], q["params"]["y"]))
            < reach_m(name, p) + reach_m(q["name"], q["params"])
            for q in self.props
        )


def _worst_request(ledger: RunLedger, model: str) -> float:
    if model not in ledger.prices:
        return ledger.reserve_usd
    return max(ledger.reserve_usd, price_of(model, 0, MAX_OUTPUT_TOKENS, ledger.prices))


def dress(
    run_id: str,
    layout: Layout,
    theme: str | None = None,
    *,
    settings: Settings | None = None,
    llm_for: LlmFor | None = None,
    budget_usd: float = BUDGET_USD,
    max_turns: int = MAX_TURNS,
    max_props: int = MAX_PROPS,
    placement: Placement | None = None,
) -> Dressing:
    """Ask the model for props, check each call, answer refusals for up to `max_turns` requests.

    The layout is only read. `theme` is the shown theme (the layout's, else industrial).
    """
    s = settings or get_settings()
    th = _theme_of(layout, theme)
    ledger = ledger_for(run_id, s, tag=TAG)
    start = ledger.store.total(run_id, TAG)
    placement = placement or Placement(layout, th)
    placer = _Placer(layout, th, placement, max_props)
    sent = 0
    notes: list[str] = []

    def result(stopped: str | None = None) -> Dressing:
        return Dressing(
            theme=th.name,
            props=list(placer.props),
            refused=list(placer.refused),
            cost_usd=ledger.store.total(run_id, TAG) - start,
            model_calls=sent,
            tool_calls=placer.calls,
            stopped=stopped,
            notes=notes,
        )

    areas = free_ground(layout, placement, th)
    system, request = dressing_prompt(layout, th, areas, max_props, max_turns)
    messages: list[BaseMessage] = [SystemMessage(system), HumanMessage(request)]
    try:
        llm = (llm_for or (lambda lg: make_llm(s, ledger=lg)))(ledger)
        bound = bind_tools(llm, prop_tool_schemas(), max_tokens=MAX_OUTPUT_TOKENS)
    except Exception as err:  # a missing key, a provider not allowed here or without tools
        log.warning("dressing model setup failed: %s", type(err).__name__, exc_info=True)
        return result(stopped="the model could not be set up")
    worst = _worst_request(ledger, s.model)
    for turn in range(max_turns):
        spent = ledger.store.total(run_id, TAG) - start
        if spent + max(worst, ledger.store.dearest(run_id, TAG)) > budget_usd:
            return result(stopped=f"the dressing's model budget (${budget_usd:.4f}) is used up")
        try:
            reply = bound.invoke(messages)
        except BudgetExceeded as err:  # the run's own cap: the request was never sent
            return result(stopped=str(err))
        except SETUP_FAULTS:  # not a model failure, and record mode may have billed: never hide
            raise
        except Exception as err:  # its billed cost, if an answer came, is on the ledger
            sent += 1
            log.warning("dressing model call failed: %s", type(err).__name__, exc_info=True)
            return result(stopped="the model call failed")
        sent += 1
        if not isinstance(reply, AIMessage):
            return result()
        if reply.text.strip():
            notes.append(_clip(reply.text.strip()))
        answers = [
            ToolMessage(placer.place(c["name"], c["args"]), tool_call_id=c.get("id") or "")
            for c in reply.tool_calls
        ]
        for bad in reply.invalid_tool_calls:
            placer.calls += 1
            placer.refused.append({"name": bad.get("name"), "params": None, "reason": "bad_json"})
            answers.append(
                ToolMessage("error: the arguments were not JSON", tool_call_id=bad.get("id") or "")
            )
        if not answers or turn == max_turns - 1:
            return result()
        messages += [reply, *answers]
    return result()  # not reached: the last turn always returns
