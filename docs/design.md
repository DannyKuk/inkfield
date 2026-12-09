# Design

Short form. The *why* behind each choice is in [`decisions/`](decisions/), the evidence in [`spikes/`](spikes/), the order of work in [`plan.md`](plan.md), the screens and wireframes in [`ui.md`](ui.md).

## 1. Problem and users

**Situation:** people who are *not* level designers (hobbyists, modders, game-design students) sketch shooter-map ideas on paper.
**Complication:** turning a sketch into something playable takes hours in an editor, and the traps only show up when people play: spawns that see each other, an objective closer to one team, "equal distance" that still isn't fair.
**Resolution:** photograph or draw the map → it is readable 3D a minute later → bots playtest it → an agent proposes the *smallest* changes that make it fair, in rounds, and the user approves each one → themed 3D scene, exported as `.glb`.

Non-gamer version of the pitch: *an architect's sketch turned into a 3D model plus a stress test.*

## 2. Flow

```mermaid
flowchart LR
  A[Photo or<br/>browser drawing] --> B[Read<br/>code + Jev]
  B --> C[Rule checks<br/>code, ms]
  C --> D[Playtest<br/>bots, 8,000 rounds]
  D --> E{Fair and<br/>rules met?}
  E -- no --> F[Fix rounds<br/>spawns → X → obstacles → structure]
  F -->|user approves| C
  E -- yes --> S{Rule 8 open?<br/>user may try<br/>an extra round}
  S -- try --> F
  S -- no --> G[Scene<br/>Blender generators, theme]
  G --> H[Themed 3D, walk, export .glb]
  B -.-> I[Ink 3D model<br/>browser, from the layout]
```

The 3D view shows the map from the moment Read finishes: an ink drawing made in the browser from the layout. The themed scenes (Industrial, Desert) come from the Blender scene stage at the end ([why](decisions/scene.md#the-ink-model-472)).

| Stage | Who does it | Output |
|---|---|---|
| Read | Code: ink mask, contours, straight segments, closed shapes. Jev: is this cutout A, B, X or other; solid block or room. Count check: exactly one A, B, X, else ask the user | Layout (section 5) |
| Check | Code: the map rules (section 6) | Rule results with ids |
| Playtest | Code: bot simulation, sides swapped, fixed seeds | Win rates with CI, kills near X, kill zones, first contact |
| Fix rounds | Luna proposes, code validates and makes variants, bots test, the user approves (section 4) | A changed layout with its change cost |
| Scene | Generator functions in headless Blender (the tools); theme chosen by the user | `.glb`, preview render |

## 3. Architecture

```mermaid
flowchart TB
  UI[Next.js app<br/>upload, editor, stage timeline, approval cards, 3D viewer] <-->|REST + SSE progress| API[FastAPI]
  API --> G[LangGraph workflow<br/>checkpointed, pauses for approval]
  G --> R[sketch reader<br/>OpenCV]
  G --> RU[rules engine]
  G --> S[bot simulation<br/>numpy, multiprocessing]
  G --> BL[Blender runner<br/>generator tools → .glb]
  G --> L[LLM: GPT-6 Luna<br/>LangChain → OpenRouter]
  G --> J[Decision model: Jev 1.14<br/>OpenRouter Decisions API]
  API --> DB[(SQLite runs + files)]
```

- **Backend:** Python, FastAPI, LangGraph/LangChain, OpenCV, numpy, Blender 5.x headless as a subprocess.
- **Frontend:** Next.js + TypeScript + Tailwind + shadcn/ui; 3D with three.js through react-three-fiber + drei.
- **Blender** is installed locally (documented in [setup](setup.md)), or runs headless in the backend image with `docker compose up` ([docker](decisions/docker.md)).
- **Prompts** are Markdown files in `prompts/`, never strings in code ([decision](decisions/prompts.md)).
- **Providers** are config, not code: OpenRouter (default), Anthropic API, `claude -p` (local development only, the user's own subscription), LM Studio.
- **Recorded mode:** every model call can be recorded and replayed. Tests, CI and the landing page replay use recordings; nothing there calls a model.

## 4. Agent design

Not one free agent but a **workflow with agentic loops inside**, because every result must be checkable and the user's drawing must stay theirs.

Where each pattern lives in the code: [`architecture.md`](architecture.md).

| Pattern | Where | Why |
|---|---|---|
| Workflow (LangGraph `StateGraph`, fixed stages, checkpoints) | the whole pipeline | predictable, resumable, every stage visible in the UI |
| Evaluator–optimizer loop | each fix round: Luna proposes → bots measure → Luna sees the numbers → proposes again | the feedback loop is what made the cheap model work (both spike successes came in round 2) |
| Human in the loop (graph interrupt) | end of every fix round, block-vs-room and letter questions | nothing the user drew changes without approval |
| Tool use (function calling) | fix round: Luna may call read-only check tools (rule check, line of sight, walking distance) before proposing; scene dressing: Luna places props by calling the Blender generator tools, outside the gameplay footprint | the model checks its own ideas and chooses; code builds and measures |
| Routing by task | LLM for reasoning, decision model for perception and gating, code for everything checkable | measured: Jev is good at perception (letters 26/28 + count check, block vs room 8/8) and bad at spatial cause and effect (ranking fixes: Spearman −0.53) |

**Fix rounds**, cheapest kind of change first; the agent only escalates when the goal is still missed and says why:

| Round | Allowed changes | Change cost |
|---|---|---|
| 1 Spawns | move a spawn (minimum spawn distance holds) | 1 + distance cost |
| 2 Objective | move X | 2 + distance cost |
| 3 Obstacles | shrink, move, resize, change height or add cover | 3–4 |
| 4 Structure | add, shorten or remove walls, open a gap | 5–6 |
| Extra (at most 2, asked) | rounds 3 and 4's changes together, aimed at rule 8 once the goal is met | 3–6 |

Each round: Luna proposes 3 fixes → code validates them (bounds, clearances, reachability) and makes small variants → bots test → the best are re-tested on fresh seeds with sides swapped → the user sees 1–3 options with numbers, change cost and a one-line reason, and approves one or skips. The distance part of the cost is tuned so moves stay small (the spike moved B 18 m on an 80 m map: too cheap). When the goal is met but rule 8 (sight lines) still fails, the user is asked whether to try an extra round for it; No builds the scene as before. An extra round keeps a card only if it keeps the goal, clearly fair, and fixes rule 8 or makes it clearly better ([rule](decisions/suggestion-round.md)).

## 5. Layout contract

Every module reads and writes the same layout. Units are **metres**, origin top-left, x right, y down (the spike's 0–1000 per-axis units caused aspect-ratio bugs).

```json
{
  "version": 1,
  "size_m": [80.0, 60.0],
  "walls": [{"a": [12.0, 14.5], "b": [61.0, 18.0]}],
  "covers": [{"points": [[20.0, 15.0], [24.0, 15.0], [24.0, 19.0], [20.0, 19.0]], "height": "low"}],
  "markers": {"spawn_a": [18.1, 25.9], "spawn_b": [46.7, 18.9], "objective": [44.3, 29.3]},
  "theme": null,
  "outside": []
}
```

`height` is `low` (~1 m, blocks movement, not sight) or `full` (~3 m, blocks both). A cover may carry `"fence": true` (optional, default false and then left out of the JSON): a fence the user approved in the Openings step; the scene builds it as a railing, rules and bots read it as any low cover ([decision](decisions/scene.md#a-fence-looks-like-a-railing-407)). `outside` (optional) holds a point in each piece of ground behind a closed gap that the user called outside the map ([decision](decisions/map-area.md)). Walls are 0.4 m thick, 3.5 m high. `size_m` is at most 250 m a side (rules and bots grid the map, so cost grows with its area; the reader's maps are 80 m wide). All points lie inside `size_m` (edges allowed); there is exactly one `spawn_a`, `spawn_b` and `objective`. Caps, so no layout keeps the server busy for long: at most **150 walls**, **100 covers**, **64 points in a cover**, **400 cover points in all** and **50 `outside` points**. The samples have 17–23 walls, up to 8 covers, 4–5 points a cover and about 35 in all, so each cap is at least 5× that (`outside` gets one point per piece of cut-off ground the user answers about; the samples have at most 1); a round cover the reader traces across the whole page has 32 points. The editor draws by hand, a click per wall or corner, so a map past the caps is unlikely there; the API answers one with a 422 `validation_error` that names the cap. A sketch the reader turns into more than a cap allows (a wavy line becomes many short walls) fails the run with what is too much and the limit, and asks for fewer or straighter lines. Rule time grows with walls (a long diagonal wall costs most) and cover edges: at the caps a check takes about 3 s, up to about 13 s with 150 walls crossing a whole 250 m map, against 30–80 s before the caps. A list over its cap is refused before its items are read. The caps are checked in code, like the points-inside rule, not in the JSON Schema ([why](decisions/api.md#bounded-work-per-request-366)). Code: `backend/app/layout.py`; JSON Schema for the frontend: [`layout.schema.json`](layout.schema.json); details and the sample fixtures: [decision](decisions/layout.md).

## 6. Map rules

Thresholds live in one config file and are tuned with the bots. **Must** = the map isn't finished until it holds (the agent must fix it); **suggest** = the agent points it out and offers a fix.

| # | Rule | Check | Type |
|---|---|---|---|
| 1 | Spawns far apart | distance ≥ ~60% of the map's longest walkable distance | must |
| 2 | Spawns can't see each other | line of sight | must |
| 3 | No spawn camping | enemy walk time to any spot that sees a spawn > ~5 s | must |
| 4 | X has cover | low or full cover within ~8 m of X, reachable from both sides | suggest |
| 5 | X not visible from a spawn | line of sight | must |
| 6 | At least 2 routes to X | routes that share little ground | suggest |
| 7 | No long open crossings | no stretch > ~15 m on a main route without cover nearby | suggest |
| 8 | No extreme sightlines | no open line > ~40 m along main routes | suggest |
| 9 | Passages wide enough | every gap ≥ ~2 m or closed | must |
| 10 | No sealed areas | a closed shape is a solid block; only a large wall-enclosed area nobody can reach is flagged, and the user is asked "room with a missing door, or solid block?" | must |
| 11 | Similar timing to X | walk times within ~10% | suggest |
| 12 | Bots say fair | team A wins 45–55%, also with sides swapped | goal |

## 7. Models and cost

| Role | Model | Cost (measured in the spikes) |
|---|---|---|
| LLM: diagnosis, fix proposals, explanations | `openai/gpt-6-luna` via OpenRouter | ~$0.0015–0.005 per call, 12–70 s |
| Decision model: letters, block vs room | `typesafe/jev-1.14`, Decisions API | ~$0.0002–0.0009 per call, ~0.3 s |
| Everything checkable | code | free |

A full run with 3–4 fix rounds: about **1–2 cents**. Budget rules for development are in [`../CLAUDE.md`](../CLAUDE.md). Why the app keeps Luna, from the fix-agent evals: [`decisions/models.md`](decisions/models.md).

## 8. Ethics and safety

Four promises, each with a test or a check you can re-run ([`evals/2026-12-05-safety.md`](evals/2026-12-05-safety.md)).

- **Privacy.** Photo metadata (GPS, device, time) is stripped on upload, before anything else sees the image; uploads and run records stay on this machine, outside the repo ([`decisions/uploads.md`](decisions/uploads.md)). Keys live only in `.env`; gitleaks runs on every commit and push, and a scan of logs, run records, recordings, the results log and screenshots found none. Tracing is off unless `.env` turns it on; prompts and answers go there, sketch images, keys and the home path never ([`decisions/observability.md`](decisions/observability.md)).
- **Honest claims.** Tests and CI replay recorded model answers; only a run with live models is live, and the run says which one it was (`model_mode`, and `fix_rounds` "stub" for the fixture cards that no bot checked). Bot results are relative comparisons with confidence intervals: the same map against its mirror, or before against after a fix. The bots cannot show how real players aim, talk, learn a map or enjoy it, and they know only the rules written for them (sight lines, cover, routes, one objective). A fair bot result is not a promise of a fair match.
- **You stay in control.** Nothing you drew changes without your approval: every fix is a card with its change cost, applied only when you pick it. Skip, stop and "try again" change nothing, and a test checks it in six scripted runs (stop only in rounds 1 and 2, retry only where the stub offers it, no structure card because the stub offers none). The sketch is only a map: text on it is never an instruction. Only the legend marks (A, B, X) are read; models answer through fixed schemas or typed decisions, and the agent can only use the fixed action set. The app has no free-text instruction field; if one is added, Jev checks it for instructions first.
- **Own assets only.** All geometry comes from our generator scripts; nothing is downloaded or traced from other people's work. A model only proposes props from a fixed list, and code decides where they stand.

## 9. Evals (summary; details in the eval issues)

Sketch reading (accuracy vs hand-checked and generated sketches) · letters + count check · rules unit cases · bot sanity (mirrored ≈ 50%, planted imbalance caught) · fix agent vs random fixes on planted-imbalance maps (success rate, change cost, cost, time) · Luna vs a stronger model · safety (planted instructions, metadata).

## 10. Showcase

A product video plus a static landing page ([landing](decisions/landing.md)): the film, a replay of a saved run in 3D and the eval numbers. Recorded parts are labelled as recorded; the live app runs locally.
