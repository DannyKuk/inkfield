# Rules and bots (2026-12-05)

Rule cases: 1,409 of 1,411 pass; the 2 that fail are one row rule 9 still gets wrong (known, listed below). Bot sanity: every symmetric map is inside 45-55 % and every planted imbalance is caught, except that the samples' mirrored versions are not defined yet.

Results are lines in [`results.jsonl`](results.jsonl) (run `rule-cases-2026-12-05`); design and bars: [`decisions/evals.md`](../decisions/evals.md).

## Rule cases

Re-run: `cd backend && uv run python -m tests.eval_rule_cases` (about 25 s; add `--no-log` to only print). It runs the rules' example-layout tests once and counts passes per rule. No model is called.

A case is one pytest item that builds a small layout and checks a rule's answer. Rule 9's count is large because each of its example layouts is also run turned, reversed, shifted and with float noise, and each run is one item. Tests of the parts under the rules (grid, sight, noise), of the registry and config, and of speed are not cases. Known-wrong rows (strict xfail in the suite) run as ordinary tests here, so they count as failed; the suite itself calls them expected failures.

| Rule | Cases | Pass |
|---|---|---|
| 1 spawns far apart | 5 | 5 |
| 2 spawns can't see each other | 3 | 3 |
| 3 no spawn camping | 8 | 8 |
| 4 X has cover | 10 | 10 |
| 5 X not visible from a spawn | 3 | 3 |
| 6 two routes to X | 12 | 12 |
| 7 no long open crossings | 7 | 7 |
| 8 no extreme sightlines (and the duel across X) | 62 | 62 |
| 9 passages wide enough | 1,281 | 1,279 |
| 10 no sealed areas | 14 | 14 |
| 11 similar timing to X | 6 | 6 |

**Failing:** rule 9, row `sealed-slit-into-strip-lane` (`tests/rule9_cases.py`, `MAIN_WRONG`): across a lane 2 m or longer a gap is never a nook, so the pocket at the lane's closed end still counts as a narrow passage. It shows as 2 failed items (the row itself and its float-noise run). The bar "every case passes" is therefore not met for rule 9.

Rules 1, 2, 5 and 11 have only 3 to 6 cases each, so a pass count there says little.

## Bot sanity

Bots at the app's own counts (4 x 1000 rounds per side, seeds 0-3), 14 maps: all 9 symmetric maps stay inside 45-55 % on all three shares, and all 5 planted imbalances have a 95 % interval far outside 45-55 %. One part is not done: mirrored versions of the three asymmetric samples (see Open question).

Re-run: `cd backend && uv run python -m tests.eval_bot_sanity [--maps NAME ...]` (about 2 min per map, every core; run it alone, or through the heavy-job lock; `--list` names the cases). Every share and its Wilson 95 % interval is one line per metric in [`results.jsonl`](results.jsonl) (run `bot-sanity-2026-12-05`). No model is called.

Bars: a symmetric map counts as met when the share of team A as laid out, with the sides swapped, and on the spawn A side (both pooled) all lie in 45-55 %. A planted map is caught when the 95 % interval of the spawn A side's share lies wholly outside 45-55 %.

| Map | Kind | A as laid out % | A swapped % | Spawn A side % | 95 % interval | Bar |
|---|---|---|---|---|---|---|
| mirrored-arena (the bots' own test map) | symmetric | 46.9 | 51.4 | 47.7 | 46.6-48.8 | met |
| 01-lanes | symmetric | 48.4 | 51.3 | 48.5 | 47.4-49.6 | met |
| 02-diagonals | symmetric | 52.6 | 50.7 | 50.9 | 49.8-52.0 | met |
| 03-rooms | symmetric | 50.3 | 49.3 | 50.5 | 49.4-51.6 | met |
| 04-cut-corners | symmetric | 50.5 | 49.5 | 50.5 | 49.4-51.6 | met |
| 05-courtyard | symmetric | 49.9 | 50.0 | 50.0 | 48.9-51.1 | met |
| 06-no-cover-a-base | symmetric | 49.9 | 49.8 | 50.1 | 49.0-51.2 | met |
| 07-x-near-b-base | symmetric | 51.8 | 50.2 | 50.8 | 49.7-51.9 | met |
| 08-spawn-a-open-base | symmetric | 49.9 | 47.9 | 51.0 | 49.9-52.1 | met |
| **06-no-cover-a** | planted | 16.8 | 82.0 | 17.4 | 16.6-18.3 | met |
| **07-x-near-b** | planted | 42.4 | 57.6 | 42.4 | 41.3-43.5 | met |
| **08-spawn-a-open** | planted | 18.7 | 79.7 | 19.5 | 18.7-20.4 | met |
| **planted-no-cover-a** (fixture) | planted | 10.5 | 89.0 | 10.8 | 10.1-11.5 | met |
| **planted-x-near-b** (fixture) | planted | 11.6 | 87.0 | 12.3 | 11.6-13.0 | met |

- No bar failed. The weakest symmetric map is the bots' own mirrored-arena: the spawn A side wins 47.7 % (interval 46.6-48.8), inside the band but not around 50. Its earlier test run (2000 + 2000 rounds, seed 0) gave 50.7 %; the bots break some ties in cell order, which is not mirror-invariant, so a small lean on a symmetric map is expected.
- The planted map nearest the band is 07-x-near-b at 42.4 % (interval 41.3-43.5): caught, with 1.5 points to spare.
- 02, 04 and 05 are symmetric by a half turn, not a mirror; 01 and 03 and the three bases are mirrored.

### Open question: mirrored versions of the samples

Not run: the paper, digital and whiteboard samples are not symmetric, so a mirrored version is a new map that has to be defined first (which half is kept, where the axis goes, whether the map is cropped, where X lands). Options, shown on the paper sample (80 x 60 m; A at 18.1, 25.9; B at 46.7, 18.7; X at 44.3, 29.6):

| Option | Result on the paper sample | Cost |
|---|---|---|
| 1. Keep A's half, mirror it left to right about the vertical line midway between the spawns | Axis at x = 32.4 (moved onto a grid cell centre), map cropped to 64.8 m wide; B moves to (46.7, 25.9), 7.2 m from where the user drew it; X moves to the axis, (32.4, 29.6), 11.9 m | Walls and covers crossing the axis are cut; X may land in a wall |
| 2. Same, about the horizontal line between the spawns | Axis at y = 22.3; A's half is the lower 37.7 m, so the map is cropped to 44.6 m high (or grows to 75 m); B moves to (18.1, 18.7), 28.6 m from where it was drawn | Crops 15 m of A's side, or the sheet no longer fits 60 m |
| 3. No symmetric samples: mirrored = the eight eval maps and the bots' test map only (as run here) | Nothing to define | Samples are only tested through their planted-style maps |
