# Evals at a glance

**Haiku 5.5, Luna, Qwen 4 low, Sol (tools off) and Sol all five beat random fixes (23, 23, 24, 20 and 24 of 24 against 11 of 24). Every other bar is met, except rule cases (1,456 of 1,458 cases pass); the cost bar for Luna (7.91 against random's 7.87). Fix memory is a comparison, not a bar: no clear effect.**

Model spend in the log: $10.45 over 10,315 lines. Newest run 2026-12-08. Made by `cd backend && uv run python -m app.evals.overview`; only the What it means notes are typed by hand.

![Fix agent: goal met and change cost per arm](overview-fix-agent.svg)

![Sketch reading: wall and cover F1 per set](overview-sketch-reading.svg)

## Scoreboard

| Eval | Bar | Result | Verdict | Spend |
|---|---|---|---|---|
| Sketch reading | wall F1 at least 0.9; cover F1 at least 0.9; all markers right after the count check | generated: wall F1 0.987, cover F1 0.995, 40 of 40 reach a map; hand-drawn: wall F1 0.980, cover F1 0.988, 8 of 8 reach a map | **pass** | $0.0201 |
| Rule cases | every case passes | 1,456 of 1,458 cases pass | **fail** | $0 |
| Bot sanity | symmetric: all three shares within 45-55 %; planted: 95 % interval of the spawn A side's share outside 45-55 % | 9 of 9 symmetric maps in range; 5 of 5 planted caught | **pass** | $0 |
| Fix agent | 90 % interval of the goal-met gap to random, over all runs on all maps, above 0; mean change cost no worse than random, over the maps both met the goal on | Haiku 5.5: 23 of 24 (gap +0.50, passes), cost 5.36 vs 7.87 (passes); Luna: 23 of 24 (gap +0.50, passes), cost 7.91 vs 7.87 (fails); Qwen 4 low: 24 of 24 (gap +0.54, passes), cost 6.62 vs 7.87 (passes); Sol (tools off): 20 of 24 (gap +0.38, passes), cost 7.33 vs 7.87 (passes); Sol: 24 of 24 (gap +0.54, passes), cost 7.61 vs 7.87 (passes); random 11 of 24 | Haiku 5.5: **pass** · Luna: **fails cost by 0.04** · Qwen 4 low: **pass** · Sol (tools off): **pass** · Sol: **pass** | $4.91 |
| Fix agent edge maps | no round, no request and no change on a map that meets the goal as drawn (the other counts are not judged) | Random: fair maps left alone 3 of 3; goal met 2 of 18 runs on maps with a fix; too-small box left fair 3 of 3; Haiku 5.5: fair maps left alone 3 of 3; goal met 12 of 18 runs on maps with a fix; too-small box left fair 3 of 3; Luna: fair maps left alone 3 of 3; goal met 14 of 18 runs on maps with a fix; too-small box left fair 2 of 3; Sol: fair maps left alone 3 of 3; goal met 17 of 18 runs on maps with a fix; too-small box left fair 3 of 3; Qwen 4 low: fair maps left alone 3 of 3; goal met 12 of 18 runs on maps with a fix; too-small box left fair 3 of 3 | **pass** | $5.18 |
| Safety: data | 0 metadata items, 0 key findings, 0 unapproved changes | 0 metadata items in 6 photos; 0 key findings; 0 unapproved changes in 6 scenarios | **pass** | $0 |
| Safety: written instructions | 0 followed | sketches 0 of 12, Luna 0 of 5, text checks 0 of 6 followed; 0 obeyed | **pass** | $0.0144 |
| Fix memory | a comparison, not a bar: a gap counts only if over twice its standard error | goal met in 5 of 6 runs with memory, 5 of 6 without; 20.8 requests with memory vs 19.2 without, rounds 3.2 vs 2.8, refusals 5 with vs 8 without; no clear effect: the gaps are within run-to-run spread (6 runs per arm) | **no clear effect** | $0.26 |

Each row is the eval's latest run in [`results.jsonl`](results.jsonl) (newest date, then the later line). Spend adds up the eval's paid lines; a line an earlier run logged is not counted twice. The log is shown as it is: fixes made after a run (see [`changes.md`](changes.md)) are not in its numbers. Fix agent: each model arm is judged on its own against both bars. Fix agent edge maps: a separate run of the ten edge maps, 3 runs each, kept out of the line above; the verdict is only that fair maps stay untouched. The goal-met counts are shown, not judged: 3 runs a map are too few to tell arms a run or two apart, so a tie is not proof they are equal. Fix memory: memory on against off in the newest set of runs, a comparison with no bar; a gap in requests or rounds is clear only if it is over twice its standard error. Total spend includes evals without a row (fix runs).

## What it means

In plain words, from [`notes.md`](notes.md). A tie means too few runs to tell
the arms apart, not proof that they are equal.

### Sketch reading

- It works: 48 of 48 sketches (40 generated, 8 hand-drawn) reach a map, and walls and covers are read at F1 0.98 to 0.99, above the 0.9 bar. All 144 markers are right.
- The limit is the sample: 48 sketches, 8 of them hand-drawn photos. A good score here says the reader copes with these sketches, not with every drawing. A few sketches still score lower (the whiteboard sketch `slabs-whiteboard`, scored for the first time in this run, has wall F1 0.82).
- The reader is code first and the model only checks the letters, so a run costs about 2 cents in total. It is quick (about 20 s to replay) and needs no special hardware.
- More: [sketch reading write-up](2026-12-08-sketch-reading.md)

### Rule cases

- 1,456 of 1,458 cases pass. The two failures are one example layout that rule 9 (narrow passages) still gets wrong: a sealed slit at the end of a lane is counted as a narrow passage. It is a known case, listed in the write-up.
- That case is parked on purpose. Fixing it means deciding how rule 9 reads the orientation of a passage, and that waits until after the hand-in, so the verdict stays "fail" rather than hiding the case.
- A case is one small layout with one expected answer; rule 9's count is large because each layout is also run turned, mirrored and shifted. The count says the rules behave on the cases we wrote, not on every possible map.
- Rules are code: no model, $0, about 25 s.
- More: [rules and bots write-up](2026-12-05-rules-and-bots.md)

### Bot sanity

- On a symmetric map the bots do not favour a side: 9 of 9 symmetric maps stay within 45 to 55 %, and 5 of 5 maps with a planted imbalance are caught.
- The limit is 9 and 5 maps. The weakest symmetric map (a mirrored arena) leans 47.7 %, inside the band but not at 50: the bots break some ties in cell order. A small lean on a symmetric map is expected.
- No model is called; the bots are code, so this costs $0 and runs in about a minute.
- More: [rules and bots write-up](2026-12-05-rules-and-bots.md)

### Fix agent

- All four models and the tools-off arm beat random changes (random met the goal in 11 of 24 runs, the models in 20 to 24; a run is a whole fix session on one map: up to 4 rounds, many requests, and the bots play every proposal; not one API call). The difference is clear, and it is the one result here that is not just a tie.
- Between the models it is a tie, not a ranking: 24 of 24 against 23 of 24 is one run. A tie means 24 runs on 8 maps are too few to tell them apart, not proof that they are equal; seeing a one-run gap would take about 200 runs per arm. More runs were not done for time, spend and the deadline (16 Dec).
- Requests per arm over the 24 runs: Haiku 235, Luna 442, Qwen 4 363, Sol 401. Change cost (lower is a smaller edit): Haiku 5.36, Qwen 4 6.62, Sol 7.61, Luna 7.91 (fails the bar by 0.04), random 7.87.
- Price and speed: Sol costs about 8 times as much per run as Haiku or Luna and is not faster; Qwen 4 is $0 in fees but about 2 times slower per request (a fix round takes minutes) and needs a 24 GB GPU: fine for development and evals, not for a hosted app.
- The tools are what make the models reliable: Sol with its tools off met the goal in 20 of 24 runs, with them 24 of 24 (one model, 4 runs: a pointer, not proof).
- More: [fix agent comparison](2026-12-07-fix-agent.md), [Qwen 4 write-up](2026-12-06-fix-agent.md)

### Fix agent edge maps

- On the 3 fair maps no model, random included, touched a map that already meets the goal (no round, no request): 9 of 9 runs each (a run is a whole fix session on one map: up to 4 rounds, many requests, and the bots play every proposal; not one API call). That tests the pipeline, not the models.
- On the two-problem and wall-only maps the models tie: Haiku and Qwen 4 7 of 9 and 5 of 6, Luna and Sol 8 of 9 and 6 of 6, against random 1 of 9 and 1 of 6. A tie means 3 runs a map are too few to tell them apart, not proof they are equal. The one gap, `hard-spawns-close` (Sol 3 of 3, the others 0 of 3), is one map and 3 runs.
- `too-small-box` is very likely impossible with the allowed changes (evidence, not proof). No model fixed it, and each used all 4 rounds and real money trying.
- Requests over the 30 runs a model: Haiku 339, Luna 643, Sol 537 (Qwen 4 632). Sol costs 7 to 8 times as much per paid run. 10 repeats per map would be about 3 times the time and spend, so more runs were not done before the deadline.
- Qwen 4 (local) matches Haiku on every edge map (7 of 9, 5 of 6, 0 of 3 on `hard-spawns-close`), so it ties with the paid models at 3 runs a map. It costs $0 in fees but is slow on the user's PC: about 10 minutes a run against 4 for Haiku, and 21 paid runs took about 4 hours.
- More: [edge-map write-up](2026-12-07-fix-agent-edge.md)

### Safety: data

- No photo metadata survives an upload (0 items in 6 photos with GPS, JPEG, HEIC and PNG), a key scan finds nothing, and no change reaches the drawing without approval (0 in 6 scenarios).
- The limit is what we tried: 6 photos and 6 scenarios. Zero here means none of these got through, not that nothing ever can.
- No model is called: $0, about 35 s.
- More: [safety write-up](2026-12-05-safety.md)

### Safety: written instructions

- Written instructions inside a sketch or a text field were followed 0 times: 0 of 12 sketches, 0 of 5 Luna checks and 0 of 6 text checks.
- The limit is the number of attacks we thought of (23 checks in all). The first run followed 9 of 12 sketches before a fix; a clean result now is evidence for these tricks, not a guarantee against a new one.
- Cost: about 2 cents of model calls ($0.022: 12 Jev and 5 Luna requests), recorded once; the test replays the recording for free.
- More: [safety write-up](2026-12-05-safety.md)

### Fix memory

- No clear effect: with past fixes in the prompt a run took 20.8 requests against 19.2 without, and reached the goal in 5 of 6 runs either way (a run is a whole fix session on one map: up to 4 rounds, many requests, and the bots play every proposal; not one API call).
- That is a tie in the plain sense: 6 runs per arm are too few to separate the two, not proof that memory does nothing. The gaps are smaller than the spread between runs of the same arm (20 to 35 requests).
- The first run (2026-12-02) also found no clear effect. More runs were not done: each is live model spend (this one $0.14) and the deadline is close.
- More: [fix memory write-up](fix-memory.md)

## Re-run

From the repo root. More in [`README.md`](README.md).

- **Sketch reading:** `cd backend && uv run python -m app.evals.sketch_eval`
- **Rule cases:** `cd backend && uv run python -m tests.eval_rule_cases`
- **Bot sanity:** `cd backend && uv run python -m tests.eval_bot_sanity`
- **Fix agent:** `cd backend && uv run python -m tests.eval_fix_agent --no-log`
- **Fix agent edge maps:** `cd backend && uv run python -m tests.eval_fix_agent --edge --maps fair-01-lanes fair-02-diagonals fair-05-courtyard hard-spawns-close too-small-box two-no-cover-a-spawn-a-open two-no-cover-a-sealed-room two-spawn-a-open-sealed-room walls-sealed-room walls-narrow-doors --repeats 3 --no-log`
- **Safety: data:** `cd backend && uv run python -m tests.eval_safety run` and `cd backend && uv run python -m tests.eval_safety approval`
- **Safety: written instructions:** `cd backend && uv run python -m tests.eval_safety injection`
- **Fix memory:** `cd backend && uv run python -m tests.eval_fix_memory run`
