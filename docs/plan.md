# Build plan

Deadline **16 Dec 2026**: hand-in (merge into the course submission repo) and the review booked. The showcase must be online before booking. Every ticket below becomes a GitHub issue on the [roadmap board](https://github.com/users/DannyKuk/projects/5); the issue is the source of truth once it exists.

**Rule for scope:** build a thin end-to-end version first (M1), then deepen. When time runs short, cut from the bottom of the cut list, never the evals or the docs.

## Milestones

| Milestone | Due | Goal |
|---|---|---|
| M0 Foundations | 27 Nov | Backend and frontend skeletons, model adapters with recorded mode, the two open spikes answered |
| M1 Walking skeleton | 2 Dec | Photo → layout → rules → bots → Blender scene → 3D view in the app, end to end, no fix rounds yet |
| M2 Fix rounds | 6 Dec | The staged agent with the user's approval, explanations, change cost |
| M3 Editor and scene | 9 Dec | Editing in the app, export, themes polished |
| M4 Evals and safety | 11 Dec | Dated eval reports, safety tests, ethics write-up |
| M5 Showcase and hand-in | 15 Dec | README short form, review cheat sheet, video, showcase online, presentation, hand-in on the last day |

## Tickets

`P` = priority (must / should / could). `Depends` = issues that must be merged first; tickets without shared files run in parallel.

| # | Ticket | Area | Size | P | Depends | MS |
|---|---|---|---|---|---|---|
| 1 | Backend skeleton: uv project, FastAPI app, settings from `.env`, layout model (design §5), pytest + ruff, CI job | Infra | M | must | – | M0 |
| 2 | Frontend skeleton: Next.js + TS + three.js shell, lint/typecheck/test, CI job | Editor and UI | M | must | – | M0 |
| 3 | Spike: LangGraph interrupt/resume over FastAPI with SSE, and Luna structured output through LangChain | Agent | S | must | 1 | M0 |
| 4 | Spike: Jev through `langchain-typesafe` vs the tested plain HTTP adapter (pick one, decision doc) | Agent | S | must | 1 | M0 |
| 5 | Model adapters: LLM providers (OpenRouter, Anthropic, `claude -p` dev, LM Studio), Jev adapter (512 px images, fail closed), cost tracking, record/replay mode for tests | Agent | M | must | 1, 3, 4 | M0 |
| 6 | Sketch reader: ink mask, contours, segments, closed shapes; fixes from the spike: join dashed pencil lines, close nearly-closed shapes, drop lines outside the outline; metadata stripped on upload | Sketch reading | L | must | 1 | M1 |
| 7 | Markers and shapes: Jev reads letter cutouts, count check (exactly one A, B, X, else ask the user), block-vs-room question for large enclosed areas | Sketch reading | M | must | 5, 6 | M1 |
| 8 | Rules engine: the 12 rules, thresholds config, must/suggest, rule ids for explanations, unit cases | Rules | L | must | 1 | M1 |
| 9 | Bot simulation: port from the spike into the package, sides swapped, fixed seeds, metrics + kill zones, sanity tests | Bots | M | must | 1 | M1 |
| 10 | Scene stage: Blender generator library (wall, low/full cover, markers, floor) in 2 themes, headless runner, `.glb` + preview render | Scene | M | must | 1 | M1 |
| 11 | Pipeline v1: LangGraph graph read → check → playtest → scene, runs stored (SQLite + files), REST + SSE progress | Agent | L | must | 3, 6, 8, 9, 10 | M1 |
| 12 | App v1: upload (or pick a sample), live stage timeline, 2D map with rule results, 3D viewer with walk mode | Editor and UI | L | must | 2, 11 | M1 |
| 13 | Fix round engine: action set per round (incl. shrink/move/resize cover), validation, change cost with tuned distance cost, code variants of a proposal | Agent | L | must | 8, 9 | M2 |
| 14 | Luna proposer: prompt + schema, map description, 3 proposals per round with history, re-test the best on fresh seeds with sides swapped, escalate with a reason | Agent | L | must | 5, 13 | M2 |
| 15 | Approval in the app: graph pauses per round, option cards (mini before/after map, numbers, change cost, reason), approve/skip, live progress while bots run | Agent | L | must | 11, 12, 14 | M2 |
| 16 | Editor in the app: draw/fix walls, cover, markers over the photo, undo, live rule checks; edits go back into the pipeline | Editor and UI | L | must | 8, 12 | M3 |
| 17 | Export: `.glb` and layout JSON download | Scene | S | must | 10, 11 | M3 |
| 18 | Scene polish: better sandbags/details, lighting; theme dressing chosen per cover | Scene | M | should | 10 | M3 |
| 19 | Bot realism: longer rounds and objective play (now 5–8 s, always eliminations) | Bots | M | should | 9 | M3 |
| 20 | Eval: sketch reading (own sketches with metadata stripped + generated sketches with known answers), code vs code + Jev | Evals | M | must | 6, 7 | M4 |
| 21 | Eval: rules and bot sanity (mirrored ≈ 50%, planted imbalance caught) | Evals | S | must | 8, 9 | M4 |
| 22 | Eval: fix agent vs random fixes on planted-imbalance maps and real sketches: success, change cost, cost, time; Luna vs a stronger model (via the subscription, no extra cost) | Evals | L | must | 14 | M4 |
| 23 | Eval and fixes: safety (planted instructions in sketches and text, metadata, key leaks) + ethics section | Evals | M | must | 6, 7, 14 | M4 |
| 24 | Docs: README short form, review cheat sheet (rubric → code), architecture + agent section, long docs | Showcase and docs | M | must | 15 | M5 |
| 25 | Showcase sandbox: preset sketches, recorded stages, 3D + themes, drag spawns/X with live checks, static export, hosting | Showcase and docs | L | should | 12, 16 | M5 |
| 26 | Product video (~2 min) | Showcase and docs | M | must | 15, 18 | M5 |
| 27 | Presentation (SCR, 10 min + Q&A) | Showcase and docs | M | must | 22 | M5 |
| 28 | Memory of past fixes (ChromaDB): look up what fixed similar problems before proposing | Agent | M | could | 14 | M3 |
| 29 | One-command local run (Docker with Blender) | Infra | M | could | 11 | M5 |
| 30 | Hand-in: showcase entry, merge `main` into the submission repo, book the review (very last) | Showcase and docs | S | must | all musts | M5 |

## Parallel lanes

- **After #1 and #2:** #3, #4, #6, #8, #9, #10 touch separate modules and run in parallel (up to 5 agents).
- **M2:** #13 first, then #14; #15 waits for both.
- **M3/M4:** #16, #17, #18, #19 in parallel; evals #20, #21 can start as soon as their modules exist.

## Cut list (first to go when time runs short)

1. #28 memory of past fixes, #29 Docker
2. #19 bot realism (keep the claims relative)
3. #18 scene polish (two plain themes are enough)
4. #25 sandbox shrinks to "recorded stages + 3D viewer"
5. Never cut: #20–#24, #26, #30.
