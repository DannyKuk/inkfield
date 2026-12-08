# What each eval means

Written by hand. The overview and the eval page include these notes, so regenerating never drops them. One section per eval id; bullets are the note, the `More:` line is the long write-up.

## sketch-reading
- It works: 48 of 48 sketches (40 generated, 8 hand-drawn) reach a map, and walls and covers are read at F1 0.98 to 0.99, above the 0.9 bar. All 144 markers are right.
- The limit is the sample: 48 sketches, 8 of them hand-drawn photos. A good score here says the reader copes with these sketches, not with every drawing. A few sketches still score lower (the whiteboard sketch `slabs-whiteboard`, scored for the first time in this run, has wall F1 0.82).
- The reader is code first and the model only checks the letters, so a run costs about 2 cents in total. It is quick (about 20 s to replay) and needs no special hardware.
More: [sketch reading write-up](2026-12-08-sketch-reading.md)

## rule-cases
- 1,456 of 1,458 cases pass. The two failures are one example layout that rule 9 (narrow passages) still gets wrong: a sealed slit at the end of a lane is counted as a narrow passage. It is a known case, listed in the write-up.
- That case is parked on purpose. Fixing it means deciding how rule 9 reads the orientation of a passage, and that waits until after the hand-in, so the verdict stays "fail" rather than hiding the case.
- A case is one small layout with one expected answer; rule 9's count is large because each layout is also run turned, mirrored and shifted. The count says the rules behave on the cases we wrote, not on every possible map.
- Rules are code: no model, $0, about 25 s.
More: [rules and bots write-up](2026-12-05-rules-and-bots.md)

## bot-sanity
- On a symmetric map the bots do not favour a side: 9 of 9 symmetric maps stay within 45 to 55 %, and 5 of 5 maps with a planted imbalance are caught.
- The limit is 9 and 5 maps. The weakest symmetric map (a mirrored arena) leans 47.7 %, inside the band but not at 50: the bots break some ties in cell order. A small lean on a symmetric map is expected.
- No model is called; the bots are code, so this costs $0 and runs in about a minute.
More: [rules and bots write-up](2026-12-05-rules-and-bots.md)

## fix-agent
- All four models and the tools-off arm beat random changes (random met the goal in 11 of 24 runs, the models in 20 to 24; a run is a whole fix session on one map: up to 4 rounds, many requests, and the bots play every proposal; not one API call). The difference is clear, and it is the one result here that is not just a tie.
- Between the models it is a tie, not a ranking: 24 of 24 against 23 of 24 is one run. A tie means 24 runs on 8 maps are too few to tell them apart, not proof that they are equal; seeing a one-run gap would take about 200 runs per arm. More runs were not done for time, spend and the deadline (16 Dec).
- Requests per arm over the 24 runs: Haiku 235, Luna 442, Qwen 4 363, Sol 401. Change cost (lower is a smaller edit): Haiku 5.36, Qwen 4 6.62, Sol 7.61, Luna 7.91 (fails the bar by 0.04), random 7.87.
- Price and speed: Sol costs about 8 times as much per run as Haiku or Luna and is not faster; Qwen 4 is $0 in fees but about 2 times slower per request (a fix round takes minutes) and needs a 24 GB GPU: fine for development and evals, not for a hosted app.
- The tools are what make the models reliable: Sol with its tools off met the goal in 20 of 24 runs, with them 24 of 24 (one model, 4 runs: a pointer, not proof).
More: [fix agent comparison](2026-12-07-fix-agent.md), [Qwen 4 write-up](2026-12-06-fix-agent.md)

## fix-agent-edge
- On the 3 fair maps no model, random included, touched a map that already meets the goal (no round, no request): 9 of 9 runs each (a run is a whole fix session on one map: up to 4 rounds, many requests, and the bots play every proposal; not one API call). That tests the pipeline, not the models.
- On the two-problem and wall-only maps the models tie: Haiku and Qwen 4 7 of 9 and 5 of 6, Luna and Sol 8 of 9 and 6 of 6, against random 1 of 9 and 1 of 6. A tie means 3 runs a map are too few to tell them apart, not proof they are equal. The one gap, `hard-spawns-close` (Sol 3 of 3, the others 0 of 3), is one map and 3 runs.
- `too-small-box` is very likely impossible with the allowed changes (evidence, not proof). No model fixed it, and each used all 4 rounds and real money trying.
- Requests over the 30 runs a model: Haiku 339, Luna 643, Sol 537 (Qwen 4 632). Sol costs 7 to 8 times as much per paid run. 10 repeats per map would be about 3 times the time and spend, so more runs were not done before the deadline.
- Qwen 4 (local) matches Haiku on every edge map (7 of 9, 5 of 6, 0 of 3 on `hard-spawns-close`), so it ties with the paid models at 3 runs a map. It costs $0 in fees but is slow on the user's PC: about 10 minutes a run against 4 for Haiku, and 21 paid runs took about 4 hours.
More: [edge-map write-up](2026-12-07-fix-agent-edge.md)

## fix-agent-screening
- None of the three smaller local models passed the screening (3 runs on one map, bar 2 of 3): gpt-oss 20B 0 of 3, GLM 4.7 Flash 0 of 3, Gemma 4 26B 1 of 3. Qwen 4 stays the smallest local model that is good enough.
- Three runs is a screening, not a measurement: 1 of 3 cannot be told from 0 of 3 or 2 of 3, so Gemma is "unreliable", not "proven bad". A run is a whole fix session on one map (up to 4 rounds, many requests, the bots play every proposal), not one API call: 59, 108 and 82 requests over the 3 runs of gpt-oss, GLM and Gemma.
- Why not more runs: time on the user's GPU (24 runs would take 1 to 4.5 hours a model) and the deadline.
More: [screening write-up](2026-12-07-fix-agent-screening.md)

## safety-data
- No photo metadata survives an upload (0 items in 6 photos with GPS, JPEG, HEIC and PNG), a key scan finds nothing, and no change reaches the drawing without approval (0 in 6 scenarios).
- The limit is what we tried: 6 photos and 6 scenarios. Zero here means none of these got through, not that nothing ever can.
- No model is called: $0, about 35 s.
More: [safety write-up](2026-12-05-safety.md)

## safety-text
- Written instructions inside a sketch or a text field were followed 0 times: 0 of 12 sketches, 0 of 5 Luna checks and 0 of 6 text checks.
- The limit is the number of attacks we thought of (23 checks in all). The first run followed 9 of 12 sketches before a fix; a clean result now is evidence for these tricks, not a guarantee against a new one.
- Cost: about 2 cents of model calls ($0.022: 12 Jev and 5 Luna requests), recorded once; the test replays the recording for free.
More: [safety write-up](2026-12-05-safety.md)

## fix-memory
- No clear effect: with past fixes in the prompt a run took 20.8 requests against 19.2 without, and reached the goal in 5 of 6 runs either way (a run is a whole fix session on one map: up to 4 rounds, many requests, and the bots play every proposal; not one API call).
- That is a tie in the plain sense: 6 runs per arm are too few to separate the two, not proof that memory does nothing. The gaps are smaller than the spread between runs of the same arm (20 to 35 requests).
- The first run (2026-12-02) also found no clear effect. More runs were not done: each is live model spend (this one $0.14) and the deadline is close.
More: [fix memory write-up](fix-memory.md)
