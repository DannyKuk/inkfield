# Luna's fix rounds on three maps (2026-11-27)

Whole runs with real Luna answers, recorded once and replayed in `backend/tests/test_fix_runs_recorded.py`. Each round the best card is approved (no round had a lone card), then the map is checked and played again with the graph's seeds, also after a round with no card (the graph now skips that replay); the run stops when the goal is met or round 4 ends. Bots at the configured 1000 rounds per side.

Shares are team A's wins: as laid out / sides swapped / spawn A pooled. Gap = the worst share's distance from 50%. Fair = all three in 45–55%.

| Map | Round | Approved (cards shown) | Failing must rules | Shares % | Gap | Requests, spend |
|---|---|---|---|---|---|---|
| Paper sample | start | | 1, 2, 3, 5, 9 | 53.9 / 48.8 / 52.5 | 3.9 | |
| | 1 spawns | Move spawn B 10.3 m right and 5.3 m down (3) | 3, 9 | 48.3 / 48.6 / 49.9 | 1.7 | 9, $0.0049 |
| | 2 objective | none: no safe change | 3, 9 | 46.7 / 49.7 / 48.5 | 3.3 | 9, $0.0057 |
| | 3 obstacles | Shrink cover 1 to 50% (3) | 3 | 46.1 / 50.1 / 48.0 | 3.9 | 11, $0.0056 |
| | 4 structure | Add a 2.6 m wall (2) | 3 | 53.0 / 50.3 / 51.3 | 3.0 | 6, $0.0064 |
| No cover on A's side (60 × 40 m) | start | | none | 15.3 / 82.9 / 16.2 | 34.7 | |
| | 1 spawns | none: no safe change | none | 16.8 / 83.0 / 16.9 | 33.2 | 6, $0.0044 |
| | 2 objective | none: no safe change | none | 15.3 / 83.0 / 16.2 | 34.7 | 7, $0.0044 |
| | 3 obstacles | Add a full cover 1 x 1 m (3) | none | 20.2 / 80.0 / 20.1 | 30.0 | 7, $0.0053 |
| | 4 structure | Remove covers 2, 3 and 6 (3) | none | 41.3 / 57.0 / 42.2 | 8.7 | 6, $0.0074 |
| X closer to B (60 × 40 m) | start | | none | 25.3 / 74.2 / 25.6 | 24.7 | |
| | 1 spawns | Move spawn B 1 m left and 3 m up (3) | none | 34.9 / 68.1 / 33.4 | 18.1 | 12, $0.0066 |
| | 2 objective | Move X 10.5 m left and 3 m up (2) | none | 53.5 / 49.9 / 51.8 | 3.5 | 7, $0.0047 |

Total: 80 requests, **$0.0553** (paper $0.0226, no cover $0.0215, X closer $0.0113).

**Results**
- Paper sample: round 1 alone hides the spawns from each other (rules 1, 2, 5 fixed) and keeps the play fair; round 3 fixes rule 9 without touching a wall. Rule 3 (spawn camping) is still failing after round 4.
- X closer to B: fair after round 2, by moving X 11 m towards the middle.
- No cover on A's side: much fairer (gap 34.7 → 8.7), but only in round 4, by removing three of B's covers. In round 3 Luna added a 1 m full cover instead of low cover for A, so the planted cause was not fixed directly.

**What Luna did that surprised us**
- Spawns moved to exactly 2 m from a wall's centre line, so 1.8 m from its face: refused by the 2 m clearance (the first recording's three proposals failed this check too). The prompt could say the distance is to the wall face, 2.2 m from the line in the map text.
- On the cover map it tried spawn moves of 1–2 m and X moves along the centre line, which change little when cover decides the play.
- Call 2 sometimes repeats a proposal from call 1; the bots don't play the same layout twice.
- Two round 3 cards on the paper sample have the same label: the label doesn't say where the new cover goes.

The planted maps are `backend/tests/fixtures/planted-*.layout.json`. On the cover map the four low covers at x = 46 m, near spawn B, decide: without them the gap is 3.0 (fair), without the four at x = 41 m it stays 34.8. Removing covers 2, 3 and 6 alone gives 14.7, so round 4's 8.7 also owes something to round 3's cover (round 1 seeds, measured with the bots only). Replay: `scripts/test.sh -m recorded_runs` (about 2.5 min; left out of the default run, and run before a push only when the branch touches what they depend on, see [CI](../decisions/ci.md)). Recording: `MODEL_MODE=record uv run python -m tests.record_fix_runs <map> <spent so far>` (in `backend/`; requests already recorded are replayed, so a rerun pays only for new ones).
