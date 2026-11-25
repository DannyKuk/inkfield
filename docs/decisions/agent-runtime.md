# Agent runtime: LangGraph interrupts, SQLite checkpoints, FastAPI SSE

**Decision (2026-11-25, spike #3):** the pipeline is a LangGraph graph with an `AsyncSqliteSaver` checkpointer; each approval is an `interrupt()`; FastAPI runs each run in a background task, streams progress over SSE and resumes with `POST /runs/{id}/answer`. Luna is called through LangChain's `ChatOpenAI` with OpenRouter's base URL. Measured: two approval rounds, the server killed (SIGKILL) in each pause, resumed over HTTP, 24/24 checks; Luna gave 2 of 2 valid strict structured answers and called the tool, for $0.0059. Evidence: [spike](../spikes/2026-11-agent-runtime/README.md).

**The pattern #6 uses**
1. One checkpointer opened in the FastAPI lifespan, graph compiled once; run id = `thread_id`.
2. The graph runs in a background `asyncio` task (`astream(..., stream_mode=["updates", "custom"], version="v2", durability="sync")`), never inside the SSE handler; nodes report progress with `get_stream_writer()`.
3. Status always comes from the checkpoint (`aget_state`): pending interrupt → `waiting` (question + interrupt id), `next` set but no task → `stalled`, else `done`.
4. SSE with FastAPI's own `fastapi.sse.EventSourceResponse` (FastAPI 0.165, already locked): a snapshot first, then live events; the stream stays open while the run waits.
5. `POST /runs/{id}/answer` takes `{interrupt_id, answer}` and resumes with `Command(resume=answer)`; 409 unless the run waits on that id.

**What to avoid**
- Code above `interrupt()` runs again on resume. Bots and Luna go in their own node before the approval node.
- **The spike works in one server process only:** `running`, the event list and the double-answer guard live in memory, so with several workers a second one would see `waiting` and resume again (`apply` twice). #6: keep one worker, or guard in the database (a conditional update on the run row, `UPDATE runs SET status='running' WHERE id=? AND status='waiting' AND interrupt_id=?`, resume only if one row changed).
- Not measured, taken as precautions: driving the graph from the SSE handler (a closed tab would cancel the run), and the default `durability="async"` (a hard kill could lose the last checkpoint).
- Open-ended tool loops: Luna kept calling the tool, no answer within 3 calls (the prompt demanded passing a rule that never passed). #15 caps the tool rounds, asks for the best fix, not "only passing" ones, and **first tests** whether a last call with `tool_choice="none"` and the schema returns a valid answer: never seen live.

**Not tested:** a crash inside a node (`stalled`; `astream(None, config)` re-runs the node); replaying missed SSE events on reconnect (`Last-Event-ID`); two interrupts pending at the same time (parallel nodes).

**Recorded answers (#5, #41):** `backend/tests/fixtures/recorded/luna/NN-<label>.json`. `key` = SHA-256 (16 hex) of the whole request body as canonical JSON (sorted keys, no spaces; tool call ids renumbered `call_1…` within the body), so filled-in values and earlier turns count. A prompt's `content_hash` ([prompts](prompts.md)) covers only the template: stored, not the key. The recorder (`scrub_ids`) drops account-linked ids (generation and reasoning ids, encrypted reasoning). #41 keeps both rules.
