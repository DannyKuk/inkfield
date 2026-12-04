# X moved by under a metre: is the win rate that jumpy? (2026-12-04, #641)

**On this map, yes: a 0.25 m move of X can shift the share by up to 11 points, because each team's flankers switch all at once between two routes that cost almost the same; smoothed, the 0.6 m move still reads about 10 points fairer, but v3 sits on a cliff (47–58.5 % within 0.5 m), so the card's 50 % is borderline, not solid.**

- **Range:** with X within 1 m of where it was drawn, the spawn_a side's share runs from 47 % to 71 %.
- **Not the cause:** seed noise, or the 0.5 m grid as such.
- **The cause:** each team's flank bot walks one fixed route. It is the cheaper of two routes that cost within 3 % of each other but differ by 12 to 17 m in length. A sub-metre move of X decides which one is cheaper. At v3, A's flankers take a 17 m longer route in 3 of the 4 placements, and B's take a 12 m shorter route in 2.
- **v2's verdict holds:** within 0.5 m of v2, every reading is unfair (55.3–70.0 %).

Bots only, no model calls. Numbers are the spawn_a side's share, pooled over both arrangements, unless a column says normal / swapped A (team A's share in one arrangement). Settings are a fix round's re-test: seed 1250, 4000 rounds per side, at the 4 placements. The 95 % range is ±1.0 to 1.1 points pooled and ±1.6 points for one arrangement.

## Reproduced

Walkthrough run 544ccf4e34bd. v2 is the map after round 1. v3 is round 2's card: X moved from (39.31, 33.09) to (39.90, 32.80).

| Normal A / swapped A | Card | Re-run, seed 1250 | Seeds 8–11 × 1000, pooled (the playtest stage's) |
|---|---|---|---|
| v2 | 62.8 / 38.1 ("today", from the stage) | 62.0 / 38.5 | 62.8 / 38.1 (exact) |
| v3 | 49.8 / 48.8 (the re-test) | 49.8 / 48.8 (exact) | 51.3 / 49.1 |

## The sweep: X at 0.25 m steps, ±1 m

Spawn_a share (%). Columns are the move in x and rows the move in y (y points down). Centre: v2's X. v3 lies between (+0.50, −0.25) and (+0.75, −0.25).

| dy \ dx | −1.00 | −0.75 | −0.50 | −0.25 | 0 | +0.25 | +0.50 | +0.75 | +1.00 |
|---|---|---|---|---|---|---|---|---|---|
| −1.00 | 69.7 | 69.5 | 64.9 | 64.9 | 61.1 | 54.3 | 54.3 | 54.2 | 53.9 |
| −0.75 | 70.2 | 70.1 | 69.3 | 69.3 | 61.1 | 58.0 | 57.9 | 49.7 | 49.7 |
| −0.50 | 70.3 | 70.3 | 69.3 | 69.3 | 61.3 | 58.5 | 58.4 | 47.0 | 47.0 |
| −0.25 | 70.3 | 70.3 | 69.2 | 69.2 | 61.7 | 57.9 | 55.3 | 47.2 | 48.3 |
| 0 | 70.4 | 70.4 | 69.5 | 69.5 | **61.8** | 58.1 | 55.5 | 50.9 | 52.0 |
| +0.25 | 70.5 | 70.5 | 69.3 | 69.5 | 62.1 | 59.1 | 57.3 | 51.9 | 52.6 |
| +0.50 | 71.0 | 70.9 | 69.4 | 70.0 | 66.2 | 65.9 | 61.1 | 53.0 | 53.8 |
| +0.75 | 70.0 | 70.0 | 69.6 | 69.7 | 69.1 | 69.4 | 62.0 | 59.2 | 60.0 |
| +1.00 | 70.1 | 70.0 | 69.7 | 70.3 | 69.7 | 70.3 | 67.6 | 67.6 | 64.0 |

- **Step sizes** over the 144 pairs of neighbours 0.25 m apart: median 0.6 points, mean 1.9, maximum 11.4. 40 steps are 3 points or more, and 18 are 0 (the same result).
- **Range:** a 0.5 m move from v2 gives 55.3–70.0 % and a 1 m move gives 47.0–71.0 %. v3 sits on a cliff: 55.3 % on one side and 47.2 % on the other.
- **Flat, then a jump.** Normal and swapped move together (tables in `table.py`'s output), so this is not one side's spawn.

## Cause: the flank lane flips between two near-tied routes

- **Not seed noise:** neighbouring points use the same seeds, and the seeds 8–11 above agree.
- **Not the 0.5 m grid as such:** columns −1.00 and −0.75 give identical rounds, although X changes cell in 2 of the 4 placements. X's cell alone changes nothing. The grid only decides where the steps fall.
- **The flank lanes carry all of it.** The v2 arena with one kind of lane taken from v3's arena:

| v2 with v3's … | none | rush | support | flank | hold | all |
|---|---|---|---|---|---|---|
| Spawn_a share | 61.8 | 61.8 | 61.8 | **50.5** | 61.8 | 50.4 |

  The same test on the arena fixture (X at 39.5 and 40.75) gives 77.2 → 62.0 from the flank lanes alone (`results/lanes-swapped.txt`).
- **Which routes.** A's short route runs from spawn A past the west end of the wall at y ≈ 37 and straight to X (36 m). A's long route runs east along the bottom corridor to x ≈ 47, then back west past that wall's east end (52–54 m). B's long route goes round the west end of the full cover (53 m) and B's short route round its east end (40–41 m).

| X | A's flank | B's flank |
|---|---|---|
| v2 | short in 4 of 4 placements | long in 2 of 4, short in 2 |
| v3 | **long in 3 of 4** (+17 m) | **short in 4 of 4** (−12 m in 2) |

- **Why a sub-metre move flips them.** The flank cost avoids ground within 4 m of the team's rush lane and open ground. Under that cost, the cheaper route beats the other by only 0.0 % to 2.8 % wherever the two differ (`results/flank-routes.txt`). Moving X, or the rush lane that moves with it, tips that balance, and one placement's flip for one team is worth about 3 to 4 points. The 4 placements (#480) spread the flips over a few cells, so one cliff becomes 2 to 4 smaller steps. They don't remove the cliff, and the 8 flips (4 placements × 2 teams) together still span about 20 points within 1.5 m.
- Seen on the way: `descend` follows the field greedily, so a walked lane costs about 5 % more than the field's best. Not checked: whether that alone ever picks the other route.

## Other maps (one row: X moved −1 to +1 m in x)

| Map | Share across the row |
|---|---|
| Digital sample | 48.0–49.8 |
| Paper sample | 49.4 everywhere |
| Whiteboard sample (the same drawing as this run, read separately) | 75.2 → 58.5, the step size up to 5.5 |
| Arena fixture (a clean version of the same drawing) | 77.2 → 62.0, the step size up to 6.9 |

The two other drawings don't move, but all three versions of this one do. On the arena fixture, the lane swap again puts the whole jump on the flank lanes. The whiteboard fixture wasn't traced.

## Smoothing tried (prototypes, not the app's bots)

- **Neighbourhood mean.** X anywhere within ±0.5 m gives a mean of 63.8 % around v2 (55.3–70.0) and 53.2 % around v3 (47.0–58.5). Smoothing removes the single cliffs but keeps the 10-point difference, because both spots lie on the slope where flankers switch routes. Against the 45–55 % band, v2 is unfair at every one of those spots. v3 is fair at some and unfair at others.
- **Per-round flank choice, tried before.** #480 (`docs/decisions/bots.md`) tried 8 noisy flank routes per round for the grid's sensitivity and found it not enough there, because hold spots and sight carried part of that swing. Here the lane swap puts the whole swing on the flank lanes.
- **Flank lane picked per round from 15 variants** (`mix.py`: the avoided band 6–10 cells × openness weight 0.5–1.5). The largest step falls from 11.4 to 4.9 points, and 19 steps instead of 40 are 3 points or more. The range is 52.0–70.1, and v2 / v3 read 64.0 / 54.8. That is smoother but still steep: the variants flip at nearby X too.
- **A second route through a cell 3 m off the first, shared by softmin of cost.** This found a parallel copy of the same route (36 vs 39 m), not the 53 m alternative. "A distinct second route" needs a rule before it can be built, so the prototype was dropped.

## Files

- `extract.py`: a run's layout versions from a copy of the checkpoint DB. `round2-before.layout.json` is v2.
- `sweep.py` (`results/grid.jsonl`, `results/reproduce.jsonl`), `table.py`, `steps.py`: the sweep, its tables and step sizes.
- `hybrid.py` (`results/lanes-swapped.txt`), `flank.py` (`results/flank-routes.txt`): the lane swap and the route costs.
- `sweep_x.py` (`results/other-maps.txt`) and `mix.py` (`results/grid-flank-mix.jsonl`, whose last line is v3).

Run from `backend/` with `PYTHONPATH=$PWD uv run python ../docs/spikes/2026-12-x-jitter/<script> …`, for example `sweep.py ../docs/spikes/2026-12-x-jitter/round2-before.layout.json --points '[[39.9,32.8]]'`.
