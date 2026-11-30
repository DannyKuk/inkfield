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
- **Two radii:** `CONTEST_RADIUS_M` (6 m) only tells an anchor to leave its hold spot. It is bot behaviour, not a rule; contesting X uses the 4 m above.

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

## Playing for X (#358): proposal, awaiting the user's confirmation

**Proposal (2026-11-30):** fights get slower with distance and a bot takes one more hit; the anchor only leaves its spot to retake X; and, as an open choice (1), the anchor watches X from cover. The objective rules (§20.1: 4 m, 8 s, 90 s) stay. Rushers, support and flank keep their lanes to X and stand on X once there.

- **Hit chance** 0.7 · e^(−d / L), at least 0.06 (today 0.7 − d / 70, at least 0.12), L = 9 m (10 m with choice 1); **HP 4** (today 3). Cover, moving-shooter and moving-target factors unchanged. At 0 / 5 / 10 / 20 / 29 / 40 m with L = 9 m: 0.70 / 0.40 / 0.23 / 0.08 / 0.06 / 0.06 (today 0.70 / 0.63 / 0.56 / 0.41 / 0.29 / 0.13). Two bots standing 10 m apart kill each other in about 4 s instead of 1.4 s.
- **Anchor leaves for X** only when it is its team's last bot, or when nobody of its team is on X and the enemy's clock has reached 4 s (half the capture time). Replaces "after 45 s, 2 bots left, or a bot within 6 m of X after 20 s"; `CONTEST_RADIUS_M` goes.
- **Anchor spot (choice 1):** a cell 5 to 18 m from X, closer to its own spawn than the enemy's: score = points on X it sees (24 sample cells on X) + those of them it sees with low cover in front of it (the #149 shield, toward that point) − 4 × openness; candidates thinned to 400 as today; no candidate: today's hold spot. Replaces today's score (sight of the enemy's lane, +3 next to any cover). Without it, the anchor keeps today's spot.

| # | Situation | Expected bot behaviour | Why |
|---|---|---|---|
| 1 | Two cells 12 m from X on A's side see all of X; one has a low cover between it and X | A's anchor holds the one behind the cover | Watch X from cover (choice 1) |
| 2 | #149 mirrored map: an open cell 5 m from X below the middle full cover sees all of X; A's low cover 15 m away sees part of X and shields toward it | A's anchor holds the cover (23.75, 17.75); without that cover, the open cell (29.75, 26.25) | Measured; points seen plus shielded points beat the open cell (choice 1) |
| 3 | No cell 5 to 18 m from X on A's side, closer to A's spawn | Today's hold spot | Never no spot (choice 1) |
| 4 | Anchor at its spot, teammates alive, nobody on X | Stays; shoots whoever it sees | Watching, not chasing |
| 5 | B alone on X, B's clock 3.75 s, A has 3 bots left | A's anchor stays | Rushers retake first |
| 6 | Same, B's clock reaches 4 s at the end of a tick | A's anchor starts walking to X in the next tick's moves | Retake before B captures; the clock is settled after the moves |
| 7 | B's clock at 5 s, paused because an A bot is on X | A's anchor stays | X is contested, not lost |
| 8 | A's anchor is A's last bot | Walks to X | Only a capture or an elimination wins |
| 9 | A rusher reaches X | Stops on X; leaves only by dying (unchanged) | Hold X to run the clock |
| 10 | A walking bot sees an enemy at any range | Stops and shoots (unchanged) | No "keep walking" rule (choice 2) |
| 11 | Shooter and target standing, no cover, at 0, 10, 29, 40 m | Hit chance 0.70, 0.23, 0.06, 0.06 per tick (L = 9 m) | The curve above |
| 12 | A bot takes its 4th hit | Dies | HP 4 |
| 13 | Mirrored map, a seed and the same seed from the other spawn | Mirror image of the round, anchors' spots mirrored | Unchanged property (`test_mirrored_map_gives_no_spawn_an_edge`); the prototype passes 100 of 100 seeds with and without choice 1 |

**Prototype measured** (scratch code, not committed; with choice 1 and L = 10 m; 1000 rounds per side, seed 0, seed 1 in brackets; spawn_a side; CPU per option at 1000 per side, rounds only):

| Map | Median round | Endings | Spawn_a side | Ticks per round | CPU s |
|---|---|---|---|---|---|
| Paper sample | 5.25 → 22.75 s (22.75) | elimination 2000 of 2000 | 50.3 → 49.8% (50.8 → 49.8) | 23 → 99 | 0.62 → 2.73 |
| Digital sample | 7.5 → 22.0 s (22.25) | 1711 elimination, 289 capture | 41.5 → 48.1% (38.6 → 51.2) | 32 → 93 | 2.69 → 4.81 |
| Mirrored | 8.0 → 16.75 s | 1189 elimination, 811 capture | 51.1 → 49.2% | 33 → 73 | |
| Mirrored, A's low cover removed | 8.0 → 16.25 s | 1270 elimination, 730 capture | 51.1 → 68.1% (50.4 → 70.6) | | |
| Off-lane cover only on B | 8.0 → 16.0 s | | 25.0 → 23.4% | | |
| Planted, only B covered (500 per side) | 7.75 → 17.25 s | | 13.0 → 23.0% | | |
| No cover on A (500 per side) | 11.0 → 24.0 s | 855 elimination, 145 capture of 1000 | 16.4 → 12.9% | 46 → 100 | 1.70 → 3.92 |
| X near B | 9.75 → 20.0 s | 1175 elimination, 825 capture | 27.1 → 31.3% | | |
| Open box, spawns 45 m apart in sight (500 per side) | 9.5 → 22.75 s | elimination 1000 of 1000 | 48.7 → 48.7% | | |
| All timeouts (spawns in closed rooms) | 90 s | timeout 2000 of 2000 | | 361 | 11.6 → 12.0 |

**Recommended set, without choice 1** (today's anchor spot, L = 9 m, 1000 per side, seed 0): paper 22.75 s (49.8%), digital 21.5 s (51.3%; 251 captures of 2000), mirrored 16.75 s (51.3%), no cover on A 23.4 s (15.2%), planted 17.5 s (18.6%), open box 22.75 s (50.0%), no timeouts; mirror-exact on 100 of 100 seeds. With L = 10 m digital was 19.25 s. The mirrored map with and without A's cover plays identical rounds again.

- **No measured setup meets every criterion as intended.** Both samples reach 20 s (with or without choice 1), but the #149 criterion only in letter, with choice 1 (below). And on paper the length is not objective play: every round still ends by elimination; the spawns see each other at 29 m, and most of the round is that standoff at the floor's 0.06. Rounds are longer mainly because fights are slower.
- **The digital sample's verdict changes from unfair (38.6 to 41.5%) to fair (48 to 51%);** paper stays fair; the planted maps stay far below 45%.
- **#149's cover changes the result only against its owner (choice 1):** without A's cover, A's anchor takes the open cell 5 m from X and wins 68 to 71%; with both covers both anchors take their cover 15 m from X (49.2%). Forcing A's anchor onto the cover's cell without the cover gives 48.2%: the cover itself gives no measurable edge there; the spot rule picks a worse cell because of it. A playtest that punishes one-sided cover near X would mislead fix rounds that add cover.
- **Tried and dropped:** a "keep walking" rule (a walking bot stops to shoot only within 20 or 25 m): rounds converge on X and the result follows the walk to X, but it flips with the threshold (paper's spawn_a side 27% at 20 m, 64% at 25 m) and paper reaches only 11 to 18.5 s, also with HP 5. Falloff without a floor (no cover on A: 34% timeouts; open standoffs freeze). A "peek from a corner" factor (×0.4 when a 3 m step hides the bot): digital 22 s, but 5 times the CPU without a precomputed table. Staging (wait out of sight of X until the team is there): prototype bug, not measured.
- **Prototype gaps:** the spot search scored every candidate (no thinning; 1.2 to 5.1 s per option, left out of the CPU column); the retake rule looked at the enemy's clock only (row 7's "nobody of its team on X" untested); the fallback covered only "no candidate" (row 3).
- **Cost:** ticks per round go up 3 to 4 times; per tick 14 to 26 µs (load 18 to 36 on 14 cores; the main session re-measures). Fix-round estimate (4 × option at 1000 + option at 4000, one worker, without the spot search): paper about 26 s, digital about 40 s, today 7 and 20. The 40 s budget does not hold with a margin by itself (choice 3).

**Cap on ticks per option (plan):** `run(..., max_ticks=None)`; with a cap, rounds are played in one process in pairs (normal i, swapped i) and stop after the pair that reaches the cap, so both halves stay equal, the result depends on the seed only, and the option reports the rounds it played (`rounds`) and `capped`. The fix round passes 2 × rounds × 120 ticks (30 s of play per round on average); the maps above play 73 to 100, so only maps where most rounds time out are cut. An all-timeout map (361 ticks a round) then plays a third of its rounds (about 330 per side when screening, 1330 in the re-test): about 4 × 4.8 + 19 = 38 s of bot work at 20 µs a tick plus the arena builds, against about 120 to 145 s today. A lower cap would cut normal maps (paper 99, no cover on A 100 ticks), so the cap alone can't give a margin under 40 s. Ranking stays as is (draws are left out of the share; no decided round is a 50-point gap); the card and Luna's text say how many rounds were played and that most were draws. Measured in phase 2 on the rooms map.

**Open choices** (recommendation first):

1. **Anchor spot that watches X from cover:** (a) leave it out, keep today's spot, L = 9 m; the mirrored #149 criterion is then not met, and a follow-up issue asks for bots that make cover near X help its owner (several watch spots per team, or a spot scored by expected duels). (b) take it, L = 10 m; the criterion holds in letter (the result changes), the cover's owner loses about 19 points, and the spot search costs time per option. Recommended: (a).
2. **"Keep walking" at long range:** (a) no (as proposed); (b) yes, at 20 m; shows the walk-to-X difference, but paper misses 20 s and the result depends on the threshold. Recommended: (a).
3. **Keeping a fix round under 40 s:** (a) a faster tick (each pair's distance and sight once per tick instead of twice), measured; if still over, (b) screening at 500 rounds per side instead of 1000. Recommended: (a), then (b) only if needed.
4. **Recorded fix runs (#359):** new bot numbers change Luna's requests, so the three recorded fix-run tests (and any replay of a fix round) miss their recordings. (a) re-record in this PR with the user's OK (#357's re-record cost $0.009); (b) mark them skipped until #359 and merge the two close together. Recommended: (a), under #359's ticket number if preferred.
5. **"Capped" on the cards:** the API text and Luna's text say it; showing it on the cards needs `frontend/`, which another agent owns (follow-up issue if wanted).
