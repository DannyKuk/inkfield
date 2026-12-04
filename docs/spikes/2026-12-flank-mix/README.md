# Flankers mix two distinct routes: does the cliff go? (2026-12-04, #648)

**Mostly. Mixing each team's flank route with its distinct alternative (T = 0.07) cuts the largest 0.25 m step on #641's grid from 11.4 to 3.9 points, with 2 of 144 steps at 3 or more instead of 40, so the criterion (no step above 3) is not met alone. Both steps left are real (3.1 and 3.5 at a second seed) and trace to A's long route switching sides of a low cover near X, a 4 m switch the rule treats as one route. The samples move by at most 0.4 points. Stacked with #647's spread it meets the criterion at two seeds: the largest step on the grid is 2.9 and 2.3 points, none at 3 or more (the spread alone: 8.1 and 8.3, with 22 and 24 steps at 3 or more).**

Bots only, no model calls. Prototype (`routes.py`, `play.py`), not the app's bots: production code is unchanged and only imported. Numbers are the spawn_a side's share over both arrangements. Settings are a fix round's re-test (seed 1250, 4000 rounds per side, the 4 placements), as in #641's sweep.

## The rule

- **Island:** a group of cells a bot can neither walk nor see through: a wall, a full cover or ground off the map. Islands are 8-connected (two cells touching at a corner can't be walked between), don't touch the sheet's edge, and are at least **4 m** long (the longer side of the box round their cells). Low cover doesn't count: bots see over it.
- **Distinct:** two routes from a spawn to X are distinct when:
  1. they pass at least one island on different sides (the loop they make goes round it), and
  2. somewhere they are at least **6 m** apart (some point of one is 6 m from every point of the other).
- **Second route:** for each island, the cheapest route on its other side from today's flank lane, under the flank cost. Keep the distinct ones and take the cheapest. If none is left, flank as today.
- **How it's found:**
  - Each island gets a cut from its top cell straight up to the sheet's edge. A route's side of the island is whether it crosses the cut an odd number of times.
  - A distance field on two layers (cell, side) gives the cheapest route on each side exactly.
  - Both routes are walked down the same two-layer field, so a route keeps its lane when the two swap places. Walked this way, today's side gave exactly today's flank lane in all 3992 pairs measured.
- **Mix:** the alternative's share of rounds is 1 / (1 + exp(Δ / T)).
  - Δ is the alternative's extra cost over the cheapest, as a fraction of it. Both costs come from the field, not the walked lanes, which run about 5 % over.
  - Each round, each team draws once from its own generator (the round's seed + 1), and all its flankers take the drawn route.
  - The round's own dice are untouched, so a team with no second route plays today's rounds exactly.

## Cases (`cases.py`, `results/cases*.txt`)

Measured at the 4 placements. T = 0.07 for the shares.

| Case | What the rule finds | Second route |
|---|---|---|
| v2, A: 36 m west of the wall vs 53 m round its east end | the other side of the wall at y ≈ 37: 53.1–53.9 m, 12.4–12.8 m apart, +1.6 to +3.8 % | distinct, share 37–44 % |
| v2, B: round the west vs the east end of the full cover | the other side of the full cover: 9.4–9.7 m apart, +0.9 to +2.7 % | distinct, share 40–47 % |
| Two lines 1–3 m apart in one open area | open ground, a 1 m crate on A's line (`open-crate`): no island | none |
| … the same with a 1 m full-height pillar (`open-pillar`) | the pillar is under 4 m | none |
| … a parallel corridor behind one wall | v3, A, placement 1: the other side of the wall at y ≈ 42, 4.6 m apart, +1.1 % | none (under 6 m) |
| Only one way to X | X in a room with one 4 m door, a crate inside (`one-door`): no island | none: flank as today |
| … the same with a 1.5 m pillar instead of the crate (`one-door-pillar`) | the pillar is under 4 m | none: flank as today |
| Alternative 30 % costlier | paper sample, B: the other side of the wall block east of its spawn, 14.0–14.5 m apart, +27 to +37 % | distinct, share 0.5–2 % |

Why these lines:

- **6 m apart:** the near-copies on v2, v3 and the whiteboard and arena drawings (the other side of one wall in a parallel corridor, or of a crate) run 3.6 to 5.1 m apart; the real alternatives 9.4 m or more. The digital sample's B alternative (5.8–7.1 m, +13 %) straddles the line, but at +13 % it plays in about 13 % of B's rounds.
- **4 m long:** without it, the pillar maps get a second route 12 m apart at +1.0 to +2.7 %. Their flank routes split before the door, north and south of the rush lane, and the pillar only labels the two (`results/cases-hand-built-no-floor.txt`). The smallest island on the measured maps is 6.5 m, so the line changes no pick there.
- **No low cover:** counted as islands with no size line, the crate maps get the same kind of 12 m route (`results/cases-hand-built-no-floor.txt`); the walkthrough maps' crates are 3 to 4 m, right at the size line. On v2 and v3 counting them changes no pick (the 6 m line already drops the 4.3 m crate route, `results/cases-low-cover.txt`).
- **Tried and dropped:** the 6 m measured where the routes pass the island. Near X both routes come close to the island X sits by, so the full cover's real alternative read 1.1 to 3.6 m there (`results/cases-all.txt`).

## The grid (`results/grid.jsonl`, `steps.py`, `table.py`)

X at 0.25 m steps, ±1 m around v2's X; the same grid, seeds and rounds as #641. T = 0 is today's bots, and it reproduces #641's grid exactly.

| T | Largest step | Mean | Steps ≥ 3 points (of 144) | Range | v2 |
|---|---|---|---|---|---|
| today | 11.4 | 1.9 | 40 | 47.0–71.0 | 61.8 |
| 0.02 | 5.2 | 1.4 | 11 | 50.2–70.3 | 61.0 |
| 0.03 | 4.4 | 1.2 | 7 | 51.2–69.2 | 60.8 |
| 0.04 | 3.8 | 1.0 | 2 | 52.5–68.0 | 60.4 |
| 0.05 | 4.1 | 1.0 | 2 | 52.8–67.1 | 60.4 |
| **0.07** | **3.9** | 0.9 | 2 | 53.6–66.3 | 60.4 |
| 0.1 | 3.7 | 0.7 | 1 | 54.2–65.3 | 59.9 |

At T = 0.07 (columns dx, rows dy, y down):

| dy \ dx | −1.00 | −0.75 | −0.50 | −0.25 | 0 | +0.25 | +0.50 | +0.75 | +1.00 |
|---|---|---|---|---|---|---|---|---|---|
| −1.00 | 65.4 | 64.3 | 62.3 | 61.8 | 60.8 | 60.3 | 59.6 | 58.9 | 57.7 |
| −0.75 | 65.2 | 63.9 | 61.5 | 61.0 | 60.2 | 59.4 | 58.6 | 56.7 | 56.0 |
| −0.50 | 65.2 | 64.0 | 61.7 | 61.2 | 60.3 | 59.5 | 58.6 | 55.3 | 53.6 |
| −0.25 | 65.0 | 63.8 | 61.8 | 61.3 | 59.7 | 59.3 | 58.0 | 55.9 | 55.0 |
| 0 | 65.3 | 64.2 | 62.2 | 61.7 | **60.4** | 59.5 | 58.6 | 58.6 | 59.0 |
| +0.25 | 65.9 | 65.1 | 62.6 | 62.4 | 61.5 | 60.4 | 60.2 | 59.8 | 59.6 |
| +0.50 | 66.3 | 65.9 | 63.3 | 62.9 | 62.1 | 61.2 | 61.6 | 60.9 | 60.7 |
| +0.75 | 65.5 | 64.8 | 64.0 | 63.3 | 62.1 | 62.0 | 62.5 | 61.8 | 61.8 |
| +1.00 | 66.0 | 65.3 | 64.6 | 63.6 | 63.3 | 63.8 | 63.9 | 63.3 | 63.4 |

- **The steps that are left are real, not dice.** From T = 0.04 up, the steps of 3 points or more are the same 2 pairs (only the second at T = 0.1), and seed 1350 gives 3.1 to 3.5 at them (`results/grid-seed1350.jsonl`). At T = 0.07 they are (+0.50, −0.50) → (+0.75, −0.50): 3.3 / 3.1 at the two seeds, and (+1.00, −0.25) → (+1.00, 0): 3.9 / 3.5.
- **Both trace to the crate near X.** With today's bots, swapping in only the flank lanes carries each whole step (`results/lanes-swapped.txt`). Within a side, A's long route switches from one side of the low cover at x 44.8–47.3, y 32.6–35.5 to the other: 3.6 to 4.3 m, a 2 to 4 m change in length, at 2 placements (`same_side.py`, `results/same-side.txt`). The rule leaves this switch alone (3.6 to 4.3 m is under the 6 m line, whatever counts as an island), so it is still a small cliff. Not tested: putting that lane under the mix by hand.
- **A third route** within 3 % of the second turns up in 28 of 648 arena-team cases on the grid, all with the second already 4.6 to 10.7 % costlier, so it plays in at most about a third of the rounds (`third.py`, `results/third.txt`).

## Samples and other drawings (`results/samples.jsonl`, `results/v3.jsonl`)

| Map | Today | Mix, T = 0.07 | Spread (#647) | Spread + mix |
|---|---|---|---|---|
| Digital sample | 49.1 | 49.4 | 48.4 | 49.2 |
| Paper sample | 49.4 | 49.4 | 49.4 | 49.4 |
| v2 (round 2's map before) | 61.8 | 60.4 | 67.1 | 62.9 |
| v3 (round 2's card) | 50.5 | 57.9 | 55.8 | 58.1 |
| Whiteboard sample | 75.2 | 65.5 | 74.9 | 67.8 |
| Arena fixture | 73.7 | 69.5 | 69.1 | 67.8 |

- **Samples:** at every T from 0.02 to 0.1 the mix moves them by at most 0.4 points from today, and stacked by at most 0.9 from the spread alone (digital at T = 0.1); the criterion is ±2.
- **The walkthrough drawing reads differently.** v3's 50.5 % was a reading on the cliff; with the mix it reads 57.9 % (the spread gives 55.8 %), and v2 → v3 moves 2.5 points instead of 11.3. Round 2's card would no longer read fair. The whiteboard sample (the same drawing) drops 10 points. The re-recorded fix runs will change.

## Stacked with #647's spread (`results/line-spread.jsonl`, `results/grid-spread.jsonl`)

#647's row (dy −0.25, dx 0 to +1) and column (dx +0.75, dy −1 to +1) through v3's corner: 12 steps.

| | Largest step | Mean | Steps ≥ 3 points |
|---|---|---|---|
| Today | 8.4 | 3.6 | 6 of 12 |
| Spread (#647) | 6.8 | 2.6 | 5 of 12 |
| Mix, T = 0.07 | 2.7 | 1.4 | 0 |
| Spread + mix, T = 0.07 | 2.8 | 1.3 | 0 |

The full grid with the spread, seed 1250 / seed 1350 (`results/grid-spread.jsonl`, `results/grid-spread-seed1350.jsonl`):

| T | Largest step | Mean | Steps ≥ 3 points (of 144) | Range | v2 |
|---|---|---|---|---|---|
| spread alone | 8.1 / 8.3 | 1.6 / 1.6 | 22 / 24 | 49.5–72.3 / 49.5–72.0 | 67.1 / 67.6 |
| 0.04 | 3.7 / 2.9 | 1.0 / 1.0 | 3 / 0 | 55.3–70.2 / 55.6–70.1 | 63.4 / 63.0 |
| 0.05 | 3.4 / 2.6 | 0.9 / 0.8 | 2 / 0 | 55.7–69.4 / 56.2–69.5 | 63.1 / 62.7 |
| **0.07** | **2.9 / 2.3** | 0.8 / 0.7 | 0 / 0 | 56.4–68.6 / 57.0–68.7 | 62.9 / 62.2 |
| 0.1 | 2.5 / 1.9 | 0.7 / 0.6 | 0 / 0 | 57.0–67.8 / 57.2–67.3 | 62.8 / 61.9 |

At T = 0.07 both seeds stay under 3; at 0.04 and 0.05 seed 1250 doesn't.

With no mix (T = 0), the spread runs reproduce #647's `row.jsonl`, `column.jsonl` and `matrix.jsonl` exactly.

## Cost (`time_routes.py`, `results/time.txt`)

- **Per arena, both teams, as prototyped (machine under load):**

  | Map | Islands | Time |
  |---|---|---|
  | Digital sample | 5 | 0.09 s |
  | v2 | 9 | 0.19 s |
  | The size-cap map | 1 | 0.59 s |
  | A placeable 47 × 47 m lattice of 146 separate 2 m walls | 122 | 2.1 s |

  The lattice was timed before the 4 m line, which now drops its 2 m walls. A map with as many walls of 4 m or more would cost about the same, about 17 ms an island.

- **Per option:** 4 arenas, or 16 with the spread. On v2 that adds about 0.8 s, or 3 s, to building them (#647: 0.85–1.04 s for 16 arenas).
- **An implementation needs pruning:** skip islands whose other side can't come within a few T of the cheapest, for example by a field from the spawn.

The rounds cost the same as today: one route per team per round. The prototype plays all four pairs of choices only to read every T from one run.

## Files

- `routes.py`: the rule (islands, two-layer field, second route, share).
- `cases.py`: per placement and team, what the rule picks (`--all`: every island; `--low`, `--min-island 0`: the comparisons above).
- `make_maps.py`: builds the four hand-built maps (`open-crate`, `open-pillar`, `one-door`, `one-door-pillar`).
- `play.py`: the mix on any X points (`--spread` for #647's 16 versions); `steps.py`, `table.py` summarise it.
- `third.py`, `same_side.py`, `time_routes.py`: the third-route count, the steps that are left, and the timings.

Run from `backend/` with `PYTHONPATH=$PWD:$PWD/../docs/spikes/2026-12-flank-mix uv run python ../docs/spikes/2026-12-flank-mix/<script> …`. For `--spread`, also put #647's `spread.py` on the path; it is on branch `issue-647-spread-rule`, so get it with `git show 9bfdc587:docs/spikes/2026-12-spread-rule/spread.py > <dir>/spread.py`.

## Built in the app (#654)

Measured with the app's own code (`app/bots/flank.py`): main's `app` (from `git archive main`) against the branch's, each put on `PYTHONPATH`. Numbers in [bots](../../decisions/bots.md#flankers-mix-two-distinct-routes-2026-12-04-648).

- `app_vs_spike.py`: the app's second route against `routes.py` on 400 arena-teams (samples, v2, v3, the hand-built maps; 4 placements and 16 versions): the same island, lane and Δ on all.
- `app_grid.py` (`grid` or `samples`) and `app_steps.py`: #641's grid and the samples with the app's `run` at a re-test's settings (`results/app-grid-*.jsonl`, `results/app-samples-*.jsonl`).
- `same_rounds.py`: the hand-built maps (no second route) play the same 200-round playtest on main and with the mix.
- `time_arenas.py` and #647's `round_time.py`: one option's arenas and a whole fix round on busy maps (`results/app-round-time.txt`).
