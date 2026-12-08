"""The graph's state: plain JSON (layouts are dicts), so a checkpoint stores it as it is."""

import operator
from typing import Annotated, Any, NotRequired, TypedDict

STAGES = (
    "read",
    "read_question",
    "check",
    "playtest",
    "propose_fixes",
    "approve",
    "apply",
    "ask_suggestions",
    "openings",
    "approve_fence",
    "apply_fence",
    "scene",
)
MAX_FIX_ROUNDS = 4  # spawns, objective, obstacles, structure


class LayoutVersion(TypedDict):
    version: int  # 1, 2, ...
    stage: str  # the stage that made it: "read", "drawn", "apply", "apply_fence" or "edit"
    note: str  # one line: what changed
    layout: dict[str, Any]
    round: NotRequired[int]  # made by "apply": the fix round, the approved option and its cost
    option: NotRequired[str]
    cost: NotRequired[float]
    tested: NotRequired[dict[str, float | None]]  # the card's shares: normal, swapped, pooled


class PipelineState(TypedDict, total=False):
    sketch: str  # with no upload or versions: the sample "read" returns (under tests/fixtures)
    upload: str  # path of the stored, metadata-free image: "read" reads it
    reader: dict[str, Any]  # Jev's answers while reading, so no call is made twice
    read_answers: dict[str, str]  # the user's answers while reading, by question key
    read_question: dict[str, Any] | None  # the next question while reading: {"key", "ask"}
    read_again: bool  # "read" asked Jev and runs again, so the answer is stored first
    layout_versions: list[LayoutVersion]
    round: int  # fix round, from 1
    check: dict[str, Any]  # rule results
    playtest: dict[str, Any]  # bot results
    fix_round: dict[str, Any] | None  # the question's {"options", "problem", "escalation", ...}
    approved: list[dict[str, Any]]  # one entry per answer: {"round", "answer", "pass"}
    fix_memory: dict[str, Any] | None  # the applied card's record so far, till the next playtest
    suggestions: list[dict[str, Any]]  # the extra-round answers: {"pass", "extra", "answer"}
    resume_round: int  # the normal round to go on with after an extra round
    openings: dict[str, Any]  # the Openings step's {"options", "notes", "failing"}
    openings_pass: int  # the pass the Openings step started in; no fix round after it
    fence_answer: str  # the Openings question's answer: a fence's id or "skip"
    scene: dict[str, Any]
    cost_usd: Annotated[float, operator.add]  # every node adds its model spend


def current_version(state: PipelineState) -> int:
    return state["layout_versions"][-1]["version"]


def current_layout(state: PipelineState) -> dict[str, Any]:
    return state["layout_versions"][-1]["layout"]


def current_pass(state: PipelineState) -> int:
    """The edits saved so far; fix rounds start again at 1 after each, with their own memo."""
    return sum(1 for v in state.get("layout_versions", []) if v["stage"] == "edit")
