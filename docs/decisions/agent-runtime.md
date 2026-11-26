# Agent runtime: LangGraph interrupts, SQLite checkpoints, FastAPI SSE

**Decision (2026-11-25, spike #3):** the pipeline is a LangGraph graph with an `AsyncSqliteSaver` checkpointer; each approval is an `interrupt()`; FastAPI runs each run in a background task, streams progress over SSE and resumes with `POST /runs/{id}/answer`. Luna is called through LangChain's `ChatOpenAI` with OpenRouter's base URL. Measured: two approval rounds, the server killed (SIGKILL) in each pause, resumed over HTTP, 24/24 checks; Luna gave 2 of 2 valid strict structured answers and called the tool, for $0.0059. Evidence: [spike](../spikes/2026-11-agent-runtime/README.md).

**The pattern #6 uses**
1. One checkpointer opened in the FastAPI lifespan, graph compiled once; run id = `thread_id`.
2. The graph runs in a background `asyncio` task (`astream(..., stream_mode=["updates", "custom", "tasks"], version="v2", durability="sync")`), never inside the SSE handler; nodes report progress with `get_stream_writer()`.
3. Status always comes from the checkpoint (`aget_state`): pending interrupt → `waiting` (question + interrupt id), `next` set but no task → `stalled`, else `done`.
4. SSE with FastAPI's own `fastapi.sse.EventSourceResponse` (FastAPI 0.165, already locked): the stored events after `Last-Event-ID` first, then live ones (built in #46); the stream stays open while the run waits.
5. `POST /runs/{id}/answer` takes `{interrupt_id, answer}` and resumes with `Command(resume=answer)`; 409 unless the run waits on that id.

**What to avoid**
- Code above `interrupt()` runs again on resume. Bots and Luna go in their own node before the approval node.
- **Rule for #6: one server worker** (the user's decision: a local single-user app). `running`, the event list and the double-answer guard live in memory; a second worker would see `waiting` and resume again (`apply` twice). Several workers would need status and interrupt id written back at every interrupt, stale claims repaired at startup (or a lease), and events shared across workers: not planned.
- Not measured, taken as precautions: driving the graph from the SSE handler (a closed tab would cancel the run), and the default `durability="async"` (a hard kill could lose the last checkpoint).
- Open-ended tool loops: Luna kept calling the tool, no answer within 3 calls (the prompt demanded passing a rule that never passed). #15 caps the tool rounds, asks for the best fix, not "only passing" ones, and **first tests** whether a last call with `tool_choice="none"` and the schema returns a valid answer: never seen live.

**Not tested:** a crash inside a node (`stalled`; `astream(None, config)` re-runs the node); two interrupts pending at the same time (parallel nodes).

**Recorded answers (#5, #41):** `backend/tests/fixtures/recorded/luna/NN-<label>.json`. `key` = SHA-256 (16 hex) of the whole request body as canonical JSON (sorted keys, no spaces; tool call ids renumbered `call_1…` within the body), so filled-in values and earlier turns count. A prompt's `content_hash` ([prompts](prompts.md)) covers only the template: stored, not the key. The recorder (`scrub_ids`) drops account-linked ids (generation and reasoning ids, encrypted reasoning). #41 keeps both rules.

**The graph and the run store (#44)** (`backend/app/agent/`)
- Graph: `read → check → playtest → fair? → scene`, else `propose_fixes → approve (interrupt) → apply → check → …`, at most 4 fix rounds. Every stage except `scene` is a stub in `stubs.py` that returns data from `backend/tests/fixtures/` (the app reads the test fixtures until the real stages replace the stubs). The stub playtest is fair in round 3, so a full run asks two questions.
- State is plain JSON. A layout is a dict; each change appends to `layout_versions` (`{version, stage, note, layout}`), version 1 is what was read and never changes. `"skip"` is a valid answer and adds no version. `cost_usd` adds up across nodes.
- Storage: two SQLite files in `settings.runs_dir` (`<data_dir>/runs/`, outside the repo): `checkpoints.sqlite` (LangGraph) and `runs.sqlite` (the `runs` table). Two files so the saver and the table never contend for one lock.
- `runs` row: `id, created, updated, status, stage, layout_versions, cost_usd, error`. It is a mirror for listings; `layout_versions` is the **count** (the layouts are in the checkpoint). The checkpoint stays the truth: `PipelineRunner.view()` rebuilds the status from it and rewrites the row; `reconcile()` does that for all open rows at startup.
- Status values: `queued` (row, graph not started), `running` (a driver in this process), `waiting` (approval question), `done`, `stalled` (stopped between stages without a question, e.g. a hard kill: continue with input `None`), `failed` (a node raised; `error` holds the reason, continue the same way).
- `PipelineRunner` is plain async Python for #45/#46 to wrap: `create()`, `events()` (async iterator of JSON-able `(event, data)`: `stage_started`, `progress`, `stage_finished`, then `question` or `finished`, or `error`; each is also stored in `run_events`, see [api](api.md)), `run()`, `answer(run_id, interrupt_id, answer)` (`RunConflict` unless the run waits on that id), `view()`, `state()`. One process only: the "already running" guard is in memory.
- Node rule: `approve` only asks and records, because code above `interrupt()` runs again on resume; bots and models get their own node before it. Nodes report progress with `get_stream_writer()` and never touch the run store.
- Test: `backend/tests/test_pipeline.py` closes the saver in every pause and resumes with a newly compiled graph on the same files.
- Guards (review of #44): `events()` checks its input against the run's true state under the single-driver guard, before anything runs: a start dict only for a run with no checkpoint, a `Command` only while the run waits on the question it names, `None` only for a `stalled` or `failed` run. Otherwise `RunConflict`, state untouched. The answer `Command` is `Command(resume={interrupt_id: answer})` (`resume_input()` builds it), so a late or double request for an old question is refused, never taken as the next answer. An answer outside the question's option ids and `"skip"` raises `InvalidAnswer` (a `ValueError`) and uses up no round.
- Stub data for check, playtest and fix options lives in `backend/tests/fixtures/pipeline/*.json`.

**The scene stage (#73)** (`backend/app/agent/scene_stage.py`)
- The `scene` node builds the newest layout version with the scene module: theme = the layout's `theme`, else `industrial`; an unknown theme fails the run before Blender starts (the message lists the themes). One Blender run writes the `.glb` and the preview PNG.
- Files: `<data_dir>/runs/files/<run id>/scene.glb` and `scene.png` (`Settings.run_files_dir`). `state["scene"]` is `{"theme", "glb", "preview"}`, the two as file names inside that folder, so the checkpoint holds no absolute path. There is no download route yet (export is #18).
- The node is async and runs the build in a worker thread, so the event loop (and the SSE streams) stay free for the few seconds Blender takes. Events: `stage_started`, `progress` 0 then 1, `stage_finished`. A missing or failing Blender fails the run (`error` event with stage `scene`); nothing falls back to a stub.
- Tests: the `fake_blender` autouse fixture in `conftest.py` replaces the Blender call with placeholder files, so every run to the end works without Blender (CI has none). Only a test marked `blender` gets the real one, and it skips when Blender is not found.
