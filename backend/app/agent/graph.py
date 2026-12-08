"""The pipeline as a LangGraph graph.

    read <-> read_question (while the sketch leaves something unclear; read -> read after Jev)
    read -> check -> playtest -> openings (when the goal is met, or the 4 rounds are used up)
    else propose_fixes -> approve -> apply -> check -> playtest ...
    The goal met while rule 8 fails: ask_suggestions first; Yes runs an extra round (5, then 6)
    through propose_fixes -> approve -> apply, at most two a pass; No goes on to openings.
    approve: "retry" goes back to propose_fixes, "stop" on to the scene; a skip changes no map, so
    apply goes straight to the next round (or the scene after round 4) without playing again
    openings -> approve_fence -> apply_fence -> check -> playtest -> openings, for the open gaps
    left; with no card, or a skip, on to the scene. No fix round starts again in this step.
    The scene of a map that misses the goal carries a note on what still fails.
    A saved edit goes back in at check, as if `read` had just made it: a new pass from round 1.

`read_question` and `approve` only ask and record: code above `interrupt()` runs again on
resume, so bots and models get their own node before it.
"""

import asyncio
import logging
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt

from app.agent import (
    check_stage,
    fix_stage,
    left_out,
    playtest_stage,
    read_stage,
    scene_stage,
    stubs,
)
from app.agent.fix_contract import RETRY, STOP, fix_round_ask, openings_ask, suggestions_ask
from app.agent.state import (
    MAX_FIX_ROUNDS,
    LayoutVersion,
    PipelineState,
    current_layout,
    current_pass,
    current_version,
)
from app.fixes import fences, lines, suggestion
from app.fixes.actions import EXTRA_ROUNDS
from app.fixes.outcome import LAST_ROUND, outcome_of
from app.memory.service import FixMemory
from app.settings import Settings, get_settings

log = logging.getLogger(__name__)

INTERRUPTED = {
    "options": [],
    "problem": "failed",
    "escalation": "This round was interrupted by an update.",
    "failing": [],
}
# Called as `on_run(node, run_id, round)` every time a node body starts. Tests count with it.
NodeHook = Callable[[str, str, int], None]


def _tested(card: dict[str, Any]) -> dict[str, float | None]:
    """The approved card's win shares, so the Bots panel can say its fresh run differs."""
    return {
        "normal": card["normal"]["a_win_rate"],
        "swapped": card["swapped"]["a_win_rate"],
        "spawn_a_win_rate": card.get("spawn_a_win_rate"),
    }


async def _to_the_end[T](
    fn: Callable[..., T], *args: Any, on_cancel: Callable[[], None] | None = None
) -> T:
    """`fn` in a worker thread; a cancel waits for it, so its running model call is booked first.

    `on_cancel` is called on the first cancel, to ask `fn` to end early."""
    task = asyncio.ensure_future(asyncio.to_thread(fn, *args))
    try:
        await asyncio.wait({task})  # not `await task`: a cancel would end it before the thread
    except asyncio.CancelledError:
        if on_cancel:
            on_cancel()
        log.info("cancelled: waiting for %s to end", getattr(fn, "__name__", "the stage"))
        while not task.done():
            try:
                await asyncio.wait({task})
            except asyncio.CancelledError:
                pass  # cancelled again: the call still has to be booked
        if not task.cancelled():
            task.exception()  # retrieved: no "never retrieved" log
        raise
    return task.result()


def _tries(state: PipelineState) -> list[dict[str, Any]]:
    """The extra rounds the user said Yes to in this pass."""
    mine = [a for a in state.get("suggestions", []) if a["pass"] == current_pass(state)]
    return [a for a in mine if a["answer"] == suggestion.TRY]


def _asks(state: PipelineState) -> bool:
    """With the goal met: offer an extra round? Rule 8 fails, fewer than two ran in this pass,
    and the user hasn't said No in it."""
    mine = [a for a in state.get("suggestions", []) if a["pass"] == current_pass(state)]
    said_no = any(a["answer"] != suggestion.TRY for a in mine)
    return (
        suggestion.failing(state["check"]["rules"])
        and len(_tries(state)) < suggestion.MAX_EXTRA
        and not said_no
    )


def build_graph(
    checkpointer: BaseCheckpointSaver,
    files_dir: Path,
    on_run: NodeHook | None = None,
    settings: Settings | None = None,
    memory: FixMemory | None = None,
) -> CompiledStateGraph:
    """`files_dir/<run id>/` is where a stage keeps the files it makes."""
    settings = settings or get_settings()
    memory = memory or FixMemory.from_settings(settings)

    def seen(node: str, state: PipelineState, config: RunnableConfig) -> None:
        if on_run:
            on_run(node, config["configurable"]["thread_id"], state.get("round", 1))

    def progress(stage: str, **data: Any) -> None:
        get_stream_writer()({"stage": stage, **data})

    async def read(state: PipelineState, config: RunnableConfig) -> PipelineState:
        seen("read", state, config)
        out: PipelineState = {"read_question": None, "read_again": False, "cost_usd": 0.0}
        if state.get("upload"):
            progress("read", progress=0.0)  # only a real read takes long enough to show it
            run_id = config["configurable"]["thread_id"]
            upload, notes = Path(state["upload"]), read_stage.notes(state.get("read_answers", {}))
            # Lines of writing the user called notes; a stand-in reader takes just the image.
            read = read_stage.read_image(upload, notes) if notes else read_stage.read_image(upload)
            reading = await read
            sketch = files_dir / run_id / read_stage.SKETCH_IMAGE
            await asyncio.to_thread(read_stage.keep_image, reading, sketch)
            result = await _to_the_end(  # Jev's calls block: off the event loop
                read_stage.read_upload,
                reading,
                state.get("reader", {}),
                state.get("read_answers", {}),
                lambda: read_stage.decision_client(run_id, settings),
            )
            kept = files_dir / run_id / left_out.LEFT_OUT_FILE  # after the letters are picked
            await asyncio.to_thread(left_out.keep_left_out, reading, kept, result.markers)
            out = {"reader": result.memo, "read_question": result.question}
            out |= {"read_again": result.again, "cost_usd": result.cost_usd}
            if result.layout is None:
                progress("read", progress=1.0)
                return out
            layout = result.layout
        else:
            layout = stubs.sample_layout(state.get("sketch", "paper-sketch"))
        progress("read", progress=1.0)
        first = {"version": 1, "stage": "read", "note": "as read", "layout": layout}
        return {**out, "layout_versions": [first], "round": 1, "approved": []}

    def read_question(state: PipelineState, config: RunnableConfig) -> PipelineState:
        seen("read_question", state, config)
        pending = state["read_question"]
        answer = interrupt(pending["ask"])
        answers = {**state.get("read_answers", {}), pending["key"]: answer}
        return {"read_answers": answers, "read_question": None}

    def check(state: PipelineState, config: RunnableConfig) -> PipelineState:
        seen("check", state, config)
        progress("check", progress=0.0)
        results = check_stage.check_layout(current_layout(state))
        progress("check", progress=1.0)
        return {"check": {**results, "layout_version": current_version(state)}}

    async def playtest(state: PipelineState, config: RunnableConfig) -> PipelineState:
        seen("playtest", state, config)
        progress("playtest", progress=0.0)
        report = await playtest_stage.playtest_layout(
            current_layout(state), state["round"], lambda done: progress("playtest", progress=done)
        )
        out: PipelineState = {"playtest": {**report, "layout_version": current_version(state)}}
        if pending := state.get("fix_memory"):  # the playtest after an approved fix: store it
            out["fix_memory"] = None
            made = pending["version"]
            if made == current_version(state) == state["check"].get("layout_version"):
                await asyncio.to_thread(memory.keep, pending, state["check"], out["playtest"])
        return out

    async def propose_fixes(state: PipelineState, config: RunnableConfig) -> PipelineState:
        seen("propose_fixes", state, config)
        write, stop = get_stream_writer(), threading.Event()

        def on_event(event: dict[str, Any]) -> None:
            if stop.is_set():
                raise fix_stage.RoundStopped
            write(event)

        # The round blocks for minutes (model calls, bots): off the event loop. The cards are in
        # the checkpoint before `approve` asks, and each answered call is kept while the round
        # runs, so neither a resume nor a round cut short pays for a call twice.
        real = settings.fix_rounds != "stub"
        pass_no = current_pass(state)
        run_id = config["configurable"]["thread_id"]
        past = (
            await asyncio.to_thread(
                memory.similar,
                run_id=run_id,
                round_no=state["round"],
                layout=current_layout(state),
                check=state["check"],
                playtest=state["playtest"],
            )
            if settings.fix_rounds == "luna" and state["round"] <= MAX_FIX_ROUNDS
            else []  # an extra round's aim is not a normal round's problem: no memory
        )
        found, cost = await _to_the_end(
            fix_stage.propose_round if real else stubs.propose_round,
            run_id,
            state["round"],
            current_layout(state),
            state["check"],
            state["playtest"],
            stubs.retries_of(state.get("approved", []), state["round"], pass_no),
            on_event,
            settings,
            pass_no,
            state["layout_versions"][0]["layout"],  # where the read asked its questions
            *([past] if real else []),
            on_cancel=stop.set,
        )
        found = await asyncio.to_thread(
            lines.with_lines, found, current_layout(state), state["check"], state["playtest"]
        )
        return {"fix_round": found, "cost_usd": cost}

    def approve(state: PipelineState, config: RunnableConfig) -> PipelineState:
        seen("approve", state, config)
        # No KeyError for an old checkpoint; a run paused before this shape resumes with its old
        # question and apply then finds no option, so its answered fix is skipped.
        found = state.get("fix_round") or INTERRUPTED
        answer = interrupt(fix_round_ask(state["round"], found))
        entry = {"round": state["round"], "answer": answer, "pass": current_pass(state)}
        return {"approved": [*state.get("approved", []), entry]}

    def apply(state: PipelineState, config: RunnableConfig) -> PipelineState:
        seen("apply", state, config)
        answer = state["approved"][-1]["answer"]
        extra = state["round"] in EXTRA_ROUNDS  # the normal rounds go on where they were
        out: PipelineState = {"round": state["resume_round"] if extra else state["round"] + 1}
        options = (state.get("fix_round") or INTERRUPTED)["options"]
        chosen = next((o for o in options if o["id"] == answer), None)
        if chosen:  # "skip" or an unknown id changes nothing
            versions = state["layout_versions"]
            new: LayoutVersion = {
                "version": versions[-1]["version"] + 1,
                "stage": "apply",
                "note": chosen["label"],
                "layout": fix_stage.applied(current_layout(state), state["round"], chosen),
                "round": state["round"],
                "option": chosen["id"],
                "cost": chosen["cost"],
                "tested": _tested(chosen),
            }
            out["layout_versions"] = [*versions, new]
            known = (
                None
                if extra
                else memory.begin(
                    run_id=config["configurable"]["thread_id"],
                    pass_no=current_pass(state),
                    round_no=state["round"],
                    first_layout=versions[0]["layout"],
                    layout=current_layout(state),
                    check=state["check"],
                    playtest=state["playtest"],
                    card=chosen,
                    version=new["version"],
                )
            )
            if known:
                out["fix_memory"] = known
        return out

    def ask_suggestions(state: PipelineState, config: RunnableConfig) -> PipelineState:
        seen("ask_suggestions", state, config)
        extra = len(_tries(state)) + 1
        answer = interrupt(suggestions_ask(state["check"]["rules"], extra))
        entry = {"pass": current_pass(state), "extra": extra, "answer": answer}
        out: PipelineState = {"suggestions": [*state.get("suggestions", []), entry]}
        if answer == suggestion.TRY:
            out |= {"resume_round": state["round"], "round": EXTRA_ROUNDS[extra - 1]}
        return out

    async def openings(state: PipelineState, config: RunnableConfig) -> PipelineState:
        seen("openings", state, config)
        progress("openings", progress=0.0)
        found = await _to_the_end(  # the bots block: off the event loop
            fix_stage.openings_round,
            current_layout(state),
            state["check"],
            state["playtest"],
            settings.fix_rounds != "stub",
        )
        found = await asyncio.to_thread(
            lines.with_lines, found, current_layout(state), state["check"], state["playtest"]
        )
        progress("openings", progress=1.0)
        for note in found["notes"]:  # with no card left the step asks nothing: the log says why
            log.info("openings: %s", note)
        return {"openings": found, "openings_pass": current_pass(state)}

    def approve_fence(state: PipelineState, config: RunnableConfig) -> PipelineState:
        seen("approve_fence", state, config)
        return {"fence_answer": interrupt(openings_ask(state["openings"]))}

    def apply_fence(state: PipelineState, config: RunnableConfig) -> PipelineState:
        seen("apply_fence", state, config)
        options = state["openings"]["options"]
        chosen = next(o for o in options if o["id"] == state["fence_answer"])
        versions = state["layout_versions"]
        new: LayoutVersion = {
            "version": versions[-1]["version"] + 1,
            "stage": "apply_fence",
            "note": chosen["label"],
            "layout": fences.applied(current_layout(state), chosen),
            "option": chosen["id"],
            "cost": chosen["cost"],
            "tested": _tested(chosen),
        }
        return {"layout_versions": [*versions, new]}

    async def scene(state: PipelineState, config: RunnableConfig) -> PipelineState:
        seen("scene", state, config)
        version = current_version(state)
        # A folder per version: an earlier scene's files stay valid until this one is recorded.
        subfolder = scene_stage.scene_folder(version)
        folder = files_dir / config["configurable"]["thread_id"] / subfolder
        progress("scene", progress=0.0)
        layout = current_layout(state)
        # Luna's call blocks: off the event loop, and a cancel waits so its spend is booked.
        dressed = await _to_the_end(
            scene_stage.dress_scene,
            config["configurable"]["thread_id"],
            layout,
            settings,
            version,
        )
        built = await scene_stage.build_scene(layout, folder, dressed.props if dressed else None)
        progress("scene", progress=1.0)
        # Check and playtest describe the newest map: the scene follows a stop or the last round.
        left = outcome_of(state["check"], state["playtest"], LAST_ROUND)
        note = None if left.goal_met else left.message
        scene = {**built, "folder": subfolder, "layout_version": version, "note": note}
        scene["dressing"] = dressed.summary() if dressed else None
        return {"scene": scene, "cost_usd": dressed.cost_usd if dressed else 0.0}

    def at_start(state: PipelineState) -> str:
        return "check" if state.get("layout_versions") else "read"  # a drawn map is not read

    def after_read(state: PipelineState) -> str:
        if state.get("read_again"):
            return "read"
        return "read_question" if state.get("read_question") else "check"

    def after_approve(state: PipelineState) -> str:
        answer = state["approved"][-1]["answer"]
        return {RETRY: "propose_fixes", STOP: "scene"}.get(answer, "apply")

    def after_apply(state: PipelineState) -> str:
        answered = state["approved"][-1]["round"]
        if state["layout_versions"][-1].get("round") == answered:
            return "check"  # a fix was applied: rules and bots look at the new map
        if answered in EXTRA_ROUNDS:  # skipped or no card: the map still meets the goal
            return "ask_suggestions" if _asks(state) else "openings"
        return "propose_fixes" if state["round"] <= MAX_FIX_ROUNDS else "openings"

    def after_playtest(state: PipelineState) -> str:
        if state.get("openings_pass") == current_pass(state):
            if state["layout_versions"][-1].get("option") == fences.ALL_ID:
                return "scene"  # every opening fenced at once: the step is done
            return "openings"  # a fence was applied: no fix round starts again
        left = outcome_of(state["check"], state["playtest"], state["round"] - 1)
        if left.next_round:
            return "propose_fixes"
        return "ask_suggestions" if left.goal_met and _asks(state) else "openings"

    def after_ask_suggestions(state: PipelineState) -> str:
        tried = state["suggestions"][-1]["answer"] == suggestion.TRY
        return "propose_fixes" if tried else "openings"

    def after_openings(state: PipelineState) -> str:
        return "approve_fence" if state["openings"]["options"] else "scene"

    def after_approve_fence(state: PipelineState) -> str:
        ids = [o["id"] for o in state["openings"]["options"]]
        return "apply_fence" if state["fence_answer"] in ids else "scene"

    g = StateGraph(PipelineState)
    nodes = (read, read_question, check, playtest, propose_fixes, approve, apply)
    for node in (*nodes, ask_suggestions, openings, approve_fence, apply_fence, scene):
        g.add_node(node.__name__, node)
    g.add_conditional_edges(START, at_start, ["read", "check"])
    g.add_conditional_edges("read", after_read, ["read", "read_question", "check"])
    g.add_edge("read_question", "read")
    g.add_edge("check", "playtest")
    from_playtest = ["openings", "propose_fixes", "ask_suggestions", "scene"]
    g.add_conditional_edges("playtest", after_playtest, from_playtest)
    g.add_edge("propose_fixes", "approve")
    g.add_conditional_edges("approve", after_approve, ["propose_fixes", "scene", "apply"])
    from_apply = ["check", "propose_fixes", "ask_suggestions", "openings"]
    g.add_conditional_edges("apply", after_apply, from_apply)
    g.add_conditional_edges("ask_suggestions", after_ask_suggestions, ["propose_fixes", "openings"])
    g.add_conditional_edges("openings", after_openings, ["approve_fence", "scene"])
    g.add_conditional_edges("approve_fence", after_approve_fence, ["apply_fence", "scene"])
    g.add_edge("apply_fence", "check")
    g.add_edge("scene", END)
    return g.compile(checkpointer=checkpointer)
