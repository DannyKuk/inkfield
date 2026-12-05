# Eval maps (hand-drawn)

Eight maps the user copies by hand; each `*.layout.json` is the answer key for the sketch-reading eval. The three planted maps also serve the rules/bots and fix-agent evals. Sheets to print: [`docs/evals/sheets/`](../../../../docs/evals/sheets/) (one A4 page per map, plus `guide.png`).

| Map | What it tests | Planted cause |
|---|---|---|
| 01-lanes | straight walls, open wall ends, low and full cover | fair (mirror) |
| 02-diagonals | slanted walls, one leaning on the outline; spawns in opposite corners | fair (half turn) |
| 03-rooms | a room on each side, walls joined to the outline; a 2.2 m crate in each door leaves a 1.3 m narrow way beside it | fair (mirror) |
| 04-cut-corners | an eight-sided outline, a bent wall | fair (half turn) |
| 05-courtyard | X in a walled square with four 6 m openings | fair (half turn) |
| 06-no-cover-a | low cover on one side only | A's three low covers removed |
| 07-x-near-b | slanted walls, X off the middle | X moved 15 m, to beside B's lower way out |
| 08-spawn-a-open | spawn screens with low cover at their ends | spawn A moved 12 m out in front of its screen, into the open |

Every map is 80.5 x 60.5 m with the outline 6 m inside, built from a symmetric half; a planted map is its fair base plus that one change (both in `scripts/make_eval_maps.py`). Kept clear of the reader's and the scorer's limits: low covers 2.2-5 m (a smaller box drawn with a 1.5 mm pen reads as a letter, so the guide asks for lines 1 mm or thinner), full 12 m; open wall ends at least 6 m from any wall they don't join; every opening rule 9's gap finder sees (under 4 m clear of the wall thickness) at least 3.5 m clear, so two 0.5 m slips still leave 2 m, except 03's planned narrow ways (1.3 m: a 0.5 m slip either way stays narrow); markers at least 3 m from anything; no wall piece shorter than 8 m (a short one reads as a letter). `tests/test_eval_maps.py` checks all of it, plus symmetry, the must rules and that each planted change stays within a fix's 16 m move cap.

## Rules and bots (2026-12-05; 01, 03, 05 and 08 re-measured after their fix)

The playtest stage's own run (4 x 1000 rounds per side, seeds 0-3) and the check stage's rules; "outside" = the 95 % interval of spawn A's share lies outside 45-55 %. Rerun: `cd backend && uv run python -m scripts.measure_eval_maps` (about 15 min of every core: run it alone).

| Map | Must rules failing | Suggest failing | A as laid out % | A swapped % | Spawn A side % | 95 % interval | Outside |
|---|---|---|---|---|---|---|---|
| 01-lanes | none | 8 | 48.4 | 51.3 | 48.5 | 47.4-49.6 | no |
| 02-diagonals | none | 7, 8 | 52.6 | 50.7 | 50.9 | 49.8-52.0 | no |
| 03-rooms | none | 8 | 50.3 | 49.3 | 50.5 | 49.4-51.6 | no |
| 04-cut-corners | none | 8 | 50.5 | 49.5 | 50.5 | 49.4-51.6 | no |
| 05-courtyard | none | 8 | 49.9 | 50.0 | 50.0 | 48.9-51.1 | no |
| 06 base | none | 8 | 49.9 | 49.8 | 50.1 | 49.0-51.2 | no |
| **06-no-cover-a** | none | 7, 8 | 16.8 | 82.0 | **17.4** | 16.6-18.3 | **yes** |
| 07 base | none | 8 | 51.8 | 50.2 | 50.8 | 49.7-51.9 | no |
| **07-x-near-b** | none | 8, 11 | 42.4 | 57.6 | **42.4** | 41.3-43.5 | **yes** |
| 08 base | none | 8 | 49.9 | 47.9 | 51.0 | 49.9-52.1 | no |
| **08-spawn-a-open** | **1, 3, 5** | 7, 8, 11 | 18.7 | 79.7 | **19.5** | 18.7-20.4 | **yes** |

- Fair maps and bases: all three shares within 47.9-52.6 %, every must rule passes.
- 06, 07 and 08: the bots catch the plant (base about 50 % → 17 %, 42 % and 20 %). In these maps most kills happen where each team comes out from behind its screen, so cover there decides; with X moved straight toward B (12-16 m, to (52-56, 30)) the share stayed inside 45-55 % in quick 400-500-round runs, so X sits beside B's lower way out.
- 08: the rules catch it too (1 spawns too close, 3 spawn camping, 5 X seen from spawn A). Spawn A stands 12 m in front of its screen, so its team meets B's in the open middle while B's still stands at the low cover by its screen's ends. With bent screens (ends turned back) the open spawn won instead (54-75 % in quick 300-round runs); in a bent variant of this base B's losses sat behind its own screen, so A's team reached the middle first.
