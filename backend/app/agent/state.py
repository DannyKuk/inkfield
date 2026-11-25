"""The graph's state. Everything in it is plain JSON, so a checkpoint stores it as it is.

A layout is a dict (`Layout.model_dump(mode="json")`), never a `Layout` object. Each time the
layout changes a new entry is appended to `layout_versions`: the user's drawing is never
overwritten (version 1 is what was read).
"""

import operator
from typing import Annotated, Any, TypedDict

STAGES = ("read", "check", "playtest", "propose_fixes", "approve", "apply", "scene")
MAX_FIX_ROUNDS = 4  # spawns, objective, obstacles, structure (docs/decisions/fix-rounds.md)


class LayoutVersion(TypedDict):
    version: int  # 1, 2, ...
    stage: str  # the stage that made it: "read" or "apply"
    note: str  # one line: what changed
    layout: dict[str, Any]


class PipelineState(TypedDict, total=False):
    sketch: str  # which sample the stub "read" returns (a name under tests/fixtures)
    layout_versions: list[LayoutVersion]
    round: int  # fix round, from 1
    check: dict[str, Any]  # rule results
    playtest: dict[str, Any]  # bot results
    options: list[dict[str, Any]]  # fixes offered this round
    approved: list[dict[str, Any]]  # one entry per round: {"round", "answer"}
    scene: dict[str, Any]
    cost_usd: Annotated[float, operator.add]  # every node adds its model spend


def current_layout(state: PipelineState) -> dict[str, Any]:
    return state["layout_versions"][-1]["layout"]
