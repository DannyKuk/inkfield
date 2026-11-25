# Agent runtime: LangGraph interrupts, SQLite checkpoints, FastAPI SSE

**Decision (2026-11-25, spike #3):** the pipeline is a LangGraph graph with an `AsyncSqliteSaver` checkpointer; the approval is an `interrupt()`; FastAPI runs each run in a background task, streams progress with its own SSE support, and resumes with `POST /runs/{id}/answer`. A paused run survives a server crash. Scripts and output: [`../spikes/2026-11-agent-runtime/`](../spikes/2026-11-agent-runtime/).

## What the spike showed

Stub graph `playtest → approve (interrupt) → apply`, no model. `check_runtime.py` starts the server as a real process, kills it with SIGKILL during the pause, starts a new one on the same SQLite file and answers. **All 18 checks pass** ([output](../spikes/2026-11-agent-runtime/results/runtime-check.txt)):

```
SSE:  snapshot(running) -> progress(0.33) -> progress(0.67) -> progress(1.00) -> stage_finished(playtest) -> question(waiting)
SIGKILL pid 63418, new pid 63424:  GET /runs/{id} -> {"status": "waiting", "next": ["approve"]}, same question and interrupt id
SSE (one stream across the answer):  snapshot(waiting) -> stage_finished(approve) -> stage_finished(apply) -> finished(done)
second answer 409 · stale interrupt id 409 · two answers at once [202, 409] · unknown run 404
client hung up after 2 events: the run still reached the question
nodes run: playtest 1 per run, approve 2 per run, apply 1 per run
```

## The pattern #6 uses

1. **One checkpointer** (`AsyncSqliteSaver.from_conn_string`) opened in the FastAPI lifespan; the graph is compiled once there. Run id = LangGraph `thread_id`.
2. **The graph runs in a background `asyncio` task** per run (`graph.astream(..., stream_mode=["updates", "custom"], version="v2", durability="sync")`), never inside the SSE handler. Nodes report progress with `get_stream_writer()`.
3. **Status always comes from the checkpoint** (`graph.aget_state`): pending interrupt → `waiting` (with the question and its interrupt id); `next` set but no task → `stalled` (crashed inside a node); nothing next → `done`. The in-memory event list only carries live progress; after a restart it is simply empty.
4. **SSE with FastAPI's own `fastapi.sse.EventSourceResponse`** (FastAPI 0.165, already in `backend/uv.lock`; no `sse-starlette`). The first event is a snapshot of the status, then live events. The stream stays open while the run waits, so the UI keeps one `EventSource` and sees the resumed run on it.
5. **`POST /runs/{id}/answer` takes `{interrupt_id, answer}`** and resumes with `Command(resume=answer)`. 409 unless the run is waiting on that interrupt id and no task is running for it (checked with no `await` in between, so a double click resumes once).

## What to avoid

- **Code before `interrupt()` runs again on resume** (the node restarts from the top: `approve` ran twice per run). Expensive or paid work (bots, Luna) goes in its own node *before* the approval node; the approval node only asks.
- **Run status in memory:** it is gone after a restart; read it from the checkpoint.
- Precautions, not measured here: don't drive the graph from the SSE handler (closing the tab would cancel the request and with it the run; measured only the other way round: with a background task the run goes on); use `durability="sync"` rather than the default `"async"`, which writes checkpoints in the background, so a hard kill could lose the last one (`"sync"` cost nothing noticeable here).

**Not tested** (for #6 to decide): a crash *inside* a node (`stalled`; `astream(None, config)` re-runs that node, so it needs to be safe to repeat or #6 marks the run failed); replaying missed events after a reconnect (`Last-Event-ID`; the snapshot on connect covers what the UI needs); two interrupts pending at once (parallel nodes would need `Command(resume={interrupt_id: value})`).

## Luna through LangChain

*Pending the user's OK for the live run* (`luna_check.py --live`, at most 5 calls). The script already passes against a local fake OpenRouter (`--stub`): chat completions API, strict `json_schema` response format, strict tool schema, OpenRouter usage with cost, recordings written; also when the API rejects tools plus schema together (it falls back to tools only) and when the model skips the tool. The model is checked to be `openai/gpt-6-luna` before any live call.

## Recorded answers for replay (#5, #41)

`backend/tests/fixtures/recorded/luna/NN-<label>.json`, one file per call: `model`, `prompts` (name, version, `content_hash` of each prompt file used), `key` (`<hash>+<hash>@<model>`), `seconds`, `usage` (tokens, cost), `parsed` (the validated answer) and `http` (request body and response body, no headers, so no key). #41 can replay at the HTTP layer from `http` or at the model layer from `parsed`.

Versions: langgraph 1.2.24, langgraph-checkpoint-sqlite 3.1.3, langchain-openai 1.8.5, langchain-core 1.8.4, fastapi 0.165.0.
