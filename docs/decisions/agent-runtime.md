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

`ChatOpenAI(base_url=OpenRouter, max_retries=0, use_responses_api=False, extra_body={"usage": {"include": True}})` with `openai/gpt-6-luna`. Live run on 25 Nov, **5 calls, $0.0059 in total** ([output](../spikes/2026-11-agent-runtime/results/luna-live-run.txt)). Small sample: 2 structured calls, 1 tool turn.

| Call | What | Result | Time | Tokens in / out (reasoning) | Cost |
|---|---|---|---|---|---|
| 1 | Fix proposal, paper sample (`with_structured_output(FixProposal, method="json_schema", strict=True)`) | valid, 3 fixes, rule ids on each, only allowed changes (move A, move X) | 49.9 s | 1710 / 6522 (6153) | $0.0035 |
| 2–4 | Tool turn: `bind_tools([check_rules], strict=True, response_format=FixProposal)` | accepted together (no 400); 3 parallel tool calls per call, 9 in all, sensible candidates; **no final answer within the 3-call limit** | 7.4 / 4.6 / 5.1 s | 1831–2755 / 588–887 | $0.0014 |
| 5 | Fix proposal, digital sample | valid, 3 fixes (small X moves toward A, rule 11) | 15.5 s | 1602 / 1680 (1388) | $0.0010 |

- **Structured output works:** both answers parsed on the first try against the strict schema (enums, nullable fields, exactly 3 fixes). Together with the earlier spike's strict-schema runs through raw HTTP, that is enough to build on; #15's evals give the real rate.
- **Tool calling works, the loop needs an exit.** Luna tested candidates before answering, as asked. It kept testing because the prompt said "only propose fixes the tool says pass rules 1, 2 and 5", and the simplified rule 5 (X not visible from a spawn, straight lines) never passed. For #15: cap the tool rounds and make the last allowed call answer-only (`tool_choice="none"`, schema kept); ask for the best passing fix, never "only passing" ones; tell the model how many checks it has.
- Reasoning tokens are most of the output and vary a lot (6153 vs 1388 for similar requests): budget by cost per call, not by a fixed token count. Calls take 5–50 s, so the UI needs the live progress the runtime above gives.
- OpenRouter returns the dollar cost in `usage.cost` when asked (`usage: {include: true}`); the response also carries `reasoning_details` with encrypted reasoning (up to 100 KB per call), which the recordings drop.

## Recorded answers for replay (#5, #41)

`backend/tests/fixtures/recorded/luna/NN-<label>.json`, one file per call: `model`, `prompts` (name, version, `content_hash` of each prompt file used), `key` (`<hash>+<hash>@<model>`), `seconds`, `usage` (tokens, cost), `parsed` (the validated answer) and `http` (request body and response body, no headers, so no key). The repo is public, so the recorder strips account-linked ids (`scrub_ids` in `luna_check.py`): OpenRouter's generation id (`gen-…`), reasoning ids and encrypted reasoning are dropped, tool call ids become `call_1`, `call_2`, … (one map per run, so requests still point at the earlier tool calls). #41 should do the same in the real recorder. #41 can replay at the HTTP layer from `http` or at the model layer from `parsed`.

Versions: langgraph 1.2.24, langgraph-checkpoint-sqlite 3.1.3, langchain-openai 1.8.5, langchain-core 1.8.4, fastapi 0.165.0.
