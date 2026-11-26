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
- **Mirrored result:** 2000 + 2000 rounds (about 2 s with the pool). Seed 0: the spawn_a side wins 50.7%, each arrangement alone 50.9% and 49.5%; the test asks for 45 to 55% on all three. Over seeds 0 to 5 (12000 + 12000 rounds): the spawn_a side wins 50.6% (11805 of 23342 decided, standard error 0.33 points, 1.7 above 50), and each seed's pooled rate is between 49.8% and 51.0%. One arrangement alone is between 47.3% and 50.9%; team A starting at spawn_a wins 50.0% over the six seeds, and team A starting at spawn_b wins 48.9% (about 2.6 standard errors below 50), a small lean that is not understood.
- **Planted map** (the same map, A's low cover removed, three low covers on B's side of the middle): 500 + 500 rounds. The spawn_a side wins 18.9% (95% CI upper bound about 21.5%), far below the 45% bar. With the sides swapped, team A starts on the covered side and wins 82.6%, so the effect follows the spawn and not the bot team. The covers had to be placed beside B's lane near the middle to register at all (see #149).
