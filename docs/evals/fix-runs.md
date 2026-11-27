# Luna's fix rounds on three maps (2026-11-27)

Whole runs through the graph with real Luna answers, recorded once and replayed in `backend/tests/test_fix_runs_recorded.py`: the real check, playtest and fix-round stages, each round's best card approved and a round without a card skipped, as a user would. After a skip the graph plays nothing again, so that row repeats the numbers before it. The run ends when the goal is met, round 4 ends, or it is stopped. Bots at the configured 1000 rounds per side.

Shares are team A's wins: as laid out / sides swapped / spawn A pooled. Gap = the worst share's distance from 50%. Fair = all three in 45–55%.

| Map | Round | Approved (cards shown) | Failing must rules | Shares % | Gap | Requests, spend |
|---|---|---|---|---|---|---|
| Paper sample | start | | 1, 2, 3, 5, 9 | 53.9 / 48.8 / 52.5 | 3.9 | |
| | 1 spawns | Move spawn B 10.3 m right and 5.3 m down (3) | 3, 9 | 48.3 / 48.6 / 49.9 | 1.7 | 9, $0.0049 |
| | 2 objective | skipped: no safe change | 3, 9 | 48.3 / 48.6 / 49.9 | 1.7 | 9, $0.0057 |
| | 3 obstacles | Add a low cover 2 x 2 m, shrink cover 1 to 50% (3) | 3 | 44.1 / 52.1 / 46.0 | 5.9 | 8, $0.0069 |
| | 4 structure | Add a 4.8 m wall (3) | 3 | 51.4 / 51.4 / 50.0 | 1.4 | 9, $0.0084 |
| No cover on A's side (60 × 40 m) | start | | none | 15.3 / 82.9 / 16.2 | 34.7 | |
| | 1 spawns | skipped: no safe change | none | same | 34.7 | 6, $0.0044 |
| | 2 objective | skipped: no safe change | none | same | 34.7 | 6, $0.0043 |
| | 3 obstacles | stopped: 1 card, Add a full cover 2.4 x 2.4 m | none | same | 34.7 | 9, $0.0055 |
| X closer to B (60 × 40 m) | start | | none | 25.3 / 74.2 / 25.6 | 24.7 | |
| | 1 spawns | Move spawn B 1 m left and 3 m up (3) | none | 34.9 / 68.1 / 33.4 | 18.1 | 12, $0.0066 |
| | 2 objective | Move X 10.5 m left and 3 m up (2) | none | 53.5 / 49.9 / 51.8 | 3.5 | 7, $0.0047 |

**Spend.** First recording (re-playing the map after a skip, which the graph no longer does): paper $0.022569, no cover $0.021473, X closer $0.011286, total $0.055328. Re-recorded through the graph, only the requests that changed: paper rounds 3–4 $0.015341, no cover rounds 2–3 $0.009806, X closer $0 (unchanged), total $0.025147. All recordings: **$0.080475**. The no-cover run was stopped at round 3's question: round 4's worst case ($0.0263) would have passed that step's $0.05 cap, so its round 4 is not recorded.

**Results**
- Paper sample: round 1 hides the spawns from each other (rules 1, 2, 5 fixed), the play stays fair and no wall changes. Round 3 fixes rule 9 without a wall but leaves team A at 44.1% as laid out (fewer failing rules ranks first). Round 4 adds a wall and makes it fair again; rule 3 (spawn camping) still fails, so the scene is built with the note.
- X closer to B: fair after round 2, by moving X 11 m towards the middle.
- No cover on A's side: no change in rounds 1–3; round 3's only card was a full cover, not low cover for A. Not fairer than the start in this recording. (The first recording, which re-played after each skip, reached a gap of 8.7 in round 4 by removing three of B's covers.)

**What Luna did that surprised us**
- Spawns moved to exactly 2 m from a wall's centre line, so 1.8 m from its face: refused by the 2 m clearance (the first recording's three proposals failed this check too). The prompt could say the distance is to the wall face, 2.2 m from the line in the map text.
- On the cover map it tried spawn moves of 1–2 m and X moves along the centre line, which change little when cover decides the play.
- Call 2 sometimes repeats a proposal from call 1; the bots don't play the same layout twice.
- A card's label doesn't say where a new cover goes (first recording: two round 3 cards with the same label).

The planted maps are `backend/tests/fixtures/planted-*.layout.json`. On the cover map the four low covers at x = 46 m, near spawn B, decide: without them the gap is 3.0 (fair), without the four at x = 41 m it stays 34.8. Removing covers 2, 3 and 6 alone gives 14.7 (round 1 seeds, measured with the bots only). Replay: `scripts/test.sh -m recorded_runs` (about 2.5 min; left out of the default run, and run before a push only when the branch touches what they depend on, see [CI](../decisions/ci.md)). Recording: `MODEL_MODE=record uv run python -m tests.record_fix_runs <map> <spent so far> [cap]` (in `backend/`; the graph with the real stages and placeholder scene files; requests already recorded are replayed, so a rerun pays only for new ones).
