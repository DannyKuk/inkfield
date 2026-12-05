# Bots: the spike's simulation in the package

**Decision (2026-11-25, #64):** the spike's bot playtest (`docs/spikes/2026-11-sketch3d/bots.py`) lives in `backend/app/bots/` on the metre layout. Pure code, no model calls.

- **Layout:** `arena.py` builds an `Arena` from a `Layout` once (grid, cover, lanes); `sim.py` has `play_round(arena, seed, record=False) -> RoundResult` (winner, how, t, first contact, kills with positions in metres, plans, optional frames). One round, one seed, no shared state except a line-of-sight cache, so #65 can wrap it with multiprocessing (one `Arena` per process).
- **Map area and clearing:** the bots walk on the map the rules use (`app.rules.map_area`, decision in [rules.md](rules.md)): the box round walls and markers, less the ground outside the drawn outline, also when the outline has a small gap (#159). Rules and bots walk on the same area; 3 cells around spawns and the objective are cleared (never reopening ground off the map). Before #114 the bots sealed at the convex hull of the wall ends, which can cut through open ground on a map without a full outline; #114 used the box alone, which let spawn A walk through the paper sample's 2.9 m outline gap onto 589 cells outside the outline. Now the 582 of them that came through the gap are off the map (the other 7 are the box's top row, reached through the 14.8 m opening at the top-left), and the bots' walkable area equals the rules' (6244 cells from spawn A). `Arena(layout, config)` takes the rules config, so a custom `max_gap_m` gives rules and bots the same map. A 600-round playtest at seed 0 is unchanged (paper 49.7%, digital 41.0% for the spawn_a side): paper rounds end at the spawns, and the digital sample loses no walkable ground.
- **Deterministic:** all randomness is one `random.Random(seed)` per round; the arena has none (hold spots are thinned, not sampled). A test plays the same seeds on fresh and warm arenas, in any order.
- **Reused from `rules/`:** the 0.5 m `Grid` (blocked cells and the move graph, no corner cutting) and exact `Sight` (visible, visible_from, visible_cells). Nothing in `rules/` was changed.
- **Added in `bots/`:** low-cover mask (inside or within 1.2 m), cost-weighted distance fields (the grid's move graph with edge weights times the entered cell's cost), lanes (rush, support, flank, hold) and the hold spot.
- **Changes from the spike:**
  - Blocking now follows the rules grid (any overlap, walls 0.4 m) instead of cell-centre tests with a 0.55 m margin; line of sight is exact geometry instead of a raster walk (cached per cell pair).
  - Distances are float64 metres everywhere (the spike counted cells and multiplied by 0.5). Bots move by metres along their lane, so a diagonal step is no longer faster than a straight one.
  - Route descent never cuts a corner, and steps break ties diagonal-first (the spike: straight-first).
  - Openness probes skip cells you cannot walk on (the spike skipped cells that block sight, so probes standing on low cover are now dropped).
  - The spike's fixed 60 m width and aspect guess are gone: `size_m` is the map.
- **Not here:** spike pictures and the hand-built test maps.
- **Check:** the paper sketch walks 29.5 m (A) and 12.0 m (B) to X, the same as the spike; 100 rounds give about 50% each side. Speed on this machine: about 0.5 ms per round on the paper sample (rounds end in ~5 s of play), about 0.4 ms warm / 10 ms cold on the digital sample; building an arena takes 0.5 to 1 s.

## Playtest: `run(layout, rounds, seed)` (#65)

**Decision (2026-11-25):** `app.bots.run` plays `rounds` rounds as laid out and `rounds` with the spawns swapped, and returns a `PlaytestResult` (`.to_dict()` is JSON). Pure code, no model calls.

- **Swapping sides:** `Arena.swapped()` reuses the same ground and sight cache with the two teams' spawns and lanes exchanged. A test shows it plays exactly like an arena built from a layout with the spawn markers swapped. In the swapped half, team A starts at `spawn_b`.
- **Win rate:** A's wins out of decided rounds; draws (both sides eliminated in the same tick, or timeout) are counted apart. 95% CI is the Wilson interval. `spawn_a_win_rate` pools both halves for whoever starts at `spawn_a`, so a map that favours a side shows up there and a bot-team bias cancels out.
- **Kills near X:** within 8 m of the objective (the same reach as the "X has cover" rule).
- **Kill zones:** a grid of 2 m cells, `counts[row][col]` over `size_m`, origin top-left, both halves added. 2 m is a little more than one tick of walking (1.25 m) and keeps an 80 x 60 m map at 1200 numbers; a finer grid is noise at 600 rounds.
- **Deterministic:** per-round seeds come from `numpy.random.SeedSequence(seed)` (one child per half), so the result depends on layout, rounds and seed only, not on the number of workers (a test runs 1, 2 and 3).
- **Multiprocessing:** a process pool, each worker builds its own arena once; fewer than 100 rounds in total run in-process. Workers default to the CPU count, at most 8.
- **Speed (this machine, 14 cores):** 600 + 600 rounds on the paper sample take about 0.8 s in one process and about 0.9 s with workers; on the digital sample about 2.8 s and 2.5 s. Building the arena (about 0.9 s) and the cold line-of-sight cache dominate, so more workers help little at this size; the 10 s target holds with a wide margin. The timing test is skipped when `CI=true`.
- **Paper sample:** its spawns see each other, so rounds end at the spawns (first contact 0 s, all kills there). That is the sample's fault (rule 2 flags it), not the simulation's.

## Sanity tests (#66)

**Decision (2026-11-26):** `tests/test_bots_sanity.py` shows the bots measure balance. Pure code, seed 0.

- **Mirrored map:** 60.5 x 40 m, left half mirrored onto the right about x = 30.25, which is the centre of a grid cell, with spawns and X on cell centres, so the grid itself is mirror-symmetric (a test checks the blocked grid, the cover mask, the spawn cells and X's column). An earlier version on a 60 m sheet had its markers on cell edges, and `cell_of` rounds down, so the map was not mirrored on the grid.
- **Mirrored result:** 2000 + 2000 rounds (about 2 s with the pool). Seed 0: the spawn_a side wins 50.7%, each arrangement alone 50.9% and 49.5%; the test asks for 45 to 55% on all three. Over seeds 0 to 5 (12000 + 12000 rounds): the spawn_a side wins 50.6% (11805 of 23342 decided, standard error 0.33 points, 1.7 above 50), and each seed's pooled rate is between 49.8% and 51.0%. One arrangement alone is between 47.3% and 50.9%; team A starting at spawn_a wins 50.0% over the six seeds, and team A starting at spawn_b wins 48.9% (about 2.5 standard errors below 50).
- **That lean was chance (#151):**
  - *No spawn edge, exactly:* on this map the same seed played from the other spawn is the mirror image of the round (same winner, time and kills; 5000 of 5000 seeds, a default test checks 100 and the lanes). So team A's true chance is the same from either spawn; the two arrangements only differ because they play different seeds (one seed stream per half).
  - *No team edge, measured:* over seeds 0 to 55 (112000 + 112000 rounds) team A wins 50.05% from spawn_a and 49.84% from spawn_b, the spawn_a side pools to 50.11% (217987 decided, standard error 0.11 points, 1.0 above 50) and team A to 49.95%. Seeds 6 to 55 alone, which the lean was not found on: 50.06%, 49.96% and 50.05%. The 2.5-sigma figure was the worst of several rates read off seeds 0 to 5 and did not come back. The only thing in a round that tells the teams apart is that team A's bots draw their random numbers first in each tick; each draw is independent, so the order does not change the odds.
  - *Limit:* route descent and the hold spot break ties in row-major cell order, which is not mirror-invariant in general; on this map no tie decides a lane (the test above would fail), but a mirrored map with a tied step could still differ by a cell between the sides.
- **Planted map** (the same map, A's low cover removed, three low covers on B's side of the middle): 500 + 500 rounds. The spawn_a side wins 13.0% (95% CI 11.0 to 15.2%; 18.9% before directional cover in #149), far below the 45% bar. With the sides swapped, team A starts on the covered side and wins 88.2%, so the effect follows the spawn and not the bot team.

## Cover off the lanes (#149)

**Decision (2026-11-26):** low cover shields a bot only from the front. A bot is covered against a shooter when a low cover crosses the first 1.5 m of the line from its position toward the shooter (`Arena.in_cover`). The position is its own cell, or any cell within 3 m walking from which a low cover lies that way between it and the shooter and the shooter is still in sight. The step is not walked: the bot keeps its lane spot and gets the cover's hit-chance factor (0.55) as if it had stepped there. Answers are cached per (cell, shooter).

- **Cause:** bots only stand on their lanes, and hit chance only looked at the target's own cell, so cover that no lane passes changed nothing. And the old "next to cover" test had no direction: a box behind the bot counted. On the planted map 87% of hits that got the cover factor had no low cover anywhere on the line to the shooter, and only 3.5% had it within 1.5 m of the target.
- **Test map:** the mirrored map with one 1 x 1 m low cover per side just below the middle full cover (A's at x 28.75 to 29.75, y 26.5 to 27.5), about 2 m off the rush lane and touching no lane. From a spot a short walk off B's lane, B's copy lies between B's rushers and A's. A sanity test checks it (no lane cell next to the cover; covered against A's shooter from the west, not against one from the east; CI upper bound below 45% at 300 + 300 rounds), a second test checks that a cell right behind a cover is shielded from the front only, and the mirror test plays it too.
- **Numbers** (spawn_a side; adjacency only, the first reach rule without direction, the directional rule):

  | Map | Rounds | Adjacency | Reach, no direction | Directional |
  | --- | --- | --- | --- | --- |
  | Test map, only B's cover | 2000 + 2000, seeds 0 to 4 | 50.55% | 18.0% | 24.3% |
  | Test map, both covers | same | 50.55% | 50.4% | 50.3% |
  | Planted map | 500 + 500, seed 0 | 18.9% | 13.0% | 13.0% |
  | Plain mirrored map, and without A's cover | 2000 + 2000, seeds 0 to 4 | 50.55% | 50.55% | 50.55% |
  | Paper / digital sample | 600 + 600, seed 0 | 49.7% / 41.0% | same | same |

  With adjacency only, the test map with only B's cover plays exactly the rounds of the map with both. On the planted map the directional rule gives the same result as the first reach rule: B's covers sit west of B's lane, so they really are between B and A there.
- **Speed:** 600 + 600 rounds in one process: paper 0.87 to 0.95 s and digital 3.04 to 3.10 s before and after (the rule never fires there); where it fires, planted 1.58 s before and 1.62 to 1.74 s after, the test map 1.53 to 1.54 s and 1.56 to 1.80 s. With workers both take about 1.4 s.
- **Why no walk:** keeping lanes fixed needs no route state or tie-breaks (a mirrored map still plays mirrored rounds). The price: the bot skips the moving fire the step would cost, so cover up to 3 m off a lane may count for a little more than it should; not measured. The 3 m reach and 1.5 m shield were picked once, not tuned. Hold spots still score cover without direction (+3 for a cell next to low cover).
- **Inside a low cover (#178):** the cleared square round a spawn or X can make cells inside a low cover walkable. From a cell inside a low cover the whole line to the shooter counts, not its first 1.5 m: the bot is shielded when the line leaves that shape (a shooter inside the same shape gets no shield).
  - The 3 m step usually hid the gap (a cell near the shape's edge toward the shooter was in reach). It showed for a marker sealed in by the cover, and for a shooter nearly along the side the cleared square opens on; cases in `test_low_cover_over_a_spawn_or_x_shields_a_bot_inside_it`. Seeded results are unchanged: none of the paper, digital, mirrored, planted and off-lane maps has a walkable cell inside a low cover.
- **Same low cover (#208):** low covers that overlap or touch count as one piece. When the bot's spot and the shooter both stand inside the same piece, that piece's edges never shield, even where the line leaves it and comes back in. Other covers still count by the usual rules. Cases at the bot's own spot (`test_no_shield_inside_the_same_low_cover`; the convex row is in `test_low_cover_over_a_spawn_or_x_shields_a_bot_inside_it`):

  | Bot | Shooter | Shield |
  | --- | --- | --- |
  | Inside a convex cover | Inside the same cover | No (as before) |
  | Inside one arm of a U-shaped cover | Inside the other arm, the line crossing the open notch | No (was yes) |
  | Inside one of two overlapping covers | Inside the other, or where they overlap | No (was yes) |
  | Inside one of two covers that touch along an edge | Inside the other | No (was yes) |
  | Inside a U-shaped cover | In its notch, outside the cover | Yes: the line leaves the bot's shape |
  | Just outside a cover, the edge within 1.5 m | Inside that cover | Yes: the usual front rule |
  | Inside one of two separate, non-touching covers | Inside the other | Yes: the line leaves the bot's shape, as for any shooter outside it |
  | Inside a U-shaped cover | Inside its other arm, a separate crate in the notch within 1.5 m | Yes: the crate is another piece |

  A spot a short step away can still give cover (the bot in the U can step into the notch, where the far arm is between it and the shooter); only where every spot in reach lies inside the same piece is the bot uncovered in the fight (a U sealing a spawn with a notch too thin to stand in; overlapping covers sealing X, where before a spot near the other cover's edge still counted). Seeded results are unchanged: the rule needs both bots on walkable cells inside low cover, and no sample map has one.
- **Limits:** cover more than 3 m walking from every lane cell where a fight happens still changes nothing. **Accepted limit for #149's criterion:** on the plain mirrored map, removing only side A's low cover changes nothing under any of the three rules (identical results; seeds 0 to 2 checked round for round). These bots never fight where that cover looks: it sits in the shadow of the middle full cover for every fight they have and sees only X, the column below X and the end of B's flank lane; a live B bot stands there in 1.6% of ticks, every round ends by elimination before anyone holds X, and no cover cell within 9 m of any A shooter sees its target (the review found the same with a 4 m and 6 m reach). Forcing both anchors to hold on that cover makes the side that has it lose (spawn_a side 68.8% when only B has it, seeds 0 to 9): the anchor's usual spot sees 23 of 49 points of the enemy's lane, the cover 3. Making that cover matter needs bots that fight over X, which belongs to objective play, not to the cover rule.

## Round counts: 4000 per side for a verdict (2026-11-27, #323)

**Decision:** the playtest stage plays 4 batches of 1000 rounds per side (4000, was 4 × 250 = 1000), and the fix round's re-test plays 4000 per side (`retest_factor = 4` in `config/fix_rounds.toml`). Screening a round's ~29 options stays at 1000 per side. No third verdict and no interval in the UI.

**Why:** paper round 3's approved map showed 52.1% (re-test) and 44.1% (playtest after approval) as laid out. The issue read this as seeds spreading more than the round count allows. It doesn't: ±1.6 points is one standard deviation at 1000 rounds per side; the 95% interval is ±3.1, and two plays of one map differ by up to ±4.5. That map really plays 47.6%, 2.6 points from the band's edge, so its verdict came out unfair in 4 of 40 seeds. At 4000 per side the sd halves (0.80 points expected; 0.89 and 1.07 measured as laid out, table below) and it was fair in 24 of 24.

**Measured** (team A's share as laid out, %; "round count" sd = √(p(1−p)/decided rounds); chi²/df near 1 means no extra spread):

| Layout | Rounds/side | Seeds | Mean | sd over seeds | sd from round count | chi²/df | Range | Fair |
|---|---|---|---|---|---|---|---|---|
| Paper sample | 1000 | 24 | 51.3 | 1.87 | 1.59 | 1.39 | 47.8–55.1 | |
| Planted no cover on A | 1000 | 24 | 16.5 | 1.16 | 1.18 | 0.97 | 13.1–18.2 | |
| Planted X near B | 1000 | 24 | 25.8 | 1.49 | 1.39 | 1.15 | 23.6–29.2 | |
| Paper round 3 (prompt v1) | 1000 | 40 | 47.6 | 1.67 | 1.60 | 1.09 | 43.8–51.6 | 36 of 40 |
| Paper round 3 (prompt v1) | 4000 | 24 | 47.7 | 1.07 | 0.80 | 1.79 | 45.1–50.1 | 24 of 24 |
| Paper sample | 4000 | 24 | 50.6 | 0.89 | 0.80 | 1.25 | 49.2–53.0 | 24 of 24 |

Swapped shares and the mirrored map look the same (chi²/df 0.67–1.48 at 1000; at 4000 swapped 1.09 for round 3, 0.70 for the paper sample).

- **Round 3 at 4000 (chi²/df 1.79, p ≈ 0.01) reads as chance:** it is the largest of 14 such comparisons (p ≈ 0.15 after allowing for that), the same map's swapped share at 4000 gives 1.09, and each round's seed comes from its own `SeedSequence` child, so the code has no per-seed part. No per-seed part was found; a small one (under about 0.4 points) can't be ruled out.

- **Rounds are independent:** each round has its own `random.Random` from its own seed; nothing is drawn once per seed or per batch. Over 4000 rounds of one seed, a round's result doesn't predict the next (correlation −0.01, noise ±0.03), and blocks of 25 rounds spread as the round count says (0.104 vs 0.100). So several seeds are the same as more rounds.
- **Both numbers reproduce exactly:** re-test seed 1350 gives 52.1%, playtest seeds 16–19 (round 4) 44.1%: +2.7 and −2.1 sd on a 47.6% map.
- **Cost** (CPU time, one option in one process; paper sample, paper round 3, planted no cover, digital sample): an option at 1000 per side takes 1.1, 2.8, 2.1 and 3.4 s, at 4000 per side 2.6, 5.6, 5.2 and 6.1 s. The 3 re-tests run side by side, so a fix round takes about 1.5 to 3 s longer. The playtest stage's child uses 2 (paper) to 30 (digital) s more CPU at 4 × 1000 than at 4 × 250, about +0.25 to +4 s with 8 workers; most of its CPU is starting a pool per batch (22 to 75 s at 4 × 250). Wall times were not usable: other test runs loaded the machine (load 18 to 48 on 14 cores).
- **Rejected:** 4000 for every option (+6 s wall per round for the screening, which only has to find the best few); a third "too close" verdict (touches every reader of the verdict and the cards); playing more only near an edge (more code, and the numbers change on exactly those maps anyway).

## 20.1 Objective rules (2026-11-28, #356; confirmed by the user 2026-11-29)

**Decision:** a team wins by eliminating the other team, or by holding X alone for 8 s, not counting contested time. At 90 s the round is a draw. The numbers are the spike's (4 m, 8 s, 90 s), already in `sim.py`. On the paper and digital samples no round gets that far today; on the planted maps some do (X near B: 23% of rounds end by capture at 1000 per side, no cover on A: 1%), so rows 2 and 7, the two changes, change those maps' seeded results. The numbers were picked once, not tuned; #358 may tune them to reach 20 s rounds, and a change comes back here.

- **On X:** a live bot whose cell centre is less than 4 m from the centre of X's cell (straight line) and sees that centre (full cover and walls block, low cover doesn't). A tick is 0.25 s; shots are applied before anyone is checked for X, and elimination is checked before capture.
- **The clock:** a team's clock runs while it has a bot on X and the other team has none. When both teams are on X, neither clock runs, and both keep their value. A team with no bot on X drops its clock to 0. So at most one clock is above 0.
- **Two radii:** `CONTEST_RADIUS_M` (6 m) only tells an anchor to leave its hold spot. It is bot behaviour, not a rule; contesting X uses the 4 m above. (Gone since #358: the anchor now leaves on the hold clock.)

| # | Situation | Outcome (`how`, winner) | Why | Today's code |
|---|---|---|---|---|
| 1 | Bots 7 cells (3.5 m) and 8 cells (4.0 m) from X's cell along a row; one 7 cells across and 3 down (3.81 m), all in the open | 3.5 m and 3.81 m are on X, 4.0 m is not | Strictly under 4 m, a circle | Same |
| 2 | A bot 3 m from X's cell behind a full wall or full cover; another 3 m away behind a low cover | First is not on X, second is | Holding X means standing at it, not behind a wall | **Change:** today both count |
| 3 | Team A alone on X for 32 ticks, nobody shot | `capture`, A, at t = start + 7.75 s | 32 × 0.25 s = 8 s; the round ends on the tick the clock reaches 8 s | Same |
| 4 | A's spawn 3 m from X's cell, in sight; B never arrives | `capture`, A, at t = 7.75 s | Row 3 from tick 0; rule 5 (X not visible from a spawn) flags such a map | Same |
| 5 | A holds 5 s, then a B bot steps on X; both stay 10 s | No capture while both are there; A's clock stays at 5 s | Contest pauses, it does not reset | Same |
| 6 | Row 5, then B's bot on X dies | A's clock runs from 5 s in that same tick; `capture`, A, at the death tick + 2.75 s | Paused progress is kept; shots come before the X check | Same |
| 7 | A holds 5 s, then A's last bot on X dies or walks off; X stays empty | A's clock drops to 0; A starts again from 0 | Holding means staying | **Change:** today the clock keeps 5 s for the whole round |
| 8 | A bot on X is shot dead in a tick | It no longer counts in that tick | Shots before the X check | Same |
| 9 | A bot on X is fighting (standing, shooting) | It counts | Being on X is position only | Same |
| 10 | B has 7.75 s on its clock; A eliminates B's last bot | `elimination`, A, at once | Elimination ends the round at any time | Same |
| 11 | A's clock would reach 8 s in the tick B's last bot dies | `elimination`, A | Elimination is checked first; the winner is the same | Same |
| 12 | A's clock would reach 8 s in the tick A's last bot (on X) dies | `elimination`, B | A has no live bot on X, so its clock does not run | Same |
| 13 | Both teams lose their last bot in the same tick | `elimination`, no winner (draw) | Neither team is left | Same |
| 14 | A's clock reaches 8 s in the last tick (t = 89.75 s) | `capture`, A, at t = 89.75 s | The last tick is played in full | Same |
| 15 | 90 s pass with no capture and no elimination, whoever holds X | `timeout`, no winner, t = 90 s | No overtime. A draw: left out of the win share, counted in `endings`. A timeout round costs about 7 times a 20 s round; a map where most rounds time out breaks the 40 s budget (see the worst case below) | Same |

**Alternatives, not proposed:** keep the clock when X is left (row 7, today's code: progress in bits, shorter rounds); straight line only (row 2, today's code); walking distance under 4 m (row 2 too, but the area becomes an octagon: a diagonal step on the grid is √2 × 0.5 m, so row 1's 3.81 m bot walks 4.12 m and is off X); a timeout won by the team with more on its clock, or by a defending side (row 15: there is no defender, both teams play for X); a contest that resets the holder (row 5: a single bot touching X would wipe a long hold).

**In the simulation (2026-11-29, #357):** `settle` and `on_x` in `sim.py` follow the table, rows 2 and 7 included; `tests/test_bots_objective.py` has a test per row. Row 14 is checked with the time limit scaled down to 8 s (capture in the last tick, 7.75 s), not at 89.75 s; row 15 both scaled down and at 90 s on a map where nobody meets.

- **X inside a full cover or a wall:** its cell centre is never seen, so nobody is on X and no round ends by capture. The reading closest to "full cover and walls block".
- **Measured** (seed 0, spawn_a side): X near B at 1000 per side 26.7% → 27.1%, captures 448 → 425 of 2000; no cover on A 16.7% and 18 captures, unchanged; paper, digital, mirrored, planted and off-lane maps unchanged (no captures before or after). Speed unchanged.
- **#149's map is still unchanged:** with or without A's low cover the rounds are identical. A bot stands on X in 131 of 500 rounds, but the longest time one team holds it alone is 5.75 s, so no round reaches a capture; the rules decide who is on X, not where bots go.

## Speed with ~20 s rounds (#356)

**Measured (2026-11-28):** longer rounds cost about 1.5 to 4 times the CPU per option. With rounds near 20 s and today's bots, the fix round's bot work stays under 40 s on all four maps (estimate: 19 to 32 s), but the digital sample gets close. A map where every round times out at 90 s does not: about 120 to 145 s.

**Method:** a throwaway script (not committed) scaled the hit chance down per map until the median round was about 20 s, nothing else changed: paper × 0.15, digital × 0.15, planted no cover × 0.45, planted X near B × 0.3. One option = one process, a fresh arena, 1000 or 4000 rounds per side (seed 1000), as `rank.py` plays it; CPU time (`process_time`), arena build and rounds apart. The same-run reference (`reference_seconds()`) stayed at 5.8 to 6.6 ms, so the CPU numbers were not slowed by the busy machine.

| Map | Median round, today → stretched | Captures, stretched | Option at 1000/side (CPU s) | Option at 4000/side (CPU s) |
|---|---|---|---|---|
| Paper sample | 5.3 → 23.0 s | 0% | 1.04 → 2.65 | 2.50 → 9.47 |
| Digital sample | 7.5 → 20.0 s | 12% | 3.40 → 5.30 | 6.81 → 10.98 |
| Planted no cover on A | 10.8 → 20.0 s | 9% | 1.67 → 2.52 | 5.40 → 8.68 |
| Planted X near B | 10.0 → 20.3 s | 44% | 1.88 → 2.73 | 5.05 → 9.15 |

Today's numbers are close to #323's (1.1 / 3.4 / 2.1 at 1000, 2.6 / 6.1 / 5.2 at 4000). No stretched round timed out.

- **Cost follows ticks:** about 11 to 17 µs per tick, once the sight cache is warm, and 20 to 25 µs when all ten bots stay alive. The digital sample's first 1000 rounds per side also fill the cache: about 1.4 s today, about 2.3 s with longer fights (more pairs of positions meet).
- **Worst case, every round a timeout** (hit chance 0, 2000 of 2000 rounds time out at 90 s): an option at 1000 per side takes 17.6 CPU s on the paper sample and 18.1 s on planted no cover (14.8 s in a second run), about 9 ms a round against about 1.3 ms for a 20 s round. One re-test at 4000 per side is then about 58 to 72 s, and a fix round about 4 × 15 to 18 + 58 to 72 = 120 to 145 s. Bots that hold X apart without meeting (row 5 with no line of sight between them) or that cannot reach each other or X would get there.
- **Fix round** (estimate from CPU): each Luna call screens up to 15 options on 8 workers (2 options in a row per worker), then 3 re-tests run side by side: 4 × option at 1000 + option at 4000. Paper 6.7 → 20.1 s, digital 20.4 → 32.2 s, planted 12.1 → 18.8 s and 12.6 → 20.1 s. Bots only, with 8 free cores; the rules check and pool start-up come on top, as today.
- **Playtest stage** (4 × 1000 per side over 8 workers): 3.4 (planted), 6.4 (paper) and 7.6 (digital) CPU s more, so about +0.5 to +1 s. One worker's share of a batch (125 per side, fresh arena) agrees: digital 1.81 → 1.85 s of rounds (its cache cost doesn't grow at this size), paper 0.09 → 0.30 s, about +0.8 s over 4 batches.
- **Limits:** a lower hit chance makes fights last longer with the bots standing still; it doesn't send bots to new cells. Bots that play for X (#358) will stand on cells near X that today's bots never reach, so the digital sample's cache cost may grow further (about 2.3 s per option at 1000 per side in this experiment). #358 re-measures with the real bots.
- **Decided (2026-11-29):** keep the 90 s limit and add a cap on ticks per option in #358, so a map where most rounds time out can't break the 40 s budget. **Other options, if 40 s still doesn't hold:** screen at 500 rounds per side instead of 1000 (about halves the screening part); stop screening an option early once it is clearly out of the best few; use more workers (the machine has 14 cores, the pool takes 8). For timeouts (row 15): a shorter time limit helps only in proportion (60 s gives about 80 to 95 s in the worst case, still over 40 s); a cap on ticks per option, or stopping an option once most of its first rounds time out and reporting that the bots can't finish rounds on this map, would hold the budget.

## Playing for X: slower fights, the anchor retakes X (2026-11-30, #358; confirmed by the user)

**Decision:** fights get slower with distance and a bot takes one more hit, and the anchor leaves its spot only to retake X. The objective rules (§20.1: 4 m, 8 s, 90 s) stay, and so do the lanes and today's anchor spot. A fix-round option stops after a tick cap.

- **Hit chance** 0.7 · e^(−d / 9 m), at least 0.06 (was 0.7 − d / 70, at least 0.12); **HP 4** (was 3). Cover, moving-shooter and moving-target factors unchanged. At 0 / 5 / 10 / 20 / 29 / 40 m: 0.70 / 0.40 / 0.23 / 0.08 / 0.06 / 0.06 (was 0.70 / 0.63 / 0.56 / 0.41 / 0.29 / 0.13). Two bots standing 10 m apart now kill each other in about 4 s instead of 1.4 s.
- **The anchor leaves for X** only when it is its team's last bot, or when nobody of its team is on X and the enemy's clock has reached 4 s (half the capture time). Was: after 45 s, with 2 bots left, or with any bot within 6 m of X after 20 s. `CONTEST_RADIUS_M` is gone. An anchor that sees an enemy stands and shoots first, as every bot does.
- **Tick cap per option:** `run(..., max_ticks=N)` plays the rounds in one process in pairs (one of each arrangement) and stops after the pair that reaches N ticks, so both halves stay equal and the result depends on the seed only. The result's `rounds` is what was played, and `capped` says it stopped early. A fix-round option passes N = 2 × rounds × 120 (`max_ticks_per_round` in `config/fix_rounds.toml`, 30 s of play a round on average). Ranking is unchanged (draws are left out of the shares); Luna's map text says when an option stopped early and how many of its rounds were draws at the time limit; the card carries `capped` and `rounds_played` (`docs/api.md`), and the option card shows both.
- **Not done:** an anchor spot that watches X from cover (it made the #149 cover cost its owner about 19 points; the #149 criterion moved to #397); a "keep walking" rule (the result flipped with its threshold); a "peek from a corner" factor (5 times the CPU without a table); staging.

| # | Situation | Bot behaviour | Why | Test |
|---|---|---|---|---|
| 1 | The anchor's spot | Today's hold spot (unchanged) | The watch-from-cover spot was dropped | existing lane tests |
| 2 | Anchor at its spot, teammates alive, nobody on X | Stays; shoots whoever it sees | Watching, not chasing | `test_the_anchor_leaves_its_spot_only_to_retake_x[watching]` |
| 3 | B alone on X, B's clock 3.75 s, A has 3 bots left | A's anchor stays | Rushers retake first | `[B under half way]` |
| 4 | Same, B's clock reaches 4 s at the end of a tick | A's anchor starts walking to X in the next tick's moves, unless it sees an enemy (then it shoots first) | Retake before B captures; the clock is settled after the moves | `[B half way]` (`retake()` only) |
| 5 | B's clock at 5 s, paused because an A bot is on X | A's anchor stays | X is contested, not lost | `[A contests]` |
| 6 | A's anchor is A's last bot | Walks to X | Only a capture or an elimination wins | `[last bot]` |
| 7 | A rusher reaches X | Stops on X; leaves only by dying (unchanged) | Hold X to run the clock | `test_a_spawn_next_to_x_captures_at_7_75_s` |
| 8 | A walking bot sees an enemy at any range | Stops and shoots (unchanged) | No "keep walking" rule | `test_bots_in_sight_stand_and_shoot` |
| 9 | Shooter and target standing, no cover, at 0, 10, 29, 40 m | Hit chance 0.70, 0.23, 0.06, 0.06 per tick | The curve above | `test_hit_chance_falls_with_distance_to_a_floor` |
| 10 | A bot is hit 3 times, then a 4th time; another is hit by two shooters in one tick | Lives, then dies; two hits count as two | HP 4 | `test_a_bot_survives_three_hits_and_dies_on_the_fourth` |
| 11 | Mirrored map, a seed and the same seed from the other spawn | Mirror image of the round | Unchanged property | `test_mirrored_map_gives_no_spawn_an_edge` |
| 12 | Every round times out (spawns in closed rooms), 100 rounds per side, cap 24000 ticks | 34 rounds per side (pairs of 2 × 360 ticks), `capped` | The pair that reaches the cap is the last | `test_the_tick_cap_stops_an_option_whose_rounds_time_out` |
| 13 | Rounds stay under the cap | Same result as without a cap, `capped` false | The cap only stops | `test_the_tick_cap_changes_nothing_below_it` |
| 14 | A walks a 1.6 km zigzag all round, B waits in a closed room (every round a timeout, bots moving and checking sight every tick), 20 rounds per side | Ticks played at most the cap plus one pair | The cap counts ticks, whatever a tick costs | `test_the_tick_cap_bounds_the_work_where_bots_walk_all_round` |
| 15 | A capped option with decided rounds (spawns 48 m apart behind low covers, about 167 ticks a round) | Shares from the rounds played, the same as a shorter run on the same seeds; ranks as the same numbers uncapped | Ranking reads shares, not round counts | `test_a_capped_run_reports_the_rounds_it_played_and_ranks_by_them` |
| 16 | Paper and digital samples, seed 0, 300 rounds per side | Median round at least 20 s | The goal of #358 | `test_a_median_round_lasts_at_least_20_s_on_the_samples` |

**Measured** (1000 rounds per side, seed 0, seed 1 in brackets; spawn_a side; main → this change):

| Map | Median round | Endings (of 2000) | Spawn_a side | Ticks per round |
|---|---|---|---|---|
| Paper sample | 5.25 → 22.75 s (22.75) | elimination 2000 → 2000 | 50.3 → 49.8% (49.8) | 23 → 98 |
| Digital sample | 7.5 → 21.5 s (22.0) | elimination 2000 → 1749, capture 251 | 41.5 → 51.3% (51.0) | 32 → 90 |
| Mirrored | 8.0 → 16.75 s | capture 0 → 1060 | 51.1 → 51.3% | 33 → 70 |
| Mirrored, A's low cover removed | identical rounds to the mirrored map, as before (#397) | | | |
| Planted, only B covered | 7.75 → 17.5 s | capture 0 → 454 | 13.0 → 18.6% | 32 → 73 |
| Off-lane cover only on B | 8.0 → 16.75 s | capture 0 → 980 | 25.0 → 28.1% | 33 → 69 |
| No cover on A | 11.0 → 23.4 s | capture 18 → 303 | 16.7 → 15.2% | 47 → 98 |
| X near B | 9.75 → 19.25 s | capture 425 → 900 | 27.1 → 28.2% | 43 → 78 |
| Open box, spawns 45 m apart in sight | 9.5 → 22.75 s | elimination 2000 → 2000 | 49.5 → 50.0% | 41 → 97 |

- **Both samples reach 20 s, mainly because fights are slower, not because bots play for X:** on paper every round still ends by elimination; its spawns see each other at 29 m and most of the round is that standoff at the 0.06 floor. The digital sample ends 13% of its rounds by capture.
- **Verdicts:** the digital sample changes from unfair (41.5%) to fair (51.3%, 51.0% on seed 1); paper stays fair; the planted maps stay far below 45% (the sanity tests pass). No round timed out on these maps.
- **The tick loop** works out each pair's sight and distance once per tick instead of twice: the same rounds (checked on 1000 seeds on four maps), about 20% less CPU.

**Speed.** A whole fix round's bot work, as `BotRound` plays it (rules check, fresh arena and rounds per option, 8 workers): two model calls of 15 options at 1000 rounds per side, then 3 re-tests at 4000. Wall time, load 5 to 7 on 14 cores (quiet):

| Map | Fix round's bot work | Per option at 1000 / 4000 per side (CPU, one process) |
|---|---|---|
| Paper sample | 16.2 s | 2.2 / 6.7 s |
| Digital sample | 26.7 s | 4.1 / 8.7 s |
| All timeouts, bots stand (rooms), capped at 334 / 1334 rounds | 20.9 s | 2.7 / 9.3 s |
| All timeouts, A walks all round (zigzag, row 14), capped at 334 / 1334 | 19.6 s | 2.6 / 8.3 s |
| Every bot fights from the first tick (standoff, row 15: 167 ticks a round, 0.3% timeouts), capped at 719 / 2856 | 16.9 s | 2.1 / 7.7 s |

Before this change, about 7 s (paper) and 20 s (digital) by the same arithmetic in #356, and 120 to 145 s on a map where every round times out. All are under 40 s with about 13 s to spare; the slowest is the digital sample, which the cap doesn't touch, so neither a lower cap nor screening at 500 rounds per side is needed. A capped option costs at most 2 × rounds × 120 ticks; the three capped maps above cost 8 to 11 µs a tick, whether bots stand, walk or fight. The 13 to 26 µs measured earlier in this work came from load 18 to 36 and cold sight caches (the digital sample); at 24 µs a tick a capped worker would need about 46 s, so a machine that busy is past the budget on any map, capped or not. The playtest stage's 4 × 1000 per side on the pool took 5.4 s (paper) and 16.8 s (digital) wall at load 22 to 32, and 600 + 600 rounds in one process 1.8 s and 3.4 s (the 10 s target holds; the serial timing test was not run here).

## Cover near X (2026-12-01, #397; confirmed by the user)

**Decision:** no bot change. Cover helps whoever fights behind it: a bot gets the shield when a low cover lies between it and the shooter, at its spot or within a 3 m walk (#149). Bots don't leave their spot or lane to reach cover, so a cover helps a team only where its bots already fight. On the mirrored map every kill in 300 traced rounds was within 15 m of X.

**Accepted limit:** a cover that only looks over X from 13 m or more, where no fight reaches, changes nothing (0 of 79,194 shots used its shield). Making the anchor hold X from cover was costed in #358 (it lost its owner 19 points) and not built.

Mirrored map, spawn_a share, 500 rounds per side, seed 0:

| # | Case | Today | Rule |
|---|---|---|---|
| 1 | Plain map, both low covers | 50.9% | 45-55% |
| 2 | Only A's cover, 13 m from X, "only looks over X" | 50.9%, the same rounds as row 1 | No change (accepted limit) |
| 3 | #149's off-lane cover, 1 x 1 m, 4.4 m from X, only on A's side (only B's: 27.6%; both: 51.5%; neither: 50.9%) | 73.8% | Helps its owner (`test_cover_off_the_lanes_on_a_side_moves_its_share_up`) |
| 4 | A cover seeing X from both sides, on the mirror line | 50.6% | 45-55% |
| 5 | Cover far from X or off the fights | As row 2 | No change |
| 6 | Cover in the doorway A's rushers use, 15 m from X | 39.6% | The cover's shield never applied; it moved B's anchor spot (5 m from X instead of 10 m). Traced in #429 (below) |
| 7 | A map with no X | | Can't happen: the objective is required |
| 8 | X inside a full cover or wall | | Nobody is ever on X (§20.1); the cover rule is unchanged |

## A doorway cover moves the other team's anchor (2026-12-01, #429; accepted limit, confirmed by the user 2026-12-01)

**Decision:** no bot change; an accepted limit. A low cover that blocks ground on a route can move the other team's anchor to another hold spot, and that swung the share by 13–14 points on the doorway placements measured, although nobody fights behind the cover. A fix round reads that swing as the cover's effect. No score change tried removed it beyond one map (see "Tried, not built" below).

**Map:** `mirrored()` without its two side low covers, plus a 2 x 2 m low cover at x 18–20, y 21–23, in the doorway A's rushers use, 15 m from X. Spawn_a share, 500 rounds per side, seeds 0–4 pooled: **51.5% [50.1, 52.9] without the cover, 38.4% [37.1, 39.8] with it** (seed 0: 50.9% and 39.1%). The same cover at x 20–22 gives #397's 39.6% on seed 0 (37.2% [35.8, 38.5] pooled). So the plain mirrored map stays at 45–55% only without the doorway cover; that is the limit.

**Cause (traced): the route, not sight.** The bots' sight ignores low cover; the cover only blocks ground.
- A's rush lane, the route B's hold spot is scored against, moves from y 22.25 to y 20.75 inside A's spawn room to pass the cover (49 → 50 cells, 28.6 → 28.9 m).
- Through the doorway, B's spots then see more of it: the usual spot (39.75, 34.25), 10 m from X, sees 29 of 50 cells (was 23 of 49); the spot (35.25, 30.75), 5 m from X, sees 30. The one extra cell is (16.25, 20.75), 4 m inside A's spawn room.
- The score is cells seen + 3 next to low cover − 4 × openness. Without the cover the two spots tie on cells and the openness gap (0.125 points) decides; with it, that one cell decides (today's sampling: 15 against 14 of 25 samples, a gap of 0.875).
- The spot alone carries the swing: B forced to its usual spot on the map with the cover gives 51.1% and 48.1% (seeds 0, 1); B forced to the 5 m spot without the cover 39.7% and 42.1%.
- A second, smaller cliff: the score samples every (cells ÷ 25)th lane cell, so at 50 cells it samples half of them. It is not the cause here (scoring every cell gives the same move), but it moves spots by itself.

How often: of 36 placements of a 2 x 2 m cover around that doorway (x 18–23, y 17–24), 8 move an anchor's spot today (5 when every lane cell is scored). On the samples, a 2 x 2 m low cover beside a rush lane (every 3 m, four sides) moves the other team's anchor 10 of 48 times on paper and 9 of 52 on digital; the share effect there was not measured.

**What a cover no bot fights behind should change about the anchor's spot.** Mirrored map, B's spot; "margin 1" is the tie margin below.

| # | Case | Should | Today | Margin 1 |
|---|---|---|---|---|
| 1 | No cover | (39.75, 34.25), 10 m from X | yes | yes |
| 2 | Doorway cover; A's route moves 1.5 m inside its spawn room | No change: the ground near X to watch is the same | Moves to 5 m; 38.4% | No change; 49.1% [47.7, 50.5] |
| 3 | Doorway covers on both sides | Mirrored, no change | Both anchors move to 5 m (mirrored) | No change |
| 4 | `mirrored()`'s side covers, 13 m from X | No change | No change | No change |
| 5 | 1 x 1 m low cover next to B's spot | May move next to it (+3: anchors like cover) | Moves 0.5 m to (39.75, 34.75) | Same |
| 6 | Cover closing the doorway (x 19–21, y 17–23); A takes another way | May move: A's way in changed | (30.75, 36.25) | (38.25, 37.25) |
| 7 | Paper or digital, a low cover beside a rush lane | No change unless the lane moves far | Moves 10/48, 9/52 | Moves 10/48, 8/52 |

**Tried, not built** (throwaway scripts, no model calls):
- **A tie margin:** spots within a margin of the best score count as equal and the anchor takes the one nearest 10 m from X. Margin 1 fixes the doorway case (49.1% against 51.5%) but only by 0.125 points, and barely helps on the samples (10 → 10 of 48, 9 → 8 of 52); margin 3 moves no spot of the 36 but also moves the plain map's anchors. Every margin moves anchor spots on all four fixture maps, so the recorded fix runs would need a live re-record.
- **Scoring the anchor differently:** hit chance by distance, all three enemy lanes, only the lane near X, samples by metres, the lane widened to a 2 m band. None fixes the doorway case; 5 to 12 of 36 placements still move a spot.

**Seen on the way, not fixed here:** the digital sample reads 43.1% on today's main (seed 0, 1000 per side) against the 51.3% #358 recorded; traced in [the next section](#the-digital-sample-reads-43-not-51-2026-12-01-477-confirmed-by-the-user-2026-12-01).

## The digital sample reads 43%, not 51% (2026-12-01, #477; confirmed by the user 2026-12-01)

**Decision:** keep the wall cell-edge rule (#428) and record 43% as the digital sample's reading on today's bots; it depends on where walls fall on the 0.5 m grid. Steadier bots under sub-cell moves are #480.

**Finding:** before 28f1f39 the digital sample read fair at every grid alignment tried (48.4–53.7%). On main, the drawing as drawn, where some walls touch cell lines exactly, reads 43.1% (seed 0, 1000 per side), and the playtest stage pools it to 44.5% and 42.9% (seeds 0–3, 4–7), below the fair band. Paper doesn't move.

**The commit:** 28f1f39, "a wall that only touches a cell no longer blocks it" ([map area](map-area.md#float-noise-at-a-cell-edge-428)). Found by bisecting main's first-parent commits from #358's merge (2609b17), seed 0, 1000 rounds per side: 2609b17 and the 3 commits tested between it and 28f1f39 (the last one its parent) read 51.3%; 28f1f39, the commit after it and main read 43.1%. On today's main with that tolerance set back to 0 in the process, digital reads 51.3% again, so nothing later adds to it.

**Why (traced):**
- The change frees 2 cells of the digital sample, each touched by a wall's edge exactly: x 54.0–54.5, y 19.0–19.5 and x 34.5–35.0, y 29.5–30.0. Nothing else in the arena changes: the same openness map, rush and careful lanes, hold spots and walk lengths.
- Each team's flank lane (the route that avoids ground within 4 m of its rush lane) now runs through one of them. A's flank lane walks 0.5 m further north along a wall for about 3.5 m near (33, 30); B's turns the corner near (54, 19) one cell sooner and runs up to about 1.8 m from its old line down to (48, 24). Both are one cell shorter.
- The lanes carry the whole swing. On 28f1f39's code with the old flank lanes put back (seed 0, 1000 per side):

| Flank lanes | Spawn_a side |
|---|---|
| both new (main) | 43.1% |
| A's old, B's new | 48.8% |
| A's new, B's old | 47.4% |
| both old | 51.3% (as before) |

**The reading depends on the grid.** The whole drawing moved by 10 to 40 cm (walls, covers, markers), seed 0, 1000 per side, before and after 28f1f39:

| Moved by (x, y) m | 0, 0 | 0.1, 0 | 0, 0.1 | 0.1, 0.1 | 0.2, 0 | 0, 0.2 | 0.25, 0.25 | 0.3, 0.1 | 0.1, 0.3 | 0.4, 0.4 | Mean |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Digital, before | 51.3 | 53.7 | 50.4 | 52.0 | 51.5 | 53.0 | 52.2 | 52.3 | 52.4 | 48.4 | 51.7 |
| Digital, main | 43.1 | 45.9 | 50.4 | 52.1 | 46.4 | 53.0 | 52.2 | 52.3 | 52.4 | 48.4 | 49.6 |
| Paper, main | 49.8 | 49.8 | 49.7 | 49.7 | | 49.8 | 49.8 | | | | |

- On main, moves of 10 to 40 cm spread digital over about 10 points (43.1–53.0; before 28f1f39 about 5, 48.4–53.7); the largest step between two moves 10 cm apart is 7.3 points (0, 0 → 0, 0.1), before 2.6 (0, 0.1 → 0, 0.2). 28f1f39 changed the three readings with y not moved, where walls touch cell lines exactly (and 0.1, 0.1 by 0.1 point). Paper's rounds end in the spawns' standoff, so its lanes matter little.
- The playtest stage (4 × 1000 per side, seeds 0–3 and 4–7), spawn_a side pooled: 50.4% and 49.3% before, 44.5% and 42.9% on main, below 45%.

**No code bug found:** 28f1f39 decides an exact touch the same way every time (its purpose), and a cell a wall only touches is free ground; the bots then read a map 2 cells larger and pick slightly different flank lanes. What makes that matter is that one fixed flank lane per team, picked on 0.5 m cells, decides where every flanker walks in every round, so a half-metre shift of that lane moves the share by 4 to 6 points: the same kind of limit as the doorway cover above. The user accepted 43% as this map's reading on today's bots.

**Checked:** the recorded fix runs (paper, no cover on A, X near B) don't include the digital sample; `test_fix_runs_recorded.py` and `test_bot_games.py` pass on main. No behaviour changed here, so no eval row and no re-record.

**Options the user chose from** (option 1 chosen; option 3 is #480):
1. Keep 28f1f39's rule and accept 43% as the digital sample's reading on today's bots, noting it is sensitive to the grid. No code change.
2. Change the exact-touch rule back to blocking (map area): digital returns to 51.3%, but #428 measured that this direction changes the questions of 68 rather than 19 of 6000 random outlines and adds a map that differs in pieces.
3. Make the bots steadier under sub-cell moves: play each option on a few grid offsets and pool them, or pick flank lanes per round among near-equal routes. This changes every seeded game, so the three recorded fix runs need a live re-record (73 Luna requests, about $0.06 last time) and a time check against the 40 s fix-round budget.

## Four placements of the drawing, pooled (2026-12-02, #480)

**Decision:** on a map under both lines below, every playtest (the stage, a fix round's options and re-tests) plays the drawing at 4 sub-cell placements and pools the rounds. Each placement is the drawing moved on a sheet one cell larger (`placed` in `arena.py`), so nothing leaves the sheet, also not a wall on its edge. The placements are (0, 0), (¼, ½), (½, ¾) and (¾, ¼) of a cell: each axis sits at all 4 quarter-cell positions once. Pair *i* of a run's rounds plays on placement *i* mod 4 (`playtest.arenas`), so the seeds, the tick cap, the parts a fix round splits over idle workers and the worker count all work as before. Kill and frame positions are moved back onto the drawing. A larger map plays as drawn, as before.

- **The lines** (`playtest.placeable`): under 40,000 cells (confirmed by the user) and at most 150 walls and cover edges (a cap set from the timings below, chosen with the user over a cells-times-edges line, which a 47 × 47 m map with every blocker passed at 42–45 s).
- **A placement differs from the drawing only by the sub-cell move:** a cell whose centre, moved back, lies off the drawing's own grid is off the map, and the openness map's probe pattern is the drawing's, moved with it (a first version took the larger sheet's pattern, so the probe rows moved and the openness map differed by up to 0.37). Placement (0, 0) is the drawing as drawn: a test checks on the four fixtures that its ground, openness map and lanes are the same and that it plays the same 40 rounds on each side.
- **Arenas kept across parts:** a process keeps the arenas of its last 4 layouts, so another part of an option it already played (its re-test, or a second part of a split re-test) doesn't build them again. Kept arenas only have warmer sight caches, which never change a round.

**Why:** a reading should not hang on where walls fall on the 0.5 m grid. Moving the whole drawing by 0 to 0.4 m (25 moves, 4 × 1000 per side) spread the digital sample over 43.2–53.7% (sd 3.2 points, against 0.56 from the round count). The flank lanes carry part of that, the anchors' hold spots another part, and the rest is sight and cover read from cell centres: with every lane and both hold spots of the 53.4% move put into the drawing as drawn, it read 48.4%, not 53.4%. So choosing among several flank lanes per round can't fix it, and measured, it didn't (8 noisy flank routes per team: 43.5–53.3%). Pooling over placements averages over where the grid falls, whatever the bots read from it.

**Example cases** (posted on #480; spawn_a side, 4 × 1000 per side, 25 moves of 0 to 0.4 m; the planted maps moved on a sheet one cell larger, since their walls lie on the sheet's edge):

| Map | Before: range (sd) | After: range (sd) |
|---|---|---|
| Digital sample | 43.2–53.7 (3.2); as drawn 44.5 | 48.4–51.6 (0.8) |
| Paper sample | 49.8–49.9 | 49.8–49.9 (its rounds end at the spawns) |
| X near B after fix round 1 (the run recorded on 2026-12-02) | 22.1–46.4 (8.0): a row of cells along the bottom wall that the wall only touches at y + 0.2 m frees, and B's hold spot moves 1 m | 38.3–43.0 (1.4) |
| No cover on A after fix round 4 (the run recorded on 2026-12-02) | 48.8–53.6 (1.2) | 49.0–51.3 (0.7) |

Tried (as a prototype): 2 placements on the diagonal (46.8–52.7%) and 5 (47.4–50.4%); 4 is the cheapest that keeps digital within about 3 points.

**The digital sample's verdict changes:** as drawn, the playtest stage's spawn_a side reads 49.1% and 47.7% (seeds 0–3 / 4–7) instead of 44.5% and 42.9%, and team A as laid out / swapped 49.3 / 51.2% and 47.3 / 51.8%, all inside the fair band; #477's 43% came from this sensitivity. Paper as drawn: 49.9%, unchanged.

**Cost and the cap:** each option, and each part of a re-test split over idle workers, builds 4 arenas instead of 1; below 100,000 cells there are no shared openness counts. At these sizes the cost follows the number of walls and cover edges more than the cells. A fix round's bot work, as #404 timed it (2 calls of 15 options at 1000 per side, then 3 re-tests at 4000 split over 8 workers; each option moves spawn B a little), at the placements, under the machine-wide lock (load 7–13), not a quiet machine. *band*: walls and thin full covers spanning the map corner to corner (the slowest sight work found); *short*: 2 m walls and 1 × 1 m low covers on a lattice; *covers*: low covers first; *sealed*: band with spawn B boxed in.

| Sheet | Layout | 100 | 150 | 200 | 300 | 550 |
|---|---|---|---|---|---|---|
| 30 × 30 m | band | 8.7 s | 10.4 s | 13.5 s | 19.0 s | 33.3 s |
| 30 × 30 m | sealed | | | 11.5 s | | |
| 47 × 47 m | band | 13.3 s | 15.8 s | 18.9 s | 25.3 s | 41.4 s |
| 47 × 47 m | short | | | 13.8 s | 14.6 s | 64.5 s |
| 47 × 47 m | covers | | 12.4 s | 10.6 s | 19.3 s | |
| 47 × 47 m | sealed | | 14.3 s | | | |
| 80 × 113 m (portrait page) | band | 20.0 s | **25.7 s** | 30.1 s | | |
| 99.5 × 99.5 m | band | | 25.1 s | 29.7 s | | |
| 99.5 × 99.5 m | short | | | 19.7 s | 21.6 s | 27.3 s |
| 99.5 × 99.5 m | covers | | 15.6 s | | | |

The cap is 150: the worst case found at or under it is 25.7 s (band on a portrait page), against 30.1 s at 200 and up to 64.5 s at 550. The samples have 30 walls and cover edges each (the planted maps 26 and 38), so a sketch about five times as busy still plays at the placements; the digital sample's bot work is 8.3 s as drawn, 9.6 s at the placements. Maps at the size caps play as drawn, so their 40 s fix round and 90 s playtest are unchanged.

**Limit:** a map past either line (for example 100 × 100 m, or a sketch with more than 150 walls and cover edges) still reads with the grid's sensitivity.

**Since #647** a map within both lines plays 16 versions, X and both spawns nudged up to 0.5 m, 4 at each placement ([fix rounds](fix-rounds.md#x-and-the-spawns-spread-05-m-a-play-on-the-edge-says-borderline-647)). The versions at a placement share their openness probes, so the busy map above (80 × 113 m band, 150 blockers) builds an option's arenas in 5.2 s and its fix round's bot work takes 33–34 s against 20–24 s before (18 and 26 options): under 40 s, so the spread has no blocker line of its own; maps past these lines play as drawn, with no spread.

## Flankers mix two distinct routes (2026-12-04, #648)

**Confirmed by the user (2026-12-04), as recommended:** the rule below, T = 0.07, one route choice per team per round, no third route; the 3.9-point steps left by the mix alone are accepted because #647's spread on top takes them under 3. Built in #654 (below).

**Built (2026-12-04, #654):** `app/bots/flank.py`. An arena finds both teams' second routes once when it is built; `play_round` draws each team's flank lane from `Random(seed + 1)`, team A's slot first, before the round's own dice, which it never touches.

- **The cheapest route is today's flank lane.** Walking today's side of the two-layer field gives exactly that lane in all 400 arena-teams checked (the four samples, v2, v3 and the four hand-built maps, at the 4 placements and the 16 versions), as it did in the spike's 3992 pairs. On those 400 the second route, its island, Δ and separation equal the spike's `routes.py` exactly.
- **Pruning, exact:** islands are tried by a lower bound, the cheapest route through a cell on a cut today's lane doesn't cross (every route on the other side crosses it; from the flank field from X and one more field to the spawn). The search stops at the first bound above the best distinct route found so far, and a field stops growing at that route's cost. A test checks that the pick equals trying every island.
- **Ceiling (confirmed by the user, 2026-12-04):** a second route costing more than 1.5 × today's flank lane is not looked for. A speed limit with no visible effect: such a route's Δ is above 0.5, its share under 0.08 %, so it never changes which route is picked. The 30 % costlier case (+27 to +37 %) is inside it. A team whose only distinct route is above it flanks as today.
- **Cost of the search per arena, both teams:** busy band (#647's busiest test map) 0.005 s, paper 0.005 s, v2 0.009 s, the size-cap map 0.03 s; a placeable 90 × 90 m map of 144 separate 5 m walls 0.23 s (1.7 s trying every island).
- **A fix round on the busy band** (`round_time.py`, 26 options, 8 workers, load 5–6): bot work 33.2–33.6 s on main → 33.9 s, the whole round 66.4–66.5 → 66.9–67.1 s. The 40 s for the bots' work holds. The band is one island, so it shows no pruning; on the 144-wall map one option's 16 arenas take 2.5–2.7 s on main → 5.5–5.7 s (`time_arenas.py`, load 8–16), about 2 × the build there.
- **Recorded fix runs:** re-recorded for #654 (51 live requests, $0.0399); all three met the goal then. #635 and #658 changed them again, see [fix runs](../evals/fix-runs.md).
- **No second route, today's rounds:** the four hand-built maps play the same 200-round playtest on main and with the mix (whole result equal); a test pins main's wins on the one-door maps.
- **#641's grid with the spread, the app's `run`** (seed 1250, 4000 per side, 16 versions): the largest 0.25 m step 8.1 → 2.9 points, steps of 3 or more 22 → 0 of 144, mean 1.6 → 0.8, range 49.5–72.3 → 56.4–68.6. Both sides equal the spike's numbers for the spread alone and with the mix.
- **Samples:** digital 48.4 → 49.2 %, paper 49.4 → 49.4 %. Whiteboard 74.9 → 67.8 %, arena fixture 69.1 → 67.8 %, v2 67.1 → 62.9 % (62.1–63.6), v3 55.8 % borderline → 58.1 % (56.4–59.8), unfair and no longer on the edge (v2 and v3 one miss each).
- **Low cover a flanker's second route passes now plays:** on whiteboard-round-3 the shrinks of low cover 2 to 50 %, 75 % and 80 % no longer play alike, because A's second route runs past it. The card tests now shrink low cover 3 (80, 82 and 85 % play alike at a re-test).

**Rule:** each round, a team's flankers take its cheapest flank route or the cheapest *distinct* alternative. The alternative's share is 1 / (1 + exp(Δ / T)), where Δ is its extra flank cost as a fraction of the cheapest and T = 0.07. A second route costing more than 1.5 × today's flank lane isn't searched (a speed limit: its share would be under 0.08 %). Evidence and every number: [spike](../spikes/2026-12-flank-mix/README.md).

- **Island:** a group of cells a bot can neither walk nor see through (a wall, a full cover or ground off the map), 8-connected, not touching the sheet's edge, at least 4 m long. Low cover doesn't count: bots see over it.
- **Distinct:** two routes from a spawn to X pass at least one island on different sides, and somewhere lie at least 6 m apart (some point of one is 6 m from every point of the other).
- **Second route:** for each island, the cheapest route on its other side, found exactly on a two-layer field (cell, side of the island's cut); the cheapest of the distinct ones. If there is none, flank as today.
- **Why these lines:**
  - **6 m:** on the measured maps, near-copies (a parallel corridor behind one wall, the other side of a crate) run 3.6 to 5.1 m apart, and real alternatives 9.4 m or more.
  - **4 m and no low cover:** without them, a pillar or crate in a room with one door gives a second route 12 m apart. The flank routes really split before the door, north and south of the rush lane, and the small island only labels them.
  - **No pick changes on the measured maps:** the smallest island there is 6.5 m.

| Case | Measured | Second route |
|---|---|---|
| v2, A: 36 m west of the wall vs 53 m round its east end | 53.1–53.9 m, 12.4–12.8 m apart, +1.6 to +3.8 % | distinct, share 37–44 % |
| v2, B: round the west vs the east end of the full cover | 9.4–9.7 m apart, +0.9 to +2.7 % | distinct, share 40–47 % |
| Two lines 1–3 m apart in one open area (a 1 m crate or pillar between) | no island 4 m long | none |
| A parallel corridor behind one wall (v3, A) | 4.6 m apart, +1.1 % | none (under 6 m) |
| Only one way to X (a room with one door, a crate or pillar inside) | no island 4 m long | none: flank as today |
| Alternative 30 % costlier (paper sample, B) | 14 m apart, +27 to +37 % | distinct, share 0.5–2 % |

**Measured:**

- **#641's grid:** the largest 0.25 m step falls from 11.4 to 3.9 points, and the steps of 3 points or more from 40 to 2. **Criterion 2's "no step above 3" is not met alone.** Both steps left are real (3.1 and 3.5 at a second seed). They trace to A's long route switching sides of the low cover near X, a 4 m switch the rule treats as one route.
- **Samples:** digital 49.1 → 49.4 %, paper 49.4 → 49.4 %.
- **Walkthrough drawing:** v2 61.8 → 60.4 % and v3 50.5 → 57.9 %, so round 2's card would no longer read fair. The whiteboard sample goes from 75.2 to 65.5 %.
- **Stacked with #647's spread:** criterion 2 is met at T = 0.07. On the whole grid the largest step is 2.9 and 2.3 points at two seeds, with none at 3 or more. The spread alone gives 8.1 and 8.3, with 22 and 24 steps at 3 or more.

**Open questions (recommended answers):**
1. Is the rule above what "distinct" means? *Yes: the other side of a wall, full cover or map hole at least 4 m long, and 6 m apart somewhere.*
2. T? *0.07: 1–3 % apart plays 39–49 % and 30 % plays under 2 %. Stacked with the spread, 0.07 is the smallest T measured that keeps every step under 3 at both seeds.*
3. Accept the last 2 steps (about 3.5 points) when the mix runs alone? *Yes: they come from a 4 m switch round a crate, which no 6 m line can separate. #647's spread on top takes them under 3.*
4. One route for all of a team's flankers each round, or one draw per flanker? *Per team, as measured.*
5. Mix a third route too? *No: one within 3 % of the second appears in 4 % of arena-teams, and only when the second is already 4.6 % or more costlier.*
6. Still worth building with #647 in? *Yes, if the share should stop jumping: the spread alone leaves steps of up to 8.1 points on the grid, and the two together keep every step under 3. It costs about 0.2 s an arena on v2, and an implementation needs to prune islands for busy maps (2.1 s on a 122-island lattice). It changes every seeded game on maps with a near tie, so the fix runs need a re-record.*

## Playtest time at the size caps (2026-11-30, #384)

**Decision:** a time budget. The playtest of a map within the size caps takes at most 90 s wall on this machine with 8 workers (`BUDGET_S` in `playtest_stage.py`), about twice the slowest map found (44 s). The stage's backstop `TIMEOUT_S` drops from 900 s to 270 s (3 times the budget, room for a busy machine): a run that trips it fails with "The bots took too long on this map; a smaller map or fewer long walls plays faster", which the UI shows under "Playtest stopped with an error". No fewer rounds on big maps: measured, the rounds were not what cost time. The arena (an openness map and hold spots over 250,000 cells) and the first sight checks were, and each of the playtest's 4 batches started a new pool, so each of 8 workers built its arena and filled its sight cache 4 times. Two changes that leave every result unchanged brought the five maps at the caps below to 10 to 44 s (the four measured on main took 57 to 293 s; the samples now about 1.5 s): the batches share one pool, and the bots check sight faster with the same answers.

**What bounds it:** a round lasts at most 360 ticks (the 90 s limit), so the stage plays at most 8000 × 360 ticks (the walls map, every round a timeout: 11 s); the arena is built once per worker, 8 in parallel. The arena's cost depends on how far the blockers reach, not how many: a wall or cover edge whose box covers most of the map has to be checked against nearly every sight line of the openness map, a short one only against the lines near it. The slowest map found puts all 150 walls and 400 cover edges nearly corner to corner, 0.02 m apart (arena 32.5 CPU s, playtest 44 s); a serial test plays it through the stage and asserts the budget. One pair's sight check costs about 0.03 to 0.04 ms on every map measured. These are measured maps, not a proof: a layout costlier than the band would take longer, up to the 270 s backstop.

- **One pool for all batches:** `runs(layout, rounds, seeds)` plays `run` for each seed in turn on one pool; each worker keeps its arena and sight cache from batch to batch. The playtest stage's child calls it once. Same results as one `run` per seed (the worker count never mattered).
- **The bots' sight (`PairSight` in `arena.py`):** one pair is checked against all walls and cover edges at once as arrays (it was a loop over them); many targets (the openness map, hold spots) skip the blockers their sight lines can't reach (a line's box, grown by the blocker's radius plus 10⁻⁶ m, must meet the blocker's box). The arithmetic per blocker is the rules' `Sight` term for term, so no float rounds differently. The rules' `Sight` is not changed.
- **Same results, checked:** the playtest stage's full report for the paper, digital and two planted samples, fix rounds 0 and 1 (4000 rounds per side each), is equal to main's; on the caps maps below its win shares, round lengths and endings match main's. Against the rules' `Sight`: 10,000 pairs per map at the caps (random points and points on and just off every wall and cover end) with no difference, 300 rounds per caps map round for round (200 on dense), and the openness map and lanes of every map below; tests in `test_bots_big_maps.py` do the same on the samples and a crowded 60 x 40 m map.
- **Fewer rounds would not have helped:** the city map at 4 × 250 rounds per side took 226 s on main (4 × 1000: 293 s).

**Maps at the caps** (250 x 250 m, 150 walls, 100 covers of 4 corners; built by a throwaway script): *city*, an outline, 24 buildings with doorways, boxes in the streets, spawns in opposite corners, X in the middle (lanes 183 m, median round 52 s); *open*, an outline, 146 short walls and 100 small covers scattered, X in a third corner (lanes 231 m, median round 60 s, bots see each other late); *walls*, the layout of `test_a_layout_at_the_caps_checks_in_seconds` (150 crossing 80 m walls; its spawns are sealed in, so every round times out); *dense*, an outline, 146 diagonal 40 m walls at random and 100 full 1 x 1 m covers, spawns 240 m apart on one side (median round 45 s); *band*, the slowest found (`slowest_at_the_caps` in `test_bots_big_maps.py`, from the review): an outline, then 146 walls and 100 thin full covers laid nearly corner to corner 0.02 m apart, spawns and X on one side (every round ends by capture, about 20 s); at no spacing it plays about as long. Spaced 0.3 m apart (a band about 31 m wide) it took 34 s through the stage (arena 25 s); variants of that wider band: X sealed inside it and the spawns on either side (every round a timeout) 32 s; spawns at equal distance from X (every round an elimination) 33 s; 1 x 1 m full covers in place of the thin ones 21 s (arena 15.7 s), low ones 18 s (4 batches on the pool, without the stage's child). The playtest stage as a run plays it (4 × 1000 per side, 8 workers), wall time and the children's CPU, machine load (1-minute average, start to end) in brackets, 14 cores: A fix round's bot work on these maps: city, open and walls in #404 (below); band and dense in #434.

| Map | Playtest, main (load) | Playtest, now (load) | Arena build (CPU, one process), main → now | One new sight check, main → now |
|---|---|---|---|---|
| Paper sample | 4.5 s, 34 CPU s (3) | 1.5 s, 10 CPU s (4 to 5) | 0.5 → 0.2 s | 0.52 → 0.029 ms |
| Digital sample | 11.3 s, 87 CPU s (4 to 5) | 1.7 s, 12 CPU s (5) | 0.8 → 0.3 s | 0.56 → 0.028 ms |
| City | 293 s, 2309 CPU s (3 to 9) | 10.1 s, 79 CPU s (5 to 6) | 26.7 → 6.4 s | 3.7 → 0.033 ms |
| Open | 212 s, 1685 CPU s (15 to 10, partly beside a test run) | 12.0 s, 94 CPU s (6) | 36.6 → 8.1 s | 5.1 → 0.041 ms |
| Walls (every round a timeout) | 57 s, 449 CPU s (3 to 7) | 11.1 s, 87 CPU s (6 to 7) | 10.1 → 7.0 s | 3.4 → 0.033 ms |
| Dense (every cover full, long diagonal walls) | 145 s, 1137 CPU s (7 to 9) | 10.5 s, 82 CPU s (2 to 3) | 14.6 → 6.9 s | 2.8 → 0.033 ms |
| Band (slowest found) | not measured | 44.1 s (4 to 7; the serial test) | not measured → 32.5 s | not measured |

On main the first batch of the city map took 73 s and each later one as long; with one pool the first takes 8.6 s and the other three 0.5 s each.

**A fix round at the caps was still over its 40 s** after this change: 67 s (city), 79 s (open) and 62 s (walls), against 14 s for the paper sample; on main the city took 459 s. Brought down, though not under it, in [#404](#a-fix-rounds-bot-work-at-the-size-caps-2026-11-30-404).

## A fix round's bot work at the size caps (2026-11-30, #404)

**Decision:** a cheaper arena and no second rules check, with every result unchanged. The scope is the #384 maps city, open and walls; the band and dense maps are #434. No fewer options on a big map, no arena cost counted against the tick cap, no more workers: each of those changes results or the machine's share. Measured quiet, the round is still over 40 s on all three maps (below).

- **What it cost** (CPU per option, one process, the #384 maps, measured at load 18 to 29): the rules check 1.7 to 3.3 s, the arena 7.4 to 8.7 s, the capped rounds 1.6 to 2.6 s at 1000 per side and 7 to 8.5 s at 4000. A round plays 4 waves of options on 8 workers (2 calls of 15) and then the 3 re-tests side by side, so the arena and the check sat on the critical path five times.
- **The arena's sight** (`PairSight._blocked_cells`): before the exact test, each blocker skips the cells its sight lines can't touch: outside the rectangle its box test keeps (the box test on cell centres splits into rows and columns), outside the cone from the probe to a circle around the blocker, or wholly on the probe's side of its line beyond its radius. The filters keep a margin (10⁻⁶ m and 10⁻⁹ relative) and only drop cells; the exact test on the rest is the same, so the answers are too. Hold spots test all blockers' boxes at once; the low-cover masks look only near each cover. Arena build 7.4 to 8.7 → 2.5 to 3.4 CPU s at the caps; the slowest map found (band) 41 → 19 s.
- **No second rules check:** validation already runs every rule on each option (`validated`, `variants`), so the bots take its failing must rules, and a re-test takes the first play's. The pool no longer runs the check for a fix round's options (the fences' play still does).
- **Same results, checked:** the arena (openness map, lanes, hold spots, cover masks), 12 `visible_cells` and 80 `visible_from` calls on city, open, walls, dense, band and both samples equal main's; the screening of a fix round of 2 × 3 cover moves (30 options) on city and open ranks the same options with the same playtests as main (no card came back there, so the re-tests at the caps were compared only through the samples' recorded runs); the 261 recorded bot games of the recorded fix runs are identical, and those runs pass unchanged; tests compare the sight with the rules' `Sight` at the caps and the masks with the whole-grid formula.
- **Not done here:** validation itself runs every rule on each version in the main process, one after another: about 3 s a version at the caps, 95 to 160 s for the city and open rounds above (loaded machine). That is outside the bots' work; running it in the pool is #432. Band and dense are #434: a fix round on the band map stays well over 40 s (its arena alone is about 19 CPU s an option; not measured).

**Measured** (wall, 8 workers, 14 cores (10 performance, 4 efficiency), `BotRound` playing 15 + 15 options and 3 re-tests of one layout, as #384 timed it; 1-minute load at the start and end in brackets). The quiet runs were made with no other agents or test runs (2026-12-01; Spotlight just finished, so the first city run started at a stale 24). The loaded runs had other agents' tests beside them and are kept for the record; #384 measured 67 / 79 / 62 s:

| Map | Main, loaded | Now, quiet (2 runs) | Now, loaded, as a round plays it | Now, loaded, the check still in the pool (like for like with main) |
|---|---|---|---|---|
| City | 79.7 s (8 to 14) | **48.1 s** (24 to 14), **52.5 s** (8 to 8) | 35.2 s (18 to 13), 41.0 s (19 to 20) | 51.6 s (27 to 22) |
| Open | 88.3 s (14) | **58.4 s** (14 to 9), **57.7 s** (8 to 7) | 41.1 s (13), 57.3 s (20 to 24) | 61.9 s (22 to 29) |
| Walls (every round a timeout) | 81.7 s (14 to 26) | **44.9 s** (9 to 8), **45.6 s** (7 to 6) | 56.8 s (13 to 30), 56.7 s (24 to 36) | 43.1 s (27 to 23) |

**All three maps are still over 40 s on the quiet machine:** city 48 to 53 s, open 58 s, walls 45 to 46 s, down from 80 to 88 s on main. The estimate that put them at 26 to 33 s summed the CPU of one option in one process (city: arena 2.3 s and rounds 2.1 s at 1000 per side, 9.7 s for a re-test, quiet). Eight options side by side each run about twice as slowly: the workers' CPU for a city round is 270 to 304 s against about 160 s for the same options one at a time. The loaded runs that came in lower are noise in the other direction. Not tuned further here; what would keep results: split a re-test's rounds over the idle workers (3 re-tests leave 5 of 8 idle; the re-test is 12 to 15 s of the round), a faster tick (rounds are now about half the work), or a further cheaper arena; what would change results or the budget: fewer options screened on a big map, or arena cost counted against the tick cap.

## A fix round's bot work under 40 s at the size caps (2026-12-01, #404)

#404 changed three things in the bots' pool (re-tests split over idle workers, a faster tick, openness maps counted from the round's map), which made a fix round's bot work at the size caps about 1.9 to 2.3 times faster on city, open, walls and dense (city 29.1 → 15.3 s, open 30.5 → 13.4 s, walls 25.7 → 13.8 s, dense 31.9 → 17.2 s) and about 1.5 times on band (123.3 → 83.6 s), quiet machine, because the 3 re-tests no longer leave 5 of 8 workers idle, each tick does less work, and an option counts only the blockers it changed instead of building its openness map again.

**Decision:** three more changes that leave every result unchanged: idle workers share an option's seeds, a faster tick, and openness maps counted from the round's map. Scope: city, open, walls and dense (band is #434).

- **Idle workers share an option** (`BotRound._play_parts`): with fewer options than workers (the 3 re-tests on 8 workers), each option's seeds go to 2 or 3 workers in consecutive parts, and the result keeps the pairs a single play would: in seed order, up to the pair that reaches the tick cap. A part stops once its own ticks reach the cap (the ticks before it only add to that). A re-test's parts cover 1.1 times the pairs its first play needed; if that falls short, the rest plays on with the cap left.
- **A faster tick** (`sim.py`): a bot keeps its point and cell instead of looking them up, "within reach of X and seeing it" is cached per cell, the sight cache is read in the loop, and the step along the lane is written out. Every random draw comes in the same order with the same arithmetic, so rounds are the same. About 20 to 30% less CPU for the rounds.
- **Openness maps counted** (`OpenCounts` in `arena.py`): on a map of 100,000 cells or more, `BotRound.warm()` starts the workers when the round starts, and each counts, for each probe of the openness map, how many walls, cover edges and full covers hide each cell from it (2.7 to 8.4 CPU s once per worker; this runs while the first model call does). An option's openness map then counts only the blockers its change took away or added (up to 64; more and it is built whole): a cell is hidden when its count is above zero, which is what `PairSight._blocked_cells` decides. City: 1.5 CPU s → about 0.02 s an option.
- **Same results, checked:** 200 seeded rounds per arrangement (with frames every 50) and capped plays at 1000 and 4000 per side on the paper and digital samples, city, open, walls, dense and band equal main's; a real fix round of 2 × 3 cover moves with variants (30 options) on city, open and dense ranks the same options with the same playtests and cards as main; the 261 recorded bot games are identical (only the code fingerprint changed); tests compare parts with a whole capped run (cap reached inside a part, on a part's last pair, on the last pair, never), an option split over idle workers (with the counts) with one worker, and openness maps from counts with whole ones on both samples and a crowded map (walls and full covers gone, added, doubled, moved, made low or full).

**Two benchmarks.** Both time the pool's work (`BotRound._play`) of a fix round as #384 laid it out: 2 calls of 15 options at 1000 rounds per side, then 3 re-tests at 4000, 8 workers, 15 s idle after `warm()` standing in for the first model call, failing counts given as validation gives them. *Same layout*: the 30 options are copies of the map (#384 and the first part of #404). *30 changes*: each option moves one cover by up to 3 m (not validated, so it runs on every map); every option's layout differs from the map, but on walls, dense and band the moved covers lie off every path the bots walk (their lanes and rounds stay the same, the openness maps change), so there the plays equal the same layout's and only the arena work differs. *30 changes* is the realistic one: a round's options are all different changes, and on copies the openness counts find nothing changed.

**Quiet machine** (2026-12-01, one run at a time, nothing else heavy running, main = f040cfa and this branch at bbb5fd1 interleaved per map; wall time and the workers' CPU; every result hash equal to main's):

| Map | Same layout, main | Same layout, #404 | 30 changes, main | 30 changes, #404 |
|---|---|---|---|---|
| City | 29.1 s, 173 CPU s | 15.1 s, 140 CPU s | 29.1 s, 172 CPU s | 15.3 s, 141 CPU s |
| Open | 30.5 s, 183 CPU s | 13.2 s, 120 CPU s | 30.5 s, 182 CPU s | 13.4 s, 121 CPU s |
| Walls | 25.8 s, 153 CPU s | 13.7 s, 168 CPU s | 25.7 s, 153 CPU s | 13.8 s, 169 CPU s |
| Dense | 31.9 s, 190 CPU s | 16.9 s, 197 CPU s | 31.9 s, 190 CPU s | 17.2 s, 200 CPU s |
| Band | 122.7 s, 806 CPU s | 80.6 s, 743 CPU s | 123.3 s, 812 CPU s | 83.6 s, 764 CPU s |

The CPU includes each worker counting the whole map once: on walls and dense that is more CPU than main spends, on band about 45 CPU s a worker before its first option (#434 shares the counting). The first part of #404 read 48 to 53 s quiet for city on its own branch (main then read 79.7 s, loaded); that branch is in today's main, which reads 29.1 s here on the same benchmark, so the machine ran slower then.

**Under load** (other agents' tests beside it, same benchmarks, 30 changes): city 31.3 → 18.8 s, open 30.6 → 15.7 s, walls 26.5 → 14.5 s, dense 54.4 → 16.5 s, band 154.0 → 84.8 s. A real round of 2 × 3 cover moves with their variants (30 options, validated) also ranks the same with the same playtests as main, its bots at 26.5 s on city, 27.4 s on open and 31.7 s on dense (main 51.4, 35.5 and 49.4 s, loaded); walls has no real round (its spawns are sealed in, so every change is refused).

**Not done here:** validation of each option in the main process (95 to 160 s a round at the caps) is #432; band is #434.

## A whole fix round at the size caps: validation in the pool (2026-12-01, #432)

#432 moved the rules check of each option into the bots' pool and reuses its results for the measured results and the cards; together with #404 under it, that made a whole fix round at the size caps about 3.4 to 4.9 times faster than main (city 53.2 → 15.6 s, open 142.4 → 29.1 s, dense 117.1 → 28.7 s), quiet machine, because the 30 or so checks of about 3 s each now run on 8 workers side by side instead of one after another in the main process, none runs twice, and #404 makes the bots' part faster. There is no whole-round run of #404 alone, so the two are not split here.

**Decision:** on a map of 100,000 cells or more, a round checks the rules of each option in the pool, and nothing checks them a second time. Validation picks the options exactly as before; only where the rules run changes.

- **In the pool** (`BotRound._checked`): before validation, each call's proposals and all their candidate variants are applied in the main process (round rules and `apply_actions`, both quick), and the rules check (`check_change`: the bounds, keep-out and the rules engine before against after) of every distinct result starts in the pool. Validation and `variants` then run as before, reading each check's result or refusal from the pool. Some checks are for nothing (variants of a refused proposal, candidates past the 4 kept); at the caps they cost CPU on idle workers, not time. Smaller maps validate in place, as before (a check there takes tens of milliseconds).
- **No second check:** an option keeps its rules' results from validation (`Option.rules`); the measured results call 2 sees (`round._measured`) and the cards' fixed rules (`cards.fixes`) read them instead of running every rule again.
- **Same results, checked:** a test validates proposals (one refused, variants, a repeat) in place and in the pool: the same refusals, options and rule results, equal to `check`; the 261 recorded bot games are identical and the recorded fix runs pass unchanged (their prompts include the measured results); a whole round (`run_fix_round` with two stored answers of 3 cover moves each, no model call) on city, open and dense gives the same options, refusals, escalation and measured results as main.

**Quiet machine** (2026-12-01, one run at a time, nothing else heavy running; main = f040cfa, this branch at a1f1c98, which has #404 under it): a whole round, `run_fix_round` with two stored answers (3 cover moves each, their variants, 30 options; no model call), wall time after the 15 s standing in for the first model call; all three result files (cards, refusals, escalation, measured results) byte-identical to main's:

| Map | Main | #432 |
|---|---|---|
| City | 53.2 s | 15.6 s |
| Open | 142.4 s | 29.1 s |
| Dense | 117.1 s | 28.7 s |

On city an option met the goal on its first play, so there was no second call. Walls has no quiet whole-round number: every cover move there is refused (its spawns are sealed in, so no spawn walks to X), so the script found no valid proposal to start from; with refused proposals allowed it took 0.8 s on main and 0.5 s on this branch (loaded), the same 6 refusals. Band's whole round was not measured (the run covered city, open and dense); its rules check used to stop with an error on that map, fixed in [#457](https://github.com/DannyKuk/map-prototyper/issues/457), which both measured versions contain.

**Under load** (other agents' tests beside it): city 62.6 → 16.0 s, open 165.9 → 38.2 s, dense 116.4 → 31.6 s.

## A fix round's bot work on the band and dense maps (2026-12-01, #434)

#434 works out the cells inside full covers once per arena, scores hold spots with all pairs at once and splits the openness counting over the workers, which made a fix round's bot work at the size caps about 1.2 to 2.5 times faster than #404 (city 15.3 → 12.7 s, open 13.4 → 11.3 s, walls 13.8 → 7.9 s, dense 17.2 → 11.5 s, band 83.6 → 33.6 s), quiet machine, because band's 100 thin covers no longer get tested again for every probe, a hold spot no longer meets every blocker one candidate at a time, and each worker counts an eighth of the map instead of all of it before its first option. With #404 that is about 2.3 to 3.7 times faster than main (city 29.1 → 12.7 s, open 30.5 → 11.3 s, walls 25.7 → 7.9 s, dense 31.9 → 11.5 s, band 123.3 → 33.6 s); on city and open most of it is #404's. All five maps now fit the 40 s.

**Decision:** three more changes to the arena and its counting, every result unchanged.

- **Full covers once per arena:** which cells lie inside a full cover is the same from every probe, so `PairSight` works it out once (`_inside`) instead of once per probe of the openness map. On the band map the 100 thin full covers each span the whole map: its openness map took 14.9 → 9.9 CPU s.
- **Hold spots in one go** (`PairSight.visible_pairs`): the hold spot's score counts what each candidate sees of the enemy's lane; all candidate and lane-point pairs now meet each blocker at once instead of one candidate at a time, with the same arithmetic per pair (numpy's `hypot` gives the same bits on arrays and one by one). Band 3.8 → 0.4 CPU s, city 0.5 → 0.03 s.
- **The workers share the counting:** `warm()` splits the openness counts' probes over the workers, each counts its share into one shared memory block, and the first options wait until all are in (the counting is first in every worker's queue anyway; if it fails, options build their openness maps whole, with the same answer). From `warm()` until all counts are in (8 workers, with the pool's start, quiet): band 8.8 s, dense 1.6 s, city 0.8 s; with each worker counting everything (#404), band would take about 45 CPU s on each.
- **Same results, checked:** 200 seeded rounds per arrangement and capped plays on the samples, city, open, walls, dense and band equal main's; a real fix round of 2 × 3 cover moves with variants (30 options) on city, open and dense ranks the same options with the same playtests and cards as main (its bots took 22.9, 21.8 and 15.6 s under load); the 261 recorded bot games are identical; a test compares the pairs seen at once with `visible_from` one by one on both samples and a crowded map; the split test now waits for the shared counts.

**Quiet machine** (2026-12-01, the two benchmarks of #404's section, one run at a time, nothing else heavy running, main = f040cfa, #404 = bbb5fd1 and this branch at 4967756 interleaved per map; wall time and the workers' CPU; every result hash equal to main's). On walls, dense and band the 30 moved covers lie off the bots' paths, so there the plays equal the same layout's and only the arena work differs:

| Map | Same layout, main | Same layout, #404 | Same layout, #434 | 30 changes, main | 30 changes, #404 | 30 changes, #434 |
|---|---|---|---|---|---|---|
| City | 29.1 s, 173 CPU s | 15.1 s, 140 CPU s | 12.4 s, 94 CPU s | 29.1 s, 172 CPU s | 15.3 s, 141 CPU s | 12.7 s, 95 CPU s |
| Open | 30.5 s, 183 CPU s | 13.2 s, 120 CPU s | 11.0 s, 83 CPU s | 30.5 s, 182 CPU s | 13.4 s, 121 CPU s | 11.3 s, 84 CPU s |
| Walls | 25.8 s, 153 CPU s | 13.7 s, 168 CPU s | 7.7 s, 65 CPU s | 25.7 s, 153 CPU s | 13.8 s, 169 CPU s | 7.9 s, 66 CPU s |
| Dense | 31.9 s, 190 CPU s | 16.9 s, 197 CPU s | 11.4 s, 91 CPU s | 31.9 s, 190 CPU s | 17.2 s, 200 CPU s | 11.5 s, 93 CPU s |
| Band | 122.7 s, 806 CPU s | 80.6 s, 743 CPU s | 31.3 s, 296 CPU s | 123.3 s, 812 CPU s | 83.6 s, 764 CPU s | 33.6 s, 314 CPU s |

Band's arena is now about 2.6 CPU s an option (openness 0.3, hold spots 0.4, grid, map area and fields 1.9); most of the rest is its rounds, whose new sight checks each meet all 550 walls and cover edges spanning the map.

**Under load** (other agents' tests beside it, 30 changes, this branch's tip): band 154.0 → 44.3 s; with no time before the first options (a round whose first answer comes from the memo): city 14.0 s, open 16.4 s, walls 11.3 s, dense 16.1 s, band 42.8 s. A whole round on dense with an unfair map, so the re-tests give 3 cards: main 138.5 s, this branch 23.8 s (loaded), the same cards, fixed rules and measured results.

**Not here:** a real fix round on the band map stopped before the bots: the rules check failed on it (a division by zero in `rules/gaps.py`, `_narrowest_open`), fixed in [#457](https://github.com/DannyKuk/map-prototyper/issues/457).

## Support takes its own lane (2026-12-04, #635; confirmed by the user 2026-12-04)

**Confirmed by the user (2026-12-04), all recommended answers** (the answers at the end), then built in #635 next to the flank mix: `flank.distinct`, `Arena.flank_apart` and `sim.support_lanes`.

**Today:** support walks the "careful" lane, a median of 0.0 m from the rush lane on all nine maps measured. So in the default and rush plans 3 or 4 of a team's 5 bots meet the enemy at one spot (2 in the split plan).

**Rule:** each round, support walks the same route as its team's flankers, if that route is distinct from the rush lane. Otherwise support walks today's lane.

- **The flankers' route** is the one #648's mix draws this round: the cheapest flank route or its distinct alternative ([Flankers mix two distinct routes](#flankers-mix-two-distinct-routes-2026-12-04-648)).
- **Distinct** is that section's meaning, reused: the two routes pass an island (a wall, full cover or hole, at least 4 m long) on different sides, and somewhere lie at least 6 m apart.
- **No new numbers and no new random draw.** Support's route follows the flankers' draw, so a team whose flank route isn't distinct from rush plays exactly the rounds of the mix alone.
- **Rush, anchor and the flankers' draw are unchanged.**

Evidence and every number: [spike](../spikes/2026-12-support-lane/README.md).

| # | Case | Support walks | Seen on |
|---|---|---|---|
| 1 | Only one way to X: a room with one door, or open ground, with no island 4 m long (a crate or pillar is too small) | Today's lane: the flank route isn't distinct from rush | one-door (with and without a pillar), open ground with a crate or a pillar: the same rounds as the mix alone |
| 2 | A distinct second flank route; the flankers take the cheapest one this round | The cheapest flank route, with the flankers | whiteboard-round-3 A, 84–91 % of rounds |
| 3 | The flankers take the distinct alternative this round | The alternative, with them | whiteboard-round-3 A, 9–16 % of rounds |
| 4 | The two flank routes cost about the same | Whichever the flankers drew (about half the rounds each); no tie-break of its own | arena B (alternative's share 36–49 %) |
| 5 | The flankers' route this round isn't distinct from rush, but the other flank route is | Today's lane; it doesn't switch to the other route | arena A in 6 of 16 versions |
| 6 | Spawn close to X: the flank lane is the rush lane | Today's lane, except in a round the flankers draw a distinct alternative | paper B (12 m from X; alternative's share 0–4 %) |
| 7 | The flankers' route is very long (1.5 × the rush lane or more) | With the flankers anyway; no length cap | whiteboard-sketch B (1.51 ×) |
| 8 | Plan "split" (2 flankers) or "rush" (3 rushers) | Split: 1 rush, 3 on the flank route, the anchor. Rush: 3 rush, 2 on the flank route | Plans are drawn per round as today |
| 9 | Sides swapped | Each team by its own routes | |

**Measured with the app's bots** (`real_run.sh real/play.py`, 4000 rounds per side, the 16 versions, seed 0 with seed 1 in brackets; spawn_a side. "Main" is the code before #635, the flank mix alone (#654). Top 2: share of kills in the two busiest 4 m circles). The spike's stand-in numbers equal these:

| Map | Top 2 spots, main → rule | Kills within 8 m of X | Spawn_a side, main → rule | Mean round |
|---|---|---|---|---|
| Paper sample | 100 → 100 % | 0 → 0 % | 50.0 → 50.0 % (50.3 → 50.3) | 24.1 → 24.1 s |
| Digital sample | 61 → 49 % | 2 → 2 % | 50.0 → 47.8 % (49.3 → 46.4) | 22.5 → 21.1 s |
| Whiteboard-sketch | 59 → 44 % | 22 → 33 % | 68.0 → 70.0 % (68.3 → 69.4) | 23.9 → 21.4 s |
| Whiteboard-round-3 | 63 → 51 % | 15 → 24 % | 58.5 → 50.1 % (58.1 → 49.4) | 23.7 → 19.8 s |
| Arena | 66 → 51 % | 13 → 22 % | 66.2 → 71.2 % (66.6 → 71.6) | 26.3 → 24.4 s |
| Mirrored (sanity test) | 70 → 50 % | 59 → 45 % | 47.7 → 48.2 % (47.6 → 48.4) | 17.9 → 19.7 s |
| Planted, only B covered (sanity test) | 61 → 55 % | 42 → 33 % | 13.4 → 20.9 % (14.0 → 21.3) | 17.8 → 19.8 s |
| Planted, no cover on A | 72 → 72 % | 0 → 0 % | 11.2 → 11.3 % (11.2 → 11.5) | 23.9 → 24.1 s |
| Planted, X near B | 66 → 72 % | 51 → 51 % | 16.1 → 12.7 % (16.3 → 12.5) | 15.5 → 15.0 s |
| One door, one door + pillar, open + crate, open + pillar | unchanged | unchanged | the same rounds, round for round (a test) | unchanged |

- **The kills spread** on the four samples whose rounds don't end at the spawns: the top two spots fall by 12 to 15 points, and kills near X rise on three of them. Paper's rounds end at the spawns' standoff, so nothing moves there. Raw tables: `results/real-seed0.md`, `real-seed1.md`.
- **Verdicts** (the app's fair and borderline, `results/real-verdicts-*.md`): whiteboard-round-3 58.5 → 50.1 % (seed 1: 58.1 → 49.4 %), unfair to fair. Digital is fair at four seeds, 50.0 / 49.3 / 49.2 / 49.2 → 47.8 / 46.4 / 48.0 / 47.7 %, and reads borderline at seeds 0 and 1 (its swapped bar 53.5 and 54.5 %); it never does with the mix alone. Arena (71 %) and whiteboard-sketch (70 %) stay unfair, paper stays fair. Round 2's card (v3, the walkthrough's X moved 0.6 m) goes from 58.1 % unfair to 56.1 % (54.8–57.4), unfair and borderline; v2 62.9 → 60.8 %, clear.
- **The 20 s test** (`test_a_median_round_lasts_at_least_20_s_on_the_samples`): the digital sample's median round 22.5 → 20.5 s, inside the line by 0.5 s; paper 22.5 → 22.5 s.
- **A fix round on the busy band** (`round_time.py`, 26 options, 8 workers, load 4–8): bot work 33.8 and 34.0 s (the flank mix alone: 33.9 s), the whole round 66.4 and 66.6 s. The 40 s holds. One option's 16 arenas: busy band 5.1–5.5 s (5.0–5.1 before), 144 separate 5 m walls 5.6–5.9 s (5.5–5.7 before); the extra is the "distinct from rush" test, 2 per team.
- **Tried and dropped** (spike README):
  - Support on the flank route the flankers didn't take: whiteboard-round-3 69 %, arena 75 %.
  - Support on the alternative as often as the flankers, never with them: whiteboard-sketch 77 %.
  - Support's own cheapest route distinct from rush: digital 45.6–46.3 %, borderline. Its median round there falls under the 20 s test's line.
  - The flank route the flankers didn't take, only within 1.4 × the rush lane: the cap flips in 9 of 16 arena versions.
  - Support always with the flankers, without the distinct test: the open-pillar map's top two spots go from 66 to 79 %.

**Built (#635):** `flank.distinct` is the mix's test (an island of 4 m or more passed on different sides, and 6 m apart somewhere); `Arena` works out once per team whether today's flank lane and the second route are distinct from the rush lane (`flank_apart`, swapped with the sides); `sim.support_lanes` gives support the flankers' lane this round if its flag says so, else its own. It adds no draw: the plans and the flank draw are the round's own, so a team with no distinct flank route plays the mix's rounds exactly (`test_bots_support.py`). In the split plan 3 bots walk the flank route (support and two flankers), in the other two plans 2.

**Confirmed answers (2026-12-04, all recommended):**
1. The rule above is what "support takes its own lane" means. It adds no number and no random draw, and it changes nothing where there is only one way to X.
2. Keep the test "the flankers' route is distinct from rush". It flips between versions on arena's team A (10 of 16) and X near B's team B (12 of 16); accepted, the 16 versions pool it. Not measured on #641's grid of X positions.
3. Accept the verdict changes: whiteboard-round-3 unfair to fair, the digital sample fair but borderline at 2 of 4 seeds.
4. The split plan puts 1 rush, 3 on the flank route and the anchor. Plans were not measured apart.
5. Built right after #654 next to the flank mix. The bot games' fixture and the recorded fix runs follow a re-record (the user approved up to $0.10; the three Luna runs' first requests all changed, see the eval row). Done 2026-12-04: 84 live requests, $0.0579 ([fix runs](../evals/fix-runs.md)); the bot games' fixture was refreshed with it.
