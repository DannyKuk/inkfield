"""The graph's state: plain JSON (layouts are dicts), so a checkpoint stores it as it is."""

import operator
from typing import Annotated, Any, TypedDict

STAGES = ("read", "check", "playtest", "propose_fixes", "approve", "apply", "scene")
MAX_FIX_ROUNDS = 4  # spawns, objective, obstacles, structure


class LayoutVersion(TypedDict):
    version: int  # 1, 2, ...
    stage: str  # the stage that made it: "read" or "apply"
    note: str  # one line: what changed
    layout: dict[str, Any]


class PipelineState(TypedDict, total=False):
    sketch: str  # which sample the stub "read" returns (a name under tests/fixtures)
    upload: str  # path of the stored, metadata-free image (the stub "read" ignores it)
    layout: dict[str, Any]  # a layout the user supplied: "read" takes it as version 1
    layout_versions: list[LayoutVersion]
    round: int  # fix round, from 1
    check: dict[str, Any]  # rule results
    playtest: dict[str, Any]  # bot results
    options: list[dict[str, Any]]  # fixes offered this round
    approved: list[dict[str, Any]]  # one entry per round: {"round", "answer"}
    scene: dict[str, Any]
    cost_usd: Annotated[float, operator.add]  # every node adds its model spend


def current_version(state: PipelineState) -> int:
    return state["layout_versions"][-1]["version"]


def current_layout(state: PipelineState) -> dict[str, Any]:
    return state["layout_versions"][-1]["layout"]
