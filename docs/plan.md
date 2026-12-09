# Build plan

Deadline **16 Dec 2026**: hand-in (merge into the course submission repo) and the review booked. The landing page must be online before booking. Every ticket below becomes a GitHub issue on the [roadmap board](https://github.com/users/DannyKuk/projects/5); the issue is the source of truth once it exists.

**Rule for scope:** build a thin end-to-end version first (M1), then deepen. When time runs short, cut from the bottom of the cut list, never the evals or the docs.

## Milestones

| Milestone | Due | Goal |
|---|---|---|
| M0 Foundations | 27 Nov | Backend and frontend skeletons, model adapters with recorded mode, the two open spikes answered |
| M1 Walking skeleton | 2 Dec | Photo → layout → rules → bots → Blender scene → 3D view in the app, end to end, no fix rounds yet |
| M2 Fix rounds | 6 Dec | The staged agent with the user's approval, explanations, change cost |
| M3 Editor and scene | 9 Dec | Editing in the app, export, themes polished |
| M3b Design pass | 8 Dec | A real UI/UX design from a walkthrough of the app; the look the showcase and video use (the showcase was replaced by the landing page) |
| M3c Live-run follow-ups | 8 Dec | Findings from the second live run (#613) |
| M4 Evals and safety | 11 Dec | Dated eval reports, safety tests, ethics write-up |
| M5 Showcase and hand-in | 15 Dec | README short form, review cheat sheet, video, landing page online, presentation, hand-in on the last day |

## Issue structure

- The tickets below are **parent issues** (label `epic`). The work happens in their **sub-issues**: one concern, about one module, 2–4 checkable criteria, a PR of a few hundred lines at most. Small tickets let parallel agents run on cheaper models, in parallel, with easier reviews.
- **Rolling planning:** M0 and M1 are split (#32–#80), M2 since 26 Nov (#223–#244), M3 since 28 Nov (#336–#363), M3b since 3 Dec (#464–#472, #529–#535 from the walkthrough; closed), M3c since 4 Dec (#613, #614–#623), M4 (evals) since 5 Dec (#684–#702); the fix-round rules are in [`decisions/fix-rounds.md`](decisions/fix-rounds.md). Each later milestone is split when it starts, using what the earlier code taught us.
- A sub-issue starts as *Backlog* and moves to *Ready* when everything in its "Depends on" is merged. A parent closes when all its sub-issues are done.

## Tickets

`P` = priority (must / should / could). `Depends` = issues that must be merged first; tickets without shared files run in parallel.

| # | Ticket | Area | Size | P | Depends | MS |
|---|---|---|---|---|---|---|
| 1 | Backend skeleton: uv project, FastAPI app, settings from `.env`, layout model (design §5), pytest + ruff, CI job | Infra | M | must | – | M0 |
| 2 | Frontend skeleton: Next.js + TS + Tailwind + shadcn/ui + three.js (react-three-fiber), lint/typecheck/test, CI job | Editor and UI | M | must | – | M0 |
| 3 | Spike: LangGraph interrupt/resume over FastAPI with SSE; Luna structured output and tool calls through LangChain | Agent | S | must | 1 | M0 |
| 4 | Spike: Jev through `langchain-typesafe` vs the tested plain HTTP adapter (pick one, decision doc) | Agent | S | must | 1 | M0 |
| 5 | Model adapters: LLM providers (OpenRouter, Anthropic, `claude -p` dev, LM Studio), Jev adapter (512 px images, fail closed), prompt loader (Markdown files), cost tracking, record/replay mode for tests | Agent | M | must | 1, 3, 4 | M0 |
| 6 | Pipeline skeleton: LangGraph graph with stub nodes for every stage, run storage, REST + SSE contract (so the UI and the modules can be built against it in parallel) | Agent | M | must | 1, 3 | M0 |
| 7 | Sketch reader: ink mask, contours, segments, closed shapes; fixes from the spike: join dashed pencil lines, close nearly-closed shapes, drop lines outside the outline; metadata stripped on upload | Sketch reading | L | must | 1 | M1 |
| 8 | Markers and shapes: Jev reads letter cutouts, count check (exactly one A, B, X, else ask the user), block-vs-room question for large enclosed areas | Sketch reading | M | must | 5, 7 | M1 |
| 9 | Rules engine: the 12 rules, thresholds config, must/suggest, rule ids for explanations, unit cases | Rules | L | must | 1 | M1 |
| 10 | Bot simulation: port from the spike into the package, sides swapped, fixed seeds, metrics + kill zones, sanity tests | Bots | M | must | 1 | M1 |
| 11 | Scene stage: Blender generator library (wall, low/full cover, markers, floor) in 2 themes, headless runner, `.glb` + preview render | Scene | M | must | 1 | M1 |
| 12 | Pipeline v1: wire the real modules into the skeleton (read → check → playtest → scene), end to end | Agent | L | must | 6, 7, 8, 9, 10, 11 | M1 |
| 13 | App v1: upload (or pick a sample), live stage timeline, 2D map with rule results, 3D viewer with walk mode | Editor and UI | L | must | 2, 6 | M1 |
| 14 | Fix round engine: action set per round (incl. shrink/move/resize cover), validation, change cost with tuned distance cost, code variants of a proposal | Agent | L | must | 9, 10 | M2 |
| 15 | Luna proposer: prompt + schema, map description, 3 proposals per round with history, re-test the best on fresh seeds with sides swapped, escalate with a reason | Agent | L | must | 5, 14 | M2 |
| 16 | Approval in the app: graph pauses per round, option cards (mini before/after map, numbers, change cost, reason), approve/skip, live progress while bots run | Agent | L | must | 12, 13, 15 | M2 |
| 17 | Editor in the app: draw/fix walls, cover, markers over the photo, undo, live rule checks; edits go back into the pipeline | Editor and UI | L | must | 9, 13 | M3 |
| 18 | Export: `.glb` and layout JSON download | Scene | S | must | 11, 12 | M3 |
| 19 | Scene dressing and polish: better sandbags/details, lighting; Luna dresses the scene by calling the generator tools (outside the gameplay footprint) | Scene | M | should | 5, 11 | M3 |
| 20 | Bot realism: longer rounds and objective play (now 5–8 s, always eliminations) | Bots | M | should | 10 | M3 |
| 21 | Eval: sketch reading (own sketches with metadata stripped + generated sketches with known answers), code vs code + Jev | Evals | M | must | 7, 8 | M4 |
| 22 | Eval: rules and bot sanity (mirrored ≈ 50%, planted imbalance caught) | Evals | S | must | 9, 10 | M4 |
| 23 | Eval: fix agent vs random fixes on planted-imbalance maps and real sketches: success, change cost, cost, time; Luna vs a stronger model (via the subscription, no extra cost) | Evals | L | must | 15 | M4 |
| 24 | Eval and fixes: safety (planted instructions in sketches and text, metadata, key leaks) + ethics section | Evals | M | must | 7, 8, 15 | M4 |
| 25 | Docs: README short form, review cheat sheet (rubric → code), architecture + agent section, long docs | Showcase and docs | M | must | 16 | M5 |
| 26 | Showcase sandbox: preset sketches, recorded stages, 3D + themes, drag spawns/X with live checks, static export, hosting (closed 2026-12-09, replaced by the landing page) | Showcase and docs | L | should | 13, 17 | M5 |
| 27 | Product video (~2 min) | Showcase and docs | M | must | 16 | M5 |
| 28 | Presentation (SCR, 10 min + Q&A) | Showcase and docs | M | must | 23 | M5 |
| 29 | Memory of past fixes (ChromaDB): look up what fixed similar problems before proposing | Agent | M | could | 15 | M3 |
| 30 | One-command local run (Docker with Blender) | Infra | M | could | 12 | M5 |
| 31 | Hand-in: showcase entry, merge `main` into the submission repo, book the review (very last) | Showcase and docs | S | must | all musts | M5 |
| 81 | UI design prototype (low-fi): wireframes of the main flow (#82), approval cards and editor (#83); works first, pretty later | Editor and UI | M | must | – | M0 |
| 84 | Branding and visual pass: name, logo, colours, type as theme tokens; repo rename if the name changes | Showcase and docs | M | should | 13 | M3 |
| 463 | Design pass: walkthrough, 2–3 directions, screens rebuilt, 3D look, stage details and a playtest replay | Editor and UI | L | should | 84 | M3b |

## Parallel lanes

- **After #1 and #2:** #3, #4, #7, #9, #10, #11 touch separate modules and run in parallel (up to 5 agents); #6 (skeleton) right after #3, then the UI (#13) builds against it while the modules land.
- **M2:** #14 first, then #15; #16 waits for both.
- **M3/M4:** #17, #18, #19, #20 in parallel; evals #21, #22 can start as soon as their modules exist.

## Cut list (first to go when time runs short)

1. #29 memory of past fixes, #30 Docker
2. #20 bot realism (keep the claims relative)
3. #19 scene polish (two plain themes are enough), #84 branding (keep shadcn defaults)
4. #26 sandbox shrinks to "recorded stages + 3D viewer"
5. Never cut: #21–#25, #27, #31.

## Decided (2026-11-25)

1. **Frontend:** Next.js + TypeScript + Tailwind + shadcn/ui; 3D with three.js through react-three-fiber + drei.
2. **Blender:** installed locally; Docker only as a "could" (#30).
3. **Tool use:** both. Luna gets read-only check tools in the fix round (#14, #15), and a scene-dressing step calls the Blender generator tools (#19). Tested first in spike #3.
4. **Must / should / could** as in the table.
5. **Prompts** live in Markdown files under `prompts/`, never in code (#5 builds the loader).
