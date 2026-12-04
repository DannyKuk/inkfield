# Flankers mix two distinct routes: does the cliff go? (2026-12-04, #648)

**RESULT LINE TBD**

Bots only, no model calls. Prototype (`routes.py`, `play.py`), not the app's bots: production code is unchanged and only imported. Numbers are the spawn_a side's share over both arrangements unless a column says otherwise; settings are a fix round's re-test (seed 1250, 4000 rounds per side, the 4 placements), as in #641's sweep.

## The rule

- **Island:** a group of cells a bot can neither walk nor see through: a wall, a full cover or ground off the map, 8-connected (two cells touching at a corner can't be walked between), and not joined to the sheet's edge. Low cover doesn't count: bots see over it, so passing a crate on either side is the same approach.
- **Distinct:** two routes from a spawn to X are distinct when (1) they pass at least one island on different sides (the loop they make goes round it), and (2) somewhere they are at least **6 m** apart (some point of one is 6 m from every point of the other).
- **Second route:** for each island, the cheapest route on its other side from today's flank lane, under the flank cost; keep the distinct ones; the cheapest of those. None: flank as today.
- **How it's found:** each island gets a cut from its top cell straight up to the sheet's edge, and a route's side of the island is whether it crosses the cut an odd number of times. A distance field on two layers (cell, side) gives the cheapest route on each side exactly. Both routes are walked down the same two-layer field, so a route keeps its lane when the two swap places.
- **Mix:** the alternative's share of rounds is 1 / (1 + exp(Δ / T)), Δ the alternative's extra cost over the cheapest, as a fraction of it (both from the field, not the walked lanes, which run about 5 % over). Each round each team draws once from its own generator (the round's seed + 1), and all its flankers take the drawn route. The round's own dice are untouched, so a team with no second route plays today's rounds exactly.
