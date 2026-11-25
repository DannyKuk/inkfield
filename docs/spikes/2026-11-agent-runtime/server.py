# /// script
# requires-python = ">=3.14"
# dependencies = [
#   "fastapi==0.165.0",
#   "uvicorn==0.54.0",
#   "langgraph==1.2.24",
#   "langgraph-checkpoint-sqlite==3.1.3",
# ]
# ///
"""SPIKE (#3): a LangGraph run that pauses for approval, served by FastAPI with SSE progress.

Graph: playtest (stub, streams progress) -> approve (interrupt, waits for the user) -> apply,
two rounds. State lives in a SQLite checkpointer, so a paused run survives a server restart.
One server worker only (the rule for #6): "running", the event list and the double-answer
guard are in memory.

  uv run server.py --port 8765 --db out/runs.sqlite

  POST /runs                    start a run, returns {"id": ...}
  GET  /runs/{id}               status from the checkpoint: running / waiting (+ question) / done
  GET  /runs/{id}/events        SSE: snapshot first, then live events; stays open while the run
                                waits, so the resumed run's events arrive on the same stream
  POST /runs/{id}/answer        {"interrupt_id": ..., "answer": ...} resumes a waiting run

No model is called. Each node appends "<run> <node> <round>" to `<db>.effects` so the check
script can count how often a node really ran.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, TypedDict

import uvicorn
from fastapi import Depends, FastAPI, HTTPException
from fastapi.sse import EventSourceResponse, ServerSentEvent
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel

DB = Path("out/runs.sqlite")
END_OF_STREAM = {"finished", "error"}


# ----------------------------------------------------------------- graph ----
ROUNDS = 2  # like the fix rounds: every round ends with an approval


class State(TypedDict, total=False):
    layout: str
    round: int
    options: list[str]
    approved: list[str]


def effect(name: str, state: State, config: RunnableConfig) -> None:
    run_id = config["configurable"]["thread_id"]
    with open(f"{DB}.effects", "a") as f:
        f.write(f"{run_id} {name} {state.get('round', 1)}\n")


async def playtest(state: State, config: RunnableConfig) -> State:
    """The expensive stage (bots). Its own node, so a resume never repeats it."""
    effect("playtest", state, config)
    write = get_stream_writer()
    for i in range(1, 4):
        await asyncio.sleep(0.3)
        write({"stage": "playtest", "progress": i / 3})
    r = state.get("round", 1)
    return {"round": r, "options": [f"round {r}: move spawn B 4 m", f"round {r}: move X", "skip"]}


def approve(state: State, config: RunnableConfig) -> State:
    """Pauses for the user. Everything above `interrupt()` runs again on resume."""
    effect("approve", state, config)
    answer = interrupt(
        {
            "round": state["round"],
            "question": "Which fix do you approve?",
            "options": state["options"],
        }
    )
    return {"approved": [*state.get("approved", []), answer]}


def apply(state: State, config: RunnableConfig) -> State:
    effect("apply", state, config)
    return {"round": state["round"] + 1}


def next_round(state: State) -> str:
    return "playtest" if state["round"] <= ROUNDS else END


def build(checkpointer: AsyncSqliteSaver):
    g = StateGraph(State)
    g.add_node("playtest", playtest)
    g.add_node("approve", approve)
    g.add_node("apply", apply)
    g.add_edge(START, "playtest")
    g.add_edge("playtest", "approve")
    g.add_edge("approve", "apply")
    g.add_conditional_edges("apply", next_round, ["playtest", END])
    return g.compile(checkpointer=checkpointer)


# ------------------------------------------------------------- run buses ----
class Bus:
    """In-memory event list of one run in this process, reused when the run resumes. Gone after
    a restart: the checkpoint is the truth, the bus only carries live progress."""

    def __init__(self) -> None:
        self.events: list[tuple[str, Any]] = []
        self.changed = asyncio.Condition()
        self.task: asyncio.Task | None = None

    async def publish(self, event: str, data: Any) -> None:
        async with self.changed:
            self.events.append((event, data))
            self.changed.notify_all()

    @property
    def running(self) -> bool:
        return self.task is not None and not self.task.done()


buses: dict[str, Bus] = {}
graph = None  # compiled in the lifespan


def config(run_id: str) -> dict:
    return {"configurable": {"thread_id": run_id}}


async def drive(run_id: str, bus: Bus, graph_input: Any) -> None:
    """Runs the graph in a background task, so a closed SSE connection never stops the run."""
    try:
        async for part in graph.astream(
            graph_input,
            config(run_id),
            stream_mode=["updates", "custom"],
            durability="sync",  # checkpoint written before the next step starts: SIGKILL-safe
            version="v2",
        ):
            if part["type"] == "custom":
                await bus.publish("progress", part["data"])
            elif part["type"] == "updates":
                for node in part["data"]:
                    if node != "__interrupt__":
                        await bus.publish("stage_finished", {"stage": node})
        status = await status_of(run_id, from_checkpoint_only=True)  # this task is still "running"
        await bus.publish("question" if status["status"] == "waiting" else "finished", status)
    except Exception as error:  # the spike reports any failure as an event
        await bus.publish("error", {"message": f"{type(error).__name__}: {error}"})


def bus_of(run_id: str) -> Bus:
    return buses.setdefault(run_id, Bus())


def start(run_id: str, graph_input: Any) -> None:
    bus = bus_of(run_id)
    bus.task = asyncio.create_task(drive(run_id, bus, graph_input))


async def status_of(run_id: str, from_checkpoint_only: bool = False) -> dict:
    """Rebuilt from the checkpoint every time: this is what makes a restart harmless."""
    snap = await graph.aget_state(config(run_id))
    bus = buses.get(run_id)
    if bus and bus.running and not from_checkpoint_only:
        status = "running"
    elif snap.interrupts:
        status = "waiting"
    elif snap.next:
        status = "stalled"  # crashed inside a node; resume with astream(None, ...)
    else:
        status = "done"
    out = {"id": run_id, "status": status, "next": list(snap.next), "values": snap.values}
    if status == "waiting":
        pending = snap.interrupts[0]
        out["question"] = {"interrupt_id": pending.id, **pending.value}
    return out


async def existing_run(run_id: str) -> str:
    snap = await graph.aget_state(config(run_id))
    if not snap.values and run_id not in buses:
        raise HTTPException(404, "no such run")
    return run_id


# ------------------------------------------------------------------- api ----
@asynccontextmanager
async def lifespan(app: FastAPI):
    global graph
    DB.parent.mkdir(parents=True, exist_ok=True)
    async with AsyncSqliteSaver.from_conn_string(str(DB)) as saver:
        graph = build(saver)
        yield
        for bus in buses.values():
            if bus.task:
                bus.task.cancel()


app = FastAPI(lifespan=lifespan)


class Answer(BaseModel):
    interrupt_id: str
    answer: str


@app.get("/health")
async def health() -> dict:
    return {"ok": True, "pid": os.getpid()}


@app.post("/runs")
async def create_run() -> dict:
    run_id = uuid.uuid4().hex[:12]
    start(run_id, {"layout": "paper-sketch"})
    return {"id": run_id}


@app.get("/runs/{run_id}")
async def get_run(run_id: str = Depends(existing_run)) -> dict:
    return await status_of(run_id)


@app.post("/runs/{run_id}/answer", status_code=202)
async def answer(body: Answer, run_id: str = Depends(existing_run)) -> dict:
    status = await status_of(run_id)
    if status["status"] != "waiting":
        raise HTTPException(409, f"run is {status['status']}, not waiting for an answer")
    if status["question"]["interrupt_id"] != body.interrupt_id:
        raise HTTPException(409, "answer is for a question that is no longer pending")
    if bus_of(run_id).running:  # no await since this check: a double click can't resume twice
        raise HTTPException(409, "run is already resuming")
    start(run_id, Command(resume=body.answer))
    return {"id": run_id, "status": "running"}


@app.get("/runs/{run_id}/events", response_class=EventSourceResponse)
async def events(run_id: str = Depends(existing_run)):
    bus = bus_of(run_id)  # after a restart: a fresh, empty bus
    cursor = len(bus.events)  # taken before the snapshot: no event is lost
    snap = await status_of(run_id)
    yield ServerSentEvent(event="snapshot", data=snap)
    if snap["status"] in ("done", "stalled"):
        return
    while True:
        async with bus.changed:
            await bus.changed.wait_for(lambda c=cursor: len(bus.events) > c)
            new = bus.events[cursor:]
            cursor = len(bus.events)
        for event, data in new:
            yield ServerSentEvent(event=event, data=data)
            if event in END_OF_STREAM:
                return


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--db", type=Path, default=DB)
    args = parser.parse_args()
    DB = args.db
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
