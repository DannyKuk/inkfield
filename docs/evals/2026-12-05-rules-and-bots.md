# Rules and bots (2026-12-05)

Rule cases: 1,456 of 1,458 pass; the 2 that fail are one row rule 9 still gets wrong (known, listed below). Bot sanity: every symmetric map is inside 45-55 % and every planted imbalance is caught; the samples are left out (see Bot sanity).

Results are lines in [`results.jsonl`](results.jsonl) (run `rule-cases-2026-12-05-145031`, the latest; `rule-cases-2026-12-05` left out the sight tests that check rules 2, 3 and 5, and `rule-cases-2026-12-05-142905` was run from code not yet committed, so its commit doesn't reproduce it); design and bars: [`decisions/evals.md`](../decisions/evals.md).

## Rule cases

Re-run: `cd backend && uv run python -m tests.eval_rule_cases` (about 25 s; add `--no-log` to only print). It runs the rules' example-layout tests once and counts passes per rule. No model is called.

A case is one pytest item that builds a small layout and checks a rule's answer. Rule 9's count is large because each of its example layouts is also run turned, reversed, shifted and with float noise, and each run is one item. Tests of the parts under the rules (grid, sight, noise helpers), of the registry and config, and of speed are not cases; the two sight tests that check a rule's real answer (a flush marker read as one a millimetre off, and the float-noise runs) count for each rule they run (2 and 5; 2, 3 and 5). Known-wrong rows (strict xfail in the suite) run as ordinary tests here, so they count as failed; the suite itself calls them expected failures.

| Rule | Cases | Pass |
|---|---|---|
| 1 spawns far apart | 5 | 5 |
| 2 spawns can't see each other | 19 | 19 |
| 3 no spawn camping | 23 | 23 |
| 4 X has cover | 10 | 10 |
| 5 X not visible from a spawn | 19 | 19 |
| 6 two routes to X | 12 | 12 |
| 7 no long open crossings | 7 | 7 |
| 8 no extreme sightlines (and the duel across X) | 62 | 62 |
| 9 passages wide enough | 1,281 | 1,279 |
| 10 no sealed areas | 14 | 14 |
| 11 similar timing to X | 6 | 6 |

**Failing:** rule 9, row `sealed-slit-into-strip-lane` (`tests/rule9_cases.py`, `MAIN_WRONG`; follow-up [#674](https://github.com/DannyKuk/map-prototyper/issues/674)): across a lane 2 m or longer a gap is never a nook, so the pocket at the lane's closed end still counts as a narrow passage. It shows as 2 failed items (the row itself and its float-noise run). The bar "every case passes" is therefore not met for rule 9.

Rules 1 and 11 have only 5 and 6 cases, so a pass count there says little; most of rules 2, 3 and 5 are the float-noise runs of a few layouts.

## Bot sanity

Bots at the app's own counts (4 x 1000 rounds per side, seeds 0-3), 14 maps: all 9 symmetric maps stay inside 45-55 % on all three shares, and all 5 planted imbalances have a 95 % interval far outside 45-55 %.

Re-run: `cd backend && uv run python -m tests.eval_bot_sanity [--maps NAME ...]` (about 3 s per map, under a minute for all 14, every core; run it alone, or through the heavy-job lock; `--list` names the cases; each run gets its own id with the time, so give a split run the same `--run-id`). Every share and its Wilson 95 % interval is one line per metric in [`results.jsonl`](results.jsonl) (run `bot-sanity-2026-12-05`). No model is called.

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

### Samples left out

The paper, digital and whiteboard samples are lopsided, so they are not part of this eval (decision, 2026-12-05). The mirrored maps are the eval maps, the planted maps' fair bases and the bots' mirrored test map.
