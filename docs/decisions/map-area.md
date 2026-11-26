# Map area: ask before dropping ground behind a closed gap

**Proposed (2026-11-26, #182), waiting for the user's OK; not built yet.** Today `map_area` drops this ground without asking (see the map-area part of [rules.md](rules.md)).

## The rule

1. **What is asked about.** Exactly the ground today's `map_area` drops (after its guards: markers never split, drawn-in ground kept), split into regions (connected areas of dropped ground). A region is asked about when a marker can walk to at least 10 m² of it today, on the box before any gap is closed. Code can't tell an outline with a pen gap from a door into an empty yard, so the user decides.
2. **Everything else is decided by code, without a question.** A dropped region no marker can walk to today is still dropped: walled-off corners, or a gap the walk grid already shuts (up to about 1.0 m between wall centres). Nothing walks there, and rule 10 already treats it as outside. A region a marker walks to, but less than 10 m² of it, stays on the map (a sliver; keeping it is the safe side).
3. **One question per region, biggest first.** The question shows a top-down picture like the block-or-room question: walls black, covers grey, the three markers, the region tinted, and the closings that cut it off drawn as dashed lines. The text says "Is the tinted ground outside the map?", gives its size in m², and says the dashed lines are where the outline is taken to run. Two gaps into one region are one question with two dashed lines. Two regions are two questions, each answered on its own.
4. **Answers.**
   - *Outside the map:* the region is dropped, as today.
   - *Part of the map:* it stays, as before the outline check.
   - *No answer yet:* it stays. Nothing is dropped without the answer.

   The drawing is never changed. Any mix of answers is safe: dropping fewer regions than today never cuts one marker off from another.
5. **Markers' own ground.** Ground that holds a marker, or is a marker's only way to another marker, is never dropped, so it is never asked about.
6. **Where and who.** Code in `app/rules/map_area.py` finds the regions; it needs the confirmed markers. The reader asks, at the end of reading, in the same pause as the block-or-room questions and after them. Block-or-room answers don't change the reading, so the order doesn't matter. No model is asked (open question 3). `map_area` reads the stored "outside" answers (open question 1), so rules and bots keep using one map.

## Cases

Counts come from today's code: the walk-grid cells (0.5 m, so 4 cells per m²) that some marker walks to in the box but not on today's map. Sizes are in metres; the sheet is 60 × 60 m unless the case says otherwise.

| Case | Layout | Dropped today | Asked? | Outside | Part of the map, or no answer |
|---|---|---|---|---|---|
| Paper sample | Slanted outline with a 2.9 m gap at the bottom left | 582 (145 m²), one region; also 95 walled-off cells nobody reaches | yes, once | 582 off; rule 1 limit 41.4 m (as today) | stays; A reaches 6826 cells, rule 1 limit 68.5 m |
| Diagonal facade | Wall from (5, 40) to (26, 2) with a 3 m door at (15, 22), and a 3 m jamb wall into the map; markers east of it, nothing west | 1510 (378 m²) | yes | off | stays |
| Corner door, 110° | Wall (10, 10) to (10, 27), then a 3.2 m door at the corner, then wall (11, 30) to (25, 35); the wedge under the second wall reaches the box edge | 132 (33 m²) | yes | off | stays |
| 6 m opening, short wall 2 m behind | Facade at x 10 with a 6 m opening (y 18 to 24); a 4 m wall from (4, 16.5) to (8, 16.5) on the yard side. The opening is wider than 4 m and is never closed; the 2 m from the short wall's end to the facade is. This cuts off a 6 × 11.5 m pocket north of the short wall | 242 (60 m²) | yes | pocket off; the yard south of it stays | stays |
| Slanted outline (tests) | 40 × 31 m outline, slanted bottom wall, 3.2 m gap at the bottom left | 221 (55 m²) | yes | off | stays |
| Two gaps, one region | The same with a second 3 m gap in the slant (x 30 to 33) | 221 | yes, once (both gaps dashed) | off | stays |
| Two gaps, two regions | 40 × 30 m outline with the top-left and bottom-right corners cut diagonally, a 3 m gap in each diagonal | 337 + 207 | yes, twice | each region goes only on its own "outside" | stays |
| L outline | 40 × 40 m outline missing the bottom-right quadrant; a 3 m gap in the inner leg | 1911 (478 m²) | yes | off | stays |
| Small wedge | Corner door as above, second wall to (25, 33) | 70 (17.5 m²) | yes | off | stays |
| The grid-shut gap at 1.2 m | Slanted outline closed at the corner, a 1.2 m gap (0.8 m clear) in the slant: markers walk through it | 311 | yes | off | stays |
| No gap | Closed 30 × 20 m rectangle | 0 | no: stays | | |
| Gap over 4 m | Slanted outline with a 5 m gap | 0 (not closed) | no: stays, as today | | |
| Gap the grid shuts | The same with a 1.0 m gap (0.6 m clear) | 311 dropped, 0 walked to | no: off, as today | | |
| Walled off, no gap | Digital sample: 376 cells in 3 walled-off areas; paper sample: 95 | 0 walked to | no: off, as today | | |
| Marker behind the gap | Slanted outline with spawn B under the slant | 0 | no: stays | | |
| Drawn in | A crate under the slant; or a building whose 3 m door opens into a yard with its own walls | 0 | no: stays | | |
| Ground between markers | Two rooms with 3 m doors, open ground between them that joins A to X | 0 | no: stays | | |
| Sliver | Corner door as above, second wall to (25, 31): a wedge at most about 1 m deep | 12 (3 m²) | no: stays (today it goes) | | |

## Numbers

- **`max_gap_m` = 4 m** stays as it is: it decides what is cut off, not what is asked.
- **Ask from 10 m² walked to** (40 cells; a new `[map_area]` value in `config/rules.toml`). A chosen number, not a natural break: a shrinking wedge goes through every size (3, 6, 10, 17 m²). Below it the ground is a strip or corner too small to fight in. In 1600 random layouts the walked-to regions were 1 to 7 m² or 17 m² and up. The smallest case in the ticket, 33 m², is three times the limit, so a grid shift of a few cells doesn't flip it.
- **Regions** are 4-connected cells, the way `map_area` already labels them.

## What changes for callers

If the answer lives in the layout (open question 1a): without an answer `map_area` keeps the ground, so every caller that never goes through the reader gets the pre-outline map back: the tests pinning 582, 221 and 1911, the paper fixture (rule 1's limit goes back from 41.4 to 68.5 m), `rules/base.py` and `bots/arena.py`. Those tests and the paper fixture get the "outside" answer written in. The digital sample doesn't change: none of its dropped ground is walked to.

## Open questions

1. **Where the answer lives.** (a) A new optional layout field, `outside: [[x, y], ...]`: one point inside each region the user called outside (the point farthest from walls). `map_area` then drops a cut-off region when no marker walks to it or when it holds such a point (and the guards still allow it); the 10 m² only decides whether to ask. A point that later lands in the markers' ground does nothing. This touches `layout.py`, `layout.schema.json`, design §5, `decisions/layout.md` (extra keys are refused today) and the paper fixture. (b) Only in the pipeline's state, passed to `map_area`. This changes `RuleContext` and `Arena` and every place that calls them, the answer is lost when the layout is saved and loaded again, and rules and bots could end up on different maps. **Recommended: (a).** "Part of the map" needs no entry: no answer already keeps the ground.
2. **Slivers.** Keep regions under 10 m² without asking (recommended, the safe side; the number is a choice), ask about every walked-to region whatever its size, or drop them silently as today.
3. **A lean from Jev.** The block-or-room question shows Jev's guess. Here a guess adds little: code already knows what a picture would show, and Jev's block-or-room guess on a plain rectangle was a coin toss. **Recommended: no model call; the user always decides,** and there is no default answer.
