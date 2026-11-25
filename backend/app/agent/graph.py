"""The pipeline as a LangGraph graph (docs/design.md section 2, docs/decisions/agent-runtime.md).

    read -> check -> playtest -> fair? -- yes --> scene
                                   | no (and rounds left)
                                   v
                          propose_fixes -> approve (interrupt) -> apply -> check ...

Every stage is a stub that returns sample data (`stubs.py`). Rules for nodes:
- `approve` only asks and records; code above `interrupt()` runs again on resume, so nothing
  expensive or with effects goes there (bots and models get their own node before it).
- Progress goes out with `get_stream_writer()`; nodes never touch the run store.
"""

from collections.abc import Callable
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt

from app.agent import stubs
from app.agent.state import MAX_FIX_ROUNDS, PipelineState, current_layout

SKIP = "skip"
# Called as `on_run(node, run_id, round)` every time a node body starts. Tests count with it.
NodeHook = Callable[[str, str, int], None]


def build_graph(
    checkpointer: BaseCheckpointSaver, on_run: NodeHook | None = None
) -> CompiledStateGraph:
    def seen(node: str, state: PipelineState, config: RunnableConfig) -> None:
        if on_run:
            on_run(node, config["configurable"]["thread_id"], state.get("round", 1))

    def progress(stage: str, **data: Any) -> None:
        get_stream_writer()({"stage": stage, **data})

    def read(state: PipelineState, config: RunnableConfig) -> PipelineState:
        seen("read", state, config)
        progress("read", progress=1.0)
        layout = stubs.sample_layout(state.get("sketch", "paper-sketch"))
        first = {"version": 1, "stage": "read", "note": "as read", "layout": layout}
        return {"layout_versions": [first], "round": 1, "approved": [], "cost_usd": 0.0}

    def check(state: PipelineState, config: RunnableConfig) -> PipelineState:
        seen("check", state, config)
        progress("check", progress=1.0)
        return {"check": stubs.check_layout(current_layout(state))}

    def playtest(state: PipelineState, config: RunnableConfig) -> PipelineState:
        seen("playtest", state, config)
        round_no = state["round"]
        for i in (1, 2, 3):
            progress("playtest", progress=i / 3)
        return {"playtest": stubs.playtest(round_no)}

    def propose_fixes(state: PipelineState, config: RunnableConfig) -> PipelineState:
        seen("propose_fixes", state, config)
        progress("propose_fixes", progress=1.0)
        return {"options": stubs.fix_options(state["round"])}

    def approve(state: PipelineState, config: RunnableConfig) -> PipelineState:
        seen("approve", state, config)
        answer = interrupt(
            {
                "round": state["round"],
                "question": "Which fix do you approve?",
                "options": state["options"],
                "skip": SKIP,
            }
        )
        entry = {"round": state["round"], "answer": answer}
        return {"approved": [*state.get("approved", []), entry]}

    def apply(state: PipelineState, config: RunnableConfig) -> PipelineState:
        seen("apply", state, config)
        answer = state["approved"][-1]["answer"]
        out: PipelineState = {"round": state["round"] + 1}
        chosen = next((o for o in state["options"] if o["id"] == answer), None)
        if chosen:  # "skip" or an unknown id changes nothing
            versions = state["layout_versions"]
            layout = stubs.apply_option(current_layout(state), chosen)
            new = {
                "version": versions[-1]["version"] + 1,
                "stage": "apply",
                "note": chosen["label"],
                "layout": layout,
            }
            out["layout_versions"] = [*versions, new]
        return out

    def scene(state: PipelineState, config: RunnableConfig) -> PipelineState:
        seen("scene", state, config)
        progress("scene", progress=1.0)
        return {"scene": stubs.build_scene(current_layout(state))}

    def after_playtest(state: PipelineState) -> str:
        done = state["playtest"]["fair"] or state["round"] > MAX_FIX_ROUNDS
        return "scene" if done else "propose_fixes"

    g = StateGraph(PipelineState)
    for node in (read, check, playtest, propose_fixes, approve, apply, scene):
        g.add_node(node.__name__, node)
    g.add_edge(START, "read")
    g.add_edge("read", "check")
    g.add_edge("check", "playtest")
    g.add_conditional_edges("playtest", after_playtest, ["scene", "propose_fixes"])
    g.add_edge("propose_fixes", "approve")
    g.add_edge("approve", "apply")
    g.add_edge("apply", "check")
    g.add_edge("scene", END)
    return g.compile(checkpointer=checkpointer)
