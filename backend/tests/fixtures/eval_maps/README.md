# Eval maps (hand-drawn)

Eight maps the user copies by hand; each `*.layout.json` is the answer key for the sketch-reading eval. The three planted maps also serve the rules/bots and fix-agent evals. Sheets to print: [`docs/evals/sheets/`](../../../../docs/evals/sheets/) (one A4 page per map, plus `guide.png`).

| Map | What it tests | Planted cause |
|---|---|---|
| 01-lanes | straight walls, open wall ends, low and full cover | fair (mirror) |
| 02-diagonals | slanted walls, one leaning on the outline; spawns in opposite corners | fair (half turn) |
| 03-rooms | a room with a 6 m door on each side, walls joined to the outline | fair (mirror) |
| 04-cut-corners | an eight-sided outline, a bent wall | fair (half turn) |
| 05-courtyard | X in a walled square with four 6 m openings | fair (half turn) |
| 06-no-cover-a | low cover on one side only | A's three low covers removed |
| 07-x-near-b | slanted walls, X off the middle | X moved 15 m, to beside B's lower way out |
| 08-spawn-a-open | bent spawn screens | spawn A moved 15 m out from behind its screen |

Every map is 80.5 x 60.5 m with the outline 6 m inside, built from a symmetric half; a planted map is its fair base plus that one change (both in `scripts/make_eval_maps.py`). Kept clear of the reader's and the scorer's limits: low covers 3-5 m, full 12 m; open ends and gaps at least 6 m from any wall they don't join; covers and markers at least 3 m from anything; no wall piece shorter than 8 m (a short one reads as a letter). `tests/test_eval_maps.py` checks all of it, plus symmetry, the must rules and that each planted change stays within a fix's 16 m move cap.

## Rules and bots (2026-12-05)

The playtest stage's own run (4 x 1000 rounds per side, seeds 0-3) and the check stage's rules; "outside" = the 95 % interval of spawn A's share lies outside 45-55 %. Rerun: `cd backend && uv run python -m scripts.measure_eval_maps` (about 15 min of every core: run it alone).

| Map | Must rules failing | Suggest failing | A as laid out % | A swapped % | Spawn A side % | 95 % interval | Outside |
|---|---|---|---|---|---|---|---|
| 01-lanes | none | 8 | 48.8 | 51.6 | 48.6 | 47.5-49.7 | no |
| 02-diagonals | none | 7, 8 | 52.6 | 50.7 | 50.9 | 49.8-52.0 | no |
| 03-rooms | none | 8 | 50.2 | 49.0 | 50.6 | 49.5-51.7 | no |
| 04-cut-corners | none | 8 | 50.5 | 49.5 | 50.5 | 49.4-51.6 | no |
| 05-courtyard | none | 8 | 49.5 | 50.3 | 49.6 | 48.5-50.7 | no |
| 06 base | none | 8 | 49.9 | 49.8 | 50.1 | 49.0-51.2 | no |
| **06-no-cover-a** | none | 7, 8 | 16.8 | 82.0 | **17.4** | 16.6-18.3 | **yes** |
| 07 base | none | 8 | 51.8 | 50.2 | 50.8 | 49.7-51.9 | no |
| **07-x-near-b** | none | 8, 11 | 42.4 | 57.6 | **42.4** | 41.3-43.5 | **yes** |
| 08 base | none | 7, 8 | 50.5 | 50.4 | 50.0 | 48.9-51.1 | no |
| **08-spawn-a-open** | **3, 5** | 7, 8, 11 | 53.1 | 44.8 | 54.2 | 53.1-55.3 | no |

- Fair maps and bases: all three shares within 48.6-52.6 %, every must rule passes.
- 06 and 07: the bots catch the plant (base about 50 % → 17 % and 42 %). In these maps most kills happen where each team comes out from behind its screen, so cover there decides; with X moved straight toward B (12-16 m, to (52-56, 30)) the share stayed inside 45-55 % in quick 400-500-round runs, so X sits beside B's lower way out.
- 08: the rules catch it (3 spawn camping, 5 X seen from spawn A); the bots only lean (54.2 %, interval up to 55.3 %; A swapped 44.8 %, so the app calls it unfair, but the pooled interval is not outside the band).
