# Live rule checks in the showcase: Pyodide, a precomputed grid or a TypeScript port (2026-12-07, #763)

**Recommendation: Pyodide, the real `app.rules` unchanged, in a Web Worker started after the page shows. It gives the same pass/fail and numbers as the server on all 108 checks (18 maps) and runs a check in 0.1 s (0.5 s on a 4× slower CPU), but costs a 25 MB download: 4 s to the first check on this Mac, 26 s at 20 Mbit/s with a 4× slower CPU. The grid is the fallback (0.3 MB per map, ready in about 0.3 s even on 20 Mbit/s with a 4× slower CPU, but only one marker may move from the drawn state); a TypeScript port is out (about 5,200 lines of numpy/scipy code that changed 34 times last week).**

No model calls. Pyodide 314.0.8 (latest stable): Python 3.14.2, numpy 2.4.6, scipy 1.18.0, pydantic 2.12.5. The app runs on Python 3.14.7, numpy 2.5.5, scipy 1.18.1 and pydantic 2.14.4. "As is" means the source is unchanged. The package versions are older, and `pyproject.toml`'s minimums are above Pyodide's. Layouts: the 18 fixture maps (`backend/tests/fixtures/*.layout.json` and `eval_maps/`), each checked as drawn and with 5 one-marker drags (A, B or X moved 1–2.8 m). That makes 108 checks of 11 rules.

## The three candidates

| | Pyodide (`app.rules` as is) | Precomputed grid (1 m) | TypeScript port (estimate) |
|---|---|---|---|
| Download | 25 MB over the wire (32 MB raw); about 19 MB with a scipy wheel cut to the parts the rules use (estimate) | 0.31–0.63 MB gzip per map with text and lines; 43–87 KB with pass/fail and number only (estimate from paper-sketch) | about 0.1 MB (estimate) |
| First load (to the first result) | 4.1–4.2 s on this Mac; 25.8 s at 20 Mbit/s with a 4× slower CPU | measured on `paper-sketch`, full table: 0.09 s on this Mac, 0.30 s at 20 Mbit/s with a 4× slower CPU (fetch 0.33 MB, parse 13.7 MB of JSON); 0.03 s / 0.08 s for pass/fail and number only. Other maps are 1–2× larger (not measured) | instant |
| Time per check | median 100 ms, max 227 ms (Node); 123–139 ms in Chromium; about 500 ms with a 4× slower CPU | a table lookup | likely tens of ms |
| Matches the Python rules? | **pass/fail and values identical on all 108 checks.** Rule 8's line differs in 7 places, only in the last digit. In 2 checks of `planted-no-cover-a`, rule 8 names spawn B instead of A and draws the mirror-image line (see below). | yes, by construction: the table *is* the Python result | to be proven, rule by rule |
| Limits | needs a Web Worker so the page doesn't freeze; the first visit waits for the download | one marker moved at a time from the drawn state; positions snap to the table's step; must be rebuilt when rules or maps change | must be kept in step with every rules change |
| Build cost | small: worker, loader, "checking…" state | small script plus 4–21 CPU-minutes per map at 1 m, 15–87 at 0.5 m | weeks, not days |

## Pyodide (`run_pyodide.mjs`, `bench.py`, `compare.py`, `first_load.mjs`, `web/index.html`)

- **What it needed:** the 27 files under `app/rules/` plus 6 more: `app/__init__.py`, `app/layout.py`, `app/scene/__init__.py`, `app/scene/themes.py` (the layout imports the theme names), `app/fixes/__init__.py` and `app/fixes/config.py` (the map area reads one fix-round number). Plus `config/rules.toml` and `config/fix_rounds.toml` at the path the code expects. No code change. All imports load: numpy, scipy (`sparse`, `sparse.csgraph`, `ndimage`, `spatial`), pydantic, `tomllib`. Source zip: 105 KB.
- **Not covered:** the scene's `barriers` that the server's `/check` also returns (`app.fixes.fence_gaps`), not tested. It imports only numpy and modules already in the bundle, so it would be one more file. Whether the showcase needs them is #762's call.
- **Download, gzip over the wire:** scipy wheel 13.8 MB, numpy 2.9 MB, Pyodide runtime (wasm + js) 3.8 MB, Python standard library 2.5 MB, pydantic + pydantic-core 1.8 MB, the rest under 0.1 MB. Wheels are zips, so gzip barely helps them. The rules import only 8 of scipy's parts (8.5 of its 14 MB). A wheel cut to those would save about 5.5 MB (estimate, not built).
- **First load in headless Chromium** (`results/first-load.jsonl`), to the first check on `paper-sketch`:

  | Run | Runtime ready | Packages loaded | Rules imported | First result |
  |---|---|---|---|---|
  | Local server, this Mac | 1.2 s | 1.9 s | 3.2 s | 4.1 s |
  | jsDelivr CDN, this Mac | 1.0 s | 2.0 s | 3.4 s | 4.2 s |
  | jsDelivr CDN, 20 Mbit/s, 40 ms, CPU 4× slower | 6.6 s | 16.2 s | 22.4 s | 25.8 s |

  4 s is the floor: on this machine's connection the download costs almost nothing. At 10 Mbit/s the 25 MB alone takes 20 s. A second visit in the same test browser still fetched 14 MB again (the scipy wheel, probably not kept by the test profile's cache), so the "cached" runs say little.
- **Per check:** CPython 67 ms median (max 156), Pyodide in Node 100 ms (max 227), about 1.5× slower. In Chromium 123–139 ms on `paper-sketch`, 490–540 ms with the 4× CPU throttle. That is fast enough to check on drop or every few hundred ms during a drag, but only in a Web Worker.
- **Parity** (`results/parity.txt`): rule ids, pass/fail and every value are identical on all 108 checks. The differences are all in rule 8 (no extreme sightlines):
  - 7 line ends differ in the 15th digit (float noise, invisible).
  - `planted-no-cover-a` as drawn and its X drag: A's and B's longest lines are mirror images, both 56.6 m. Pyodide picks B's line, CPython picks A's. CPython itself flips to B's on another drag of the same map, so this is a tie broken by float noise, not a Pyodide bug. The visitor would read "the walk from spawn B" instead of "spawn A", and see the mirrored line.

## Precomputed grid (`grid.py`, `results/grid-paper-sketch.json`, `results/grid_counts.json`)

A drag moves one marker while the other two stay where they were drawn. So a map needs, for each of A, B and X, the rule results at every place the marker can stand: walkable cells on the map at the chosen step.

- **Positions per marker:** 1,494–3,045 at 1 m and 5,959–12,525 at 0.5 m, over the 18 maps. Checks per map are 3× that. The spike used the 0.5 m cell centres; a real table would use the editor's snap points.
- **Measured on `paper-sketch` at 1 m** (one of the smaller maps, 1,591 positions): 4,773 checks, 374 CPU-seconds (48 s on 8 processes), median 70 ms per check. Full results (text and line points included, which the showcase needs to show why a rule fails): 13.7 MB raw, 331 KB gzip, 149 KB brotli. Pass/fail and value only: 45 KB gzip. The browser still has to parse the raw JSON.
- **Scaled to all 18 maps (estimate):** at 1 m, 4–21 CPU-minutes and 0.31–0.63 MB gzip per map (full), 2.6 CPU-hours for all 18. At 0.5 m (the editor's snap), 15–87 CPU-minutes and 1.2–2.6 MB gzip per map, about 11 CPU-hours for all 18. The raw JSON grows to 13–26 MB per map at 1 m and 51–108 MB at 0.5 m, which is untested. The 1 m table for one map parses in 15 ms (58 ms on a slow CPU), so 51–108 MB would take about 4–8 times that, plus memory; it was not measured, so a 0.5 m grid may need a leaner format.
- **Load time in the browser** (`grid_load.mjs`, `results/grid-load.jsonl`; headless Chromium, gzip served, no cache, median of 3, `paper-sketch` at 1 m):

  | Table | Over the wire | Raw JSON | Fast (this Mac) fetch + parse | 20 Mbit/s, 40 ms, CPU 4× slower |
  |---|---|---|---|---|
  | Full (text and lines) | 0.33 MB | 13.7 MB | 71 + 15 = 86 ms | 240 + 58 = 298 ms |
  | Pass/fail and number only | 0.045 MB | 0.71 MB | 26 + 3 = 29 ms | 65 + 11 = 76 ms |

  Parsing the full table is not the problem; the download is, and it is small. Memory after parsing was not measured.
- **Parity:** exact by construction; the table holds the Python result.
- **Limits:**
  - Once a visitor drops A somewhere new, the tables for B and X are stale: they assume A is still at its drawn spot. Moving two markers would need a table per pair of positions (millions of checks per map). So the showcase would have to snap the other markers back, or allow only one marker per map. A visitor who drags A and then B would be shown something that isn't the real check. That conflicts with "what looks interactive is interactive" (`docs/decisions/showcase.md`).
  - A dragged marker shows the result of the nearest table point (at most 0.7 m off at 1 m).
  - Every rules change means rebuilding the tables, minutes to hours of CPU per map.

## TypeScript port (estimate only, not ported)

- **Size:** about 5,200 code lines in `app/rules/`, not counting blank lines and comments (largest: `map_area.py` 943, `passages.py` 851, `gaps.py` 789, `rule_passage_width.py` 674, `sight.py` 312, `grid.py` 309). About 700 lines using numpy (mostly whole-array maths) and about 45 scipy call sites with no TypeScript equivalent in the frontend today: `dijkstra` and `connected_components` on sparse graphs, the Euclidean distance transform, `label`, binary dilation and erosion, and the convex hull (`ConvexHull`, Qhull).
- **Risky geometry:** rule 9 (passage width) and the map-area outline carry many float-noise guards (`snap.py`, edge tolerances), tuned case by case in the rule-9 tests. A port would meet those float edges again, and ties like rule 8's above would break differently.
- **Parity effort:** the rule tests are about 4,800 lines. A port would need a parity harness (every fixture plus drags, CPython vs TypeScript) and a fix for every mismatch.
- **Drift:** `app/rules/` changed in 60 commits in the last month, 34 of them in the last week. Each would need the same change in TypeScript.
- **Estimate:** several weeks of work for parity, and ongoing upkeep. That doesn't fit before 16 Dec.

## Recommendation

**Pyodide:** it is the real rules, needs no code change and has no build step to forget. It matched the server on every pass/fail and value we checked. How the showcase would use it (not built here; `showcase/` is #762's):

- Show the page and the recorded check first.
- Start Pyodide in a Web Worker in the background, loading the runtime and wheels from the jsDelivr CDN, so the showcase hosts only the 105 KB source zip. Or host the 32 MB of Pyodide files with the showcase: it then can't break when the CDN is down in review week, at the cost of a bigger site.
- Mark the markers draggable once the worker is ready.
- Run a check on drop, or throttled during the drag.

The cost is the download: about 4 s on a fast connection, about 26 s on 20 Mbit/s with a slow laptop. A visitor can look around while it loads. If that wait is not acceptable, take the grid at 1 m with full results, about 0.3–0.6 MB per map (measured on `paper-sketch`: ready in 0.09 s, or 0.30 s on the slow profile). Then only one marker moves at a time, and the others snap back to the drawn spot.

After the pick: `docs/decisions/showcase.md` says "the real rule checks in JavaScript". That wording needs updating if Pyodide (Python in the browser) is chosen.

Follow-up for the rules, not changed here: rule 8 breaks an exact tie between A's and B's lines by float noise, so the named spawn and the line can differ between machines and between nearby drags.

## Reproduce

Run these in a scratch folder outside the repo (never commit `node_modules` or wheels):

1. Copy this folder's files into the scratch folder and run `npm install`.
2. `python prepare.py <repo>` writes `layouts.json` and `web/appsrc.zip`.
3. With the backend venv's python: `run_cpython.py <repo>/backend cpython.json`. Then `node run_pyodide.mjs <repo> pyodide.json`, then `compare.py cpython.json pyodide.json`.
4. `node first_load.mjs`, or `THROTTLE=1 node first_load.mjs` for the slow run.
5. `python grid.py <repo>/backend paper-sketch out` (CPU-heavy, about 6 CPU-minutes; writes `out/grid-full.json` and `out/grid-compact.json`, not committed), then `node grid_load.mjs`.
