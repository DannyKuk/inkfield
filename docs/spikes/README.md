# Spikes (23–25 Nov 2026)

Throwaway experiments that proved the risky parts before the build. The scripts are kept as evidence in [`2026-11-sketch3d/`](2026-11-sketch3d/) (they expect a local `sketches/` folder and write to `out/`; not part of the app). Sample sketches, metadata stripped: [`../samples/`](../samples/). Total model spend for everything below: about **$0.07** (#3: $0.0059, #4: $0.011849).

## 1. Reading the sketch with code

Ink mask (thresholding) → connected parts → closed shapes become cover, everything else becomes straight wall segments (Douglas–Peucker). Small unclear parts went to a small model as ~160 px cutouts ("A, B, X or other?").

| | Digital sketch | Paper photo |
|---|---|---|
| Walls and shapes | all, 0.15 s, F1 0.997, no model | all found |
| A / B / X | all three (after enlarging the cutout and explaining the legend in the prompt) | all three |
| Balance numbers vs the Opus vision trace | same (walk to X 28.1 / 25.5 m vs 28.1 / 25.0) | same (29.7 / 12.0 m vs 29.6 / 11.5) |

Code's mistakes on the photo, all fixable in code: faint pencil lines break into dashes (fake doors), 2 of 4 nearly-closed shapes read as walls, the paper edge read as a wall. Earlier, Opus traced the same photo with F1 0.996 after one self-check round.

![code trace of the paper sketch](2026-11-sketch3d/results/02-code-trace-paper.png)

## 2. Blender scene stage

Headless Blender 5.3 builds the scene from the layout with small generator functions (wall, low cover, full cover, markers, floor): the future tools. Two themes. About **1.5 s per theme** in total (build 0.1 s, export 0.2 s, the rest is Blender start-up), `.glb` 0.5–1.1 MB, loads in three.js with theme switch and walk mode.

![industrial](2026-11-sketch3d/results/04-blender-industrial.png)

## 3. In-browser editor

Sketch photo underneath, the code trace loaded for fixing; move, wall chain, low/high cover, spawns, objective, erase, undo, export. Live 3D preview and a live balance panel (walk A→X / B→X on a 0.5 m grid, spawn sightline) matching the Python check (29.5 / 12.0 m vs 29.7 / 12.0). Found and fixed a float32 rounding bug in the path search.

## 4. GPT-6 Luna as the designer

Bots measure → Luna gets an ASCII map, wall/cover lists, bot metrics and kill zones → proposes 3 fixes from a fixed action set → code validates and applies → bots replay (600 rounds) → round 2 sees round 1's numbers. Control: random valid fixes.

| Map | Before | Luna's best | Best random |
|---|---|---|---|
| Planted: A's side has no cover | A wins 38.5% | 47.3% (round 2) | 50.2% (1 lucky hit of 6, the other 5 did nothing) |
| Planted: X closer to B, X may not move | A wins 17.4% | 51.9% (round 2) | 34.2% |
| Paper map, first try (cover/walls only) | spawns see each other, 0% kills near X | failed: blocking the sightline exposed that X is much closer to B, A fell to 17–30% | failed |
| Paper map with the staged priority (spawns, then X) | as above | **round 3: B and X moved, no walls touched: A 49.2%, kills near X 24.8%, spawns no longer see each other** | – |

Cost: ~$0.0015–0.005 per call, 12–70 s per call. Open points carried into the plan: moves too large (B 18 m), later rounds partly chase bot noise (±4%), the wait needs live progress.

![Luna's fix on the paper map](2026-11-sketch3d/results/06-luna-fix-paper-map.png)

## 5. Jev as the decision model

`typesafe/jev-1.14`, OpenRouter Decisions API, 0.25–0.44 s per call, $0.0018 for all calls. Images must be larger than 256 px.

| Decision | Result |
|---|---|
| Letter cutouts A / B / X / other | 26/28; both errors confident (a line read as X with p=1.0, the real A as "other" with p=0.99) → a count check is required |
| Solid block vs room | 8/8, p ≥ 0.96 |
| Rate 15 candidate edits for the goal (bots measured the truth) | Spearman −0.53: rated low cover that doesn't block sight as high as the walls that do |

Conclusion: Jev for perception and gating, not for spatial cause and effect.

## 6. Spawns in opposite corners

Code only, 800 rounds plus sides swapped, X placed where both walks are equal.

| Setup | Spawns apart | Walk A / B | A wins (swapped) | Kills near X |
|---|---|---|---|---|
| Paper sketch as drawn | 29 m, see each other | 29.9 / 11.3 m | 50.1% (52.0%) | 0% |
| A bottom-left, B top-right | 50 m | 29.1 / 28.9 m | 45.9% (45.3%) | 7.9% |
| A top-left, B bottom-right | 57 m | 30.7 / 30.8 m | **81.8%** (82.1%) | 58% |

Equal distance is not fair: cover and sightlines decide. Hence a minimum spawn distance as a rule, and the bots choosing the exact spots.

![corner spawns](2026-11-sketch3d/results/07-corner-spawns.png)

## 7. Agent runtime: approval pause over HTTP (#3)

Stub LangGraph graph with two approval rounds (`interrupt()`) and a SQLite checkpointer behind FastAPI and SSE. The run pauses for each answer, resumes from `POST /runs/{id}/answer`, and survives a SIGKILL of the server in each pause; one SSE stream shows progress, the question and the resumed run. 24/24 checks pass. Luna through LangChain (5 calls, $0.0059): both strict structured answers valid; in the tool turn Luna checked 9 candidates but gave no final answer within 3 calls, so tool loops need a cap. Details, traces and the per-call table: [`2026-11-agent-runtime/`](2026-11-agent-runtime/README.md); pattern and pitfalls: [decision](../decisions/agent-runtime.md).

## 8. Jev client: langchain-typesafe vs our HTTP adapter (#4)

Same 28 cutouts through both clients, 9 scored calls each: same accuracy (one off call each; Jev varies from run to run), same speed (0.2–0.5 s), same errors. langchain-typesafe only reaches OpenRouter through a workaround and drops the cost, so we keep our adapter. [Decision](../decisions/decision-model-client.md), [script and results](2026-11-jev-client/README.md). Spend $0.011849 (19 calls).

## 9. Live rule checks in the showcase (#763, 7 Dec)

Pyodide runs `app.rules` unchanged in the browser. On 108 checks of the fixture maps it gave the same pass/fail and values as the server, at 0.1 s per check, after a 25 MB download (4 s to the first check on a fast Mac, 26 s at 20 Mbit/s with a 4× slower CPU). A precomputed grid is 0.3–0.6 MB per map and instant, but only one marker can move from the drawn state. A TypeScript port (about 5,200 lines of numpy/scipy code) is out. Recommendation: Pyodide in a Web Worker; the grid is the fallback. [Note, numbers and scripts](2026-12-live-checks/README.md).

## Earlier (23–24 Nov)

- Opus vision trace: digital sketch F1 1.0 first try (22 s), Sonnet 0.989; paper photo F1 0.86 → 0.996 after one self-check round.
- Bot playtest: 5v5 with roles (rusher, support, flanker, anchor), 600 rounds in ~4 s. Mirrored map 55.0% / 50.9% swapped (noise about ±4%); equal paths but no cover on one side: 38.5% vs 63.9% swapped, while the static path check saw 0.6%. Still unrealistic: rounds last ~8 s and always end in eliminations.
