# Support takes its own lane: which rule? (2026-12-04, #635)

**Chosen by the user and built in #635: support walks with its flankers when their route is distinct from the rush lane. On the four samples where rounds don't end at the spawns, the top two kill spots fall from 59–66 % to 44–51 %, and kills within 8 m of X rise on three of them. It adds no number and no random draw, maps with one way to X play the same rounds as before, and no length cap flips between versions. The digital sample stays fair (49.4 → 47.5 % over 4 seeds) but reads borderline at 2 of 4 seeds. Paper doesn't move. Whiteboard-round-3 reads 50 % instead of 58.5 %.**

Bots only, no model calls. Prototype (`play.py`, `support.py`), not the app's bots: production code is unchanged and only imported. It builds on the flank-mix prototype (`../2026-12-flank-mix/routes.py`: islands, "distinct", the flankers' two routes, T = 0.07). Every rule plays the same seeds on the same 16 versions as `playtest.run` (placements and #647's nudges), 4000 rounds per side. `main` reproduces `playtest.run` exactly (`check_main.py`).

## Today

Support walks the "careful" lane (cost 1 + 2 × openness). On all nine maps measured it runs a median of 0.0 m from the rush lane (`results/lanes*.txt`). So in the default and rush plans 3 or 4 of 5 bots walk one lane (2 in the split plan).

## The rules tried

On top of the flank mix (#648, built in #654), per team and round; u is the team's one draw for the mix:

| Rule | Support walks |
|---|---|
| `mix` | today's lane (the flank mix alone: the baseline once #654 is in) |
| **`with`** | the flankers' route this round, if it is distinct from the rush lane; else today's lane |
| `with-all` | the flankers' route, always |
| `other` | the flank route the flankers didn't take, if distinct from rush; else as `with` |
| `other-cap` | as `other`, but only if that route is at most 1.4 × the rush lane |
| `own` | the cheapest route distinct from rush under support's own cost, if at most 1.4 × the rush lane; else today's lane |
| `split` | the alternative as often as the flankers take it, never in the same round (one draw: u < p flankers, p ≤ u < 2p support) |

"Distinct" is #648's: an island (wall, full cover or hole, at least 4 m) passed on different sides, and 6 m apart somewhere.

## Results (`results/samples-seed*.md`, `results/planted-seed*.md`, `results/one-way-seed0.md`)

Spots are 4 m circles taken greedily (a kill counts once). `main` on whiteboard-round-3 gives 63 % top 2 and 17 % near X, against #628's 65 % and 17 % (#628 played 1000 per side as drawn). Spawn_a side, seed 0; seed 1 in brackets.

| Map | Top 2 spots, main / mix / with | Within 8 m of X | Spawn_a side, main / mix / with | Mean round, mix → with |
|---|---|---|---|---|
| Paper | 100 / 100 / 100 % | 0 / 0 / 0 % | 50.0 / 50.0 / 50.0 % (50.3 → 50.3) | 24.1 → 24.1 s |
| Digital | 62 / 61 / 49 % | 2 / 2 / 2 % | 49.6 / 50.0 / 47.8 % (49.3 → 46.4) | 22.5 → 21.1 s |
| Whiteboard-sketch | 58 / 59 / 44 % | 16 / 22 / 33 % | 75.0 / 68.0 / 70.0 % (68.3 → 69.4) | 23.9 → 21.4 s |
| Whiteboard-round-3 | 63 / 63 / 51 % | 17 / 15 / 24 % | 54.5 / 58.5 / 50.1 % (58.1 → 49.4) | 23.7 → 19.8 s |
| Arena | 66 / 66 / 51 % | 12 / 13 / 22 % | 68.5 / 66.2 / 71.2 % (66.6 → 71.6) | 26.3 → 24.4 s |
| Mirrored (sanity test) | 69 / 70 / 50 % | 58 / 59 / 45 % | 47.2 / 47.7 / 48.2 % (47.6 → 48.4) | 17.9 → 19.7 s |
| Planted, only B covered | 63 / 61 / 55 % | 42 / 42 / 33 % | 13.6 / 13.4 / 20.9 % (14.0 → 21.3) | 17.8 → 19.8 s |
| Planted, no cover on A | 72 / 72 / 72 % | 0 / 0 / 0 % | 10.9 / 11.2 / 11.3 % (11.2 → 11.5) | 23.9 → 24.1 s |
| Planted, X near B | 67 / 66 / 72 % | 52 / 51 / 51 % | 18.1 / 16.1 / 12.7 % (16.3 → 12.5) | 15.5 → 15.0 s |
| One door, one door + pillar, open + crate, open + pillar | unchanged | unchanged | the same rounds as `mix` | unchanged |

- **Digital, 4 seeds** (`results/digital-seeds.md`, `results/verdicts.md`): mix 50.0 / 49.3 / 49.2 / 49.2 %, with 47.8 / 46.4 / 48.0 / 47.7 %. The pooled likely range stays above 45 % (lowest end 45.3 %). But team A's bar with the sides swapped reads 53.5 and 54.5 % at seeds 0 and 1, and its 95 % range reaches 55 %, so the app would say fair (borderline) there. Under the mix alone it is never borderline; `own` and `other-cap` are borderline at the same seeds or more (`own` unfair at seed 2).
- **Paper's rounds end at the spawns' standoff**, so no rule moves it.
- **Why the others were dropped** (numbers at seed 0 unless said):
  - `other`: support alone on routes 1.6–1.8 × the rush lane swings the share. Whiteboard-round-3 69.0 %, arena 75.1 %.
  - `split`: the same swing. Whiteboard-sketch 76.8 %, arena 74.5 %.
  - `own`: digital 45.7 / 45.6 / 46.0 / 46.3 % (likely range down to 44.0 %, borderline). Its median round in `test_a_median_round_lasts_at_least_20_s_on_the_samples`'s setting is 19.75 s; the test needs 20 (`results/median.txt`).
  - `other-cap`: the 1.4 × cap flips in 9 of 16 arena versions (`results/versions.md`). X near B goes 16.1 → 12.0 %. Otherwise it plays like `own`.
  - `with-all`: on open + pillar the top two spots go from 66 to 79 %. Support leaves the rush lane for a flank lane that isn't a different route, and the two meet at the pillar. Elsewhere it is within 0.6 points of `with`.
- **The distinct test flips between versions** on two maps (`results/versions.md`): arena's team A (the cheapest flank route is distinct from rush in 10 of 16) and X near B's team B (12 of 16). The numbers above include it; it was not measured on #641's grid.
- **The 20 s median test:** with `with`, the digital sample's median round in the test's setting is 20.5 s (mix 22.5 s).

## Files

- `real/play.py`, `real_run.sh`: the same plays with the app's bots (main = support on its own lane, branch = as built); `results/real-*.md` are their tables. They equal the prototype's numbers.
- `support.py`: support's candidate routes, using the flank-mix prototype's islands and "distinct".
- `play.py`: plays every rule on the same seeds and versions, and writes raw rounds (`.npz`, several MB; kept out of the repo). `summary.py` makes the tables, `versions.py` counts the routes over the 16 versions.
- `verdict.py`: the app's fair and borderline verdict per rule. `lanes.py`: each lane's length and distance from rush, as drawn. `median.py`: the 20 s test's setting. `check_main.py`: `main` against `playtest.run`. `sanity_maps.py`: writes the sanity tests' mirrored and planted maps.

Run from anywhere with `./run.sh <script> …` (it changes to `backend/`, so paths are relative to `backend/`). Example: `./run.sh play.py tests/fixtures/arena.layout.json --rounds 4000 --seed 0 --out <scratch dir>`, then `./run.sh summary.py <scratch dir>/*.npz`. All nine maps at 4000 per side take about 35 s on 12 processes.
