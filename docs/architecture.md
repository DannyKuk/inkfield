# Architecture and agent patterns

Short form. The flow and the fix rounds are in [`design.md`](design.md) (sections 2 to 4); this page says which code does what and where each agent pattern lives. Paths are from the repo root.

The pipeline is one LangGraph graph, not a free agent. Code does everything it can check; a model is asked only where code can't, through a fixed answer shape, and the user approves every change to their map.

## Components and data flow

```mermaid
flowchart TB
  UI[Next.js app<br/>frontend/src] <-->|REST + SSE| API[FastAPI<br/>backend/app/api]
  API --> RUN[Run manager<br/>agent/runs.py]
  RUN --> G[LangGraph graph<br/>agent/graph.py]
  G <--> CP[(Checkpoints + runs + calls<br/>SQLite)]
  G --> RD[read: reader/]
  RD -.->|letters, block or room| J[Jev<br/>llm/decision.py]
  G --> CK[check: rules/]
  G --> PT[playtest: bots/<br/>worker process]
  G --> FX[propose_fixes: fixes/]
  FX <-->|tool calls| L[Luna<br/>llm/factory.py]
  FX --> PT
  FX <-.-> M[(Fix memory<br/>ChromaDB)]
  G --> SC[scene: scene/<br/>Blender subprocess]
  SC <-.->|props via tool calls| L
```

A run goes `read → check → playtest`. If the goal is missed it runs up to four fix rounds (`propose_fixes → approve → apply → check → playtest`), then an openings step for open gaps, then `scene`. `approve` and the other pauses are graph interrupts: the run waits there until the user answers. The wiring is in `backend/app/agent/graph.py`.

By default the app runs with stub fix cards and no props (`FIX_ROUNDS=stub`, `SCENE_DRESSING=off`); `FIX_ROUNDS=luna` and `SCENE_DRESSING=luna` switch on the model-backed parts in `backend/app/settings.py`.

## Agent patterns

| Pattern | Where it lives | Why (decision) |
|---|---|---|
| Workflow with checkpoints: fixed stages, state saved after each step, a killed server resumes | `backend/app/agent/graph.py` (`StateGraph`), `agent/runs.py` (`AsyncSqliteSaver`, `checkpoints.sqlite`) | [agent-runtime](decisions/agent-runtime.md) |
| Pause for approval: `interrupt()` in `approve`, `read_question` and `approve_fence`; resumed by `Command(resume=...)` from `POST /runs/{id}/answer`; progress over SSE | `agent/graph.py`, `agent/runs.py`, `api/runs.py`, `api/events.py` | [agent-runtime](decisions/agent-runtime.md) |
| Tool calls: Luna calls read-only check tools (rule check, line of sight, walking distance) before proposing | `fixes/tools.py` (tools), `fixes/propose.py` (the call loop), `llm/factory.py` (`bind_tools`) | [fix-rounds](decisions/fix-rounds.md) |
| Tool calls for scene dressing: Luna places props through the prop tools; code keeps only those that stand where nobody walks, sees through or takes cover, and tops up the rest | `scene/dressing.py`, `scene/props.py`, `scene/placement.py`, `scene/top_up.py`, `agent/dressing_memo.py` | [scene-dressing](decisions/scene-dressing.md) |
| Propose → validate → bot test loop (evaluator–optimizer): up to two Luna calls per round, the second sees the first one's measured results; code checks bounds, clearances and reachability, makes variants, bots play every option and the best are re-tested on fresh seeds with sides swapped | `fixes/round.py` (the round), `fixes/propose.py`, `fixes/validate.py`, `fixes/variants.py`, `fixes/rank.py`, `agent/fix_stage.py` | [fix-rounds](decisions/fix-rounds.md) |
| Staged escalation: spawns, then X, obstacles, structure; each kind of change has a cost | `fixes/actions.py` (allowed actions per round), `fixes/cost.py`, `config/fix_rounds.toml` | [fix-rounds](decisions/fix-rounds.md) |
| Memory: approved fixes are stored and the best matching ones from other runs are shown in the next prompt; code picks, the embedding only breaks ties | `memory/` (`service.py`, `store.py`, `lookup.py`, `embedder.py`), called from `agent/graph.py` and `agent/runs.py`; `fixes/answer.py` puts the matches into the prompt | [fix-memory](decisions/fix-memory.md) |
| Decision model and routing by task: Jev answers small typed questions (letter A, B, X or other; block or room), and a failed or refused answer asks the user; rules, bots and geometry stay in code | `llm/decision.py` (client), `reader/markers.py`, `reader/shapes.py`, `agent/read_stage.py` | [models](decisions/models.md), [decision-model-client](decisions/decision-model-client.md), [sketch-reading](decisions/sketch-reading.md) |
| Structured output: Luna's fix answer follows a strict JSON schema per round, then code checks every field before use | `fixes/propose.py` (`response_format`), `fixes/answer.py` (`answer_schema`, `check_answer`) | [fix-rounds](decisions/fix-rounds.md) |
| Prompts as Markdown files with a version, loaded by one loader; a test fails on prompt text in code | `prompts/*.md`, `backend/app/prompts.py` | [prompts](decisions/prompts.md) |
| Record and replay: every model call can be recorded and replayed; tests, CI and the landing replay never call a model | `llm/recording.py`, `llm/factory.py`, `backend/tests/fixtures/recorded/` | [models](decisions/models.md) |
| Cost tracking and a run budget: a row per call, calls refused past the cap | `llm/cost.py` (ledger, cap), `llm/usage.py`, `config/model_prices.toml` | [models](decisions/models.md) |
| Tracing: opt-in LangSmith traces with a scrubber for images, keys and paths | `llm/tracing.py` | [observability](decisions/observability.md) |
| Checks by code: map rules as a registry, one module per rule, thresholds in one file | `rules/` (`rule_*.py`), `config/rules.toml` | [rules](decisions/rules.md), [rules-geometry](decisions/rules-geometry.md) |
| Evals: planted-imbalance maps, random-fix baseline, replayed results in one log | `backend/app/evals/`, `backend/tests/eval_*.py`, `fixes/random_proposer.py` | [evals](decisions/evals.md), [eval-random-fix](decisions/eval-random-fix.md) |

## Where the rest lives

- **Sketch reader:** `backend/app/reader/` (OpenCV: ink, contours, segments, shapes, letters). [Decision](decisions/sketch-reading.md).
- **Bots:** `backend/app/bots/` (seeded rounds, sides swapped; the playtest stage runs them in a child process, `agent/playtest_worker.py`). [Decision](decisions/bots.md).
- **Scene:** `backend/app/scene/` (pure generator functions, one Blender subprocess per theme in `scene/runner.py`). [Decision](decisions/scene.md).
- **Layout contract:** `backend/app/layout.py`, [design section 5](design.md#5-layout-contract).
- **Frontend:** `frontend/src/` (editor, approval cards, three.js viewer in `components/three-viewer.tsx`).
