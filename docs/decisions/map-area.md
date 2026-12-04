# Map area: ask before dropping ground behind a closed gap

**Decision (user, 2026-11-26, #182):** ground a marker walks to is never dropped from the map without the user's answer. Before this, `map_area` dropped it without asking (the map-area part of [rules.md](rules.md)). "Before" below means that behaviour. Code: `app/rules/map_area.py` (`cut_off_ground`, and `map_area` reads the answers), `app/reader/outside.py` (the question); tests in `backend/tests/test_map_area_question.py`, one per row of the table.

## The rule

1. **What is asked about.** Exactly the ground `map_area` dropped before (after its guards: markers never split, drawn-in ground kept), split into regions (connected areas of dropped ground). A region is asked about when a marker can walk to at least 10 m² of it, on the box before any gap is closed. Code can't tell an outline with a pen gap from a door into an empty yard, so the user decides.
2. **Everything else is decided by code, without a question.** A cut-off region no marker can walk to is still dropped: walled-off corners, or a gap the walk grid already shuts (up to about 1.0 m between wall centres). Nothing walks there, and rule 10 already treats it as outside. A region a marker walks to, but less than 10 m² of it, stays on the map (a sliver; keeping it is the safe side).
3. **One question per region, biggest first.** The question (kind `outside`, options `outside` and `map`) carries the region's polygon, its walked-to size in m², the closings that cut it off and the point to store, so the app draws it over the map: the region tinted, the closings dashed (where the outline is taken to run). The text asks whether the tinted ground is outside the map and gives its size. Two gaps into one region are one question with two dashed lines. Two regions are two questions, each answered on its own.
4. **Answers.**
   - *Outside the map:* the region is dropped, as before.
   - *Part of the map:* it stays, as before the outline check.
   - *No answer yet:* it stays. Nothing is dropped without the answer.

   When "outside" answers cut off a region answered otherwise, the user is asked to change one of them (#253, below).

   The drawing is never changed. Any mix of answers is safe: dropping fewer regions than before never cuts one marker off from another.
5. **Markers' own ground.** Ground that holds a marker, or is a marker's only way to another marker, is never dropped, so it is never asked about.
6. **Where and who.** Code in `app/rules/map_area.py` finds the regions; it needs the confirmed markers. The read stage (`_outside` in `app/agent/read_stage.py`) asks last, after block-or-room: a "block" answer fills an area and a "room" answer turns an outline into walls, and both change what is cut off. No model is asked and no answer is suggested: code already knows what a picture would show.
7. **Where the answer lives.** The layout's optional `outside` list: one point per region called outside (the walked-to cell deepest inside it). `map_area` drops a cut-off region when no marker walks to it or when it holds such a point, so rules and bots read the same map, and the answer survives saving and loading. A point that later lands on the markers' ground, or in ground that is no longer cut off, does nothing (the guards win). "Part of the map" stores nothing: no answer already keeps the ground. Regions don't depend on the answers, so the questions stay the same while they are answered one by one.

## Cases

Counts are the walk-grid cells (0.5 m, so 4 cells per m²) that some marker walks to in the box but not on the map once the region is dropped. Sizes are in metres; the sheet is 60 × 60 m unless the case says otherwise.

| Case | Layout | Dropped before | Asked? | Outside | Part of the map, or no answer |
|---|---|---|---|---|---|
| Paper sample | Slanted outline with a 2.9 m gap at the bottom left | 582 (145 m²), one region; also 95 walled-off cells nobody reaches | yes, once | 582 off; rule 1 limit 41.4 m (as before) | stays; A reaches 6826 cells, rule 1 limit 68.5 m |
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
| Gap over 4 m | Slanted outline with a 5 m gap | 0 (not closed) | no: stays, as before | | |
| Gap the grid shuts | The same with a 1.0 m gap (0.6 m clear) | 311 dropped, 0 walked to | no: off, as before | | |
| Walled off, no gap | Digital sample: 376 cells in 3 walled-off areas; paper sample: 95 | 0 walked to | no: off, as before | | |
| Marker behind the gap | Slanted outline with spawn B under the slant | 0 | no: stays | | |
| Drawn in | A crate under the slant; or a building whose 3 m door opens into a yard with its own walls | 0 | no: stays | | |
| Ground between markers | Two rooms with 3 m doors, open ground between them that joins A to X | 0 | no: stays | | |
| Sliver | Corner door as above, second wall to (25, 31): a wedge at most about 1 m deep | 12 (3 m²) | no: stays (before, it went) | | |

## Numbers

- **`max_gap_m` = 4 m** stays as it is: it decides what is cut off, not what is asked.
- **Ask from 10 m² walked to** (40 cells; `min_ask_m2` in `[map_area]`, `config/rules.toml`). A chosen number, not a natural break: a shrinking wedge goes through every size (3, 6, 10, 17 m²). Below it the ground is a strip or corner too small to fight in. In 1600 random layouts the walked-to regions were 1 to 7 m² or 17 m² and up. The smallest case in the ticket, 33 m², is three times the limit, so a grid shift of a few cells doesn't flip it.
- **Regions** are 4-connected cells, the way `map_area` already labels them.

## What changed for callers

Without an answer `map_area` keeps the ground, so a layout that never went through the question keeps it too. The paper fixture carries the answer "outside" (one point, written by `scripts/spike_to_layout.py`), so its numbers are as before: 582 cells off, rule 1's limit 41.4 m. The tests that pin 221 and 1911 write the answer in. The digital sample doesn't change: none of its dropped ground is walked to. Speed at the time: 3 to 4 ms on the samples and about 56 ms on a random map of 400 walls (54 ms before); for the speed after #177, see below.

## Loosely drawn outlines (#177)

Cut-off ground stays when the user drew something in it: a cover, or a wall more than 2 m from the markers' ground ("ink"). Two kinds of stroke are not ink, because they are the outline sketched loosely:

1. **A doubled line.** A wall piece that runs alongside an outline wall (a wall within 2 m of the markers' ground), at most 3 m from it and within 15° of parallel, is that outline drawn twice. Only the part beside the outline wall counts; the part that runs on past its end is still ink.
2. **An overshooting corner.** The end of a straight run of wall that goes on at most 3 m past where another wall meets or crosses it within 2 m of the markers' ground (a corner of the outline), and ends free, is the corner drawn past. A crossing out in the open (a + or X shaped cover) is drawing. The run must go on behind that point too, so a short spur that only starts at a corner is still drawing. The run is measured over pieces end to end, so a 10 m yard wall the reader split into 2.5 m pieces is still a wall.

**What is asked is what goes.** A region takes along the ground that markers reach only through it, such as the strip between the two lines of a doubled wall, closed at both ends: the question tints and counts it, and "outside" drops it with the region. A region that markers reach only through a bigger one is part of that question, not one of its own. **Only walked-to areas are forgiven.** The two exemptions apply only to areas a marker walks to, which the user is asked about; ground nobody walks to keeps the old test, so nothing new goes without a question (on 180 random maps the map without answers is the same as before). **Speed** (fresh, `map_area`): paper sample 5.3 ms (3.5 before), digital 3.6 ms (2.8); random maps of 400 walls inside a 100 × 80 m outline, median 71 ms (64). Ground that markers reach through two or more regions is shown too, but a lone answer never takes more than it shows: see #216 below.

| Case | Layout (SLANTED, the 40 × 31 m test outline) | Ground outside |
|---|---|---|
| Doubled, out | Bottom wall drawn again 0.8, 1.6 or 2.5 m further out; also in 2.5 m pieces | asked; goes on "outside" |
| Doubled, in | Bottom wall drawn again 0.8 or 2.5 m further in | asked; goes on "outside" |
| Overshoot | Right wall runs 2, 2.5 or 3 m past the bottom corner; also as its own piece | asked; goes on "outside" |
| Stub | Right wall runs 4.5 m past the corner | stays (drawn) |
| Spur | A 2.5 m wall leaves the bottom-right corner at 45° | stays (drawn) |
| Cross | A + or X shaped cover with 1 to 3 m arms under the slant, or east of the outline where nobody walks | stays (drawn) |
| Porch | A building's top and bottom walls run on 3 m past its east wall (with or without a fence) | asked; reads as corners drawn past |
| Parallel wall | A second bottom wall 4 m further out | stays (drawn) |
| Shed | A closed 4 × 3 m shed on the outer face of the bottom wall | stays (drawn) |
| #159's layouts | Yard (also with its walls in 2.5 m pieces), flank yard, corner room, divider, yard between two wings (with and without doors; without doors also in 2.5 m pieces), annex, legend box | stay (nothing asked) |

Limits:
- A 3 m wide corridor drawn along the outside of the outline looks like a doubled line, so the ground beyond it is asked about. The user decides, as for any gap.
- Also before this change: when the wings' walls come in 2.5 m pieces, the gap at a wing's door into the building was closed to the end of a yard-wall piece instead of across the door, and the yard between the wings was asked about. Fixed in #217 (below).

## Rooms against the outline (#180)

**Decision (user, 2026-11-26):** a marker-free room built against the inside of the outline no longer keeps the outside. Before, it put more than 2 m between the markers' ground and that stretch of outline, so the stretch counted as drawing. Code: `_behind_rooms` in `app/rules/map_area.py`; tests in `backend/tests/test_map_area.py`, one per row of the case table in #180, both stroke orders, plus a sweep of 48 room and 30 store-wall placements.

1. **Outside ground** is ground that walls and closed gaps cut off from every marker and that reaches the edge of the drawing. Markers walk to 10 m² or more of it: asked, and it goes only on "outside". Less: it stays. None: it goes without a question.
2. It is **kept** without a question when the user drew in it: a cover, or a wall more than 2 m from the markers' ground. The outline drawn twice and a corner drawn past don't count as drawing (#177).
3. A wall with a marker-free room right behind it is the outline, not drawing, when the same straight wall is the outline right beside the room for at least 1 m, on at least one side. The room counts as part of the building it is built against, for that wall only.
4. A wall that only carries on into a building (markers' ground on both sides) or only along other rooms is not the outline beside the room. So a wall across a yard stays drawing however far it runs into the buildings, and the yard is kept.
5. The direction a stroke was drawn in never matters.

**What is measured**
- **Marker-free room:** ground that walls or closed doors cut off from the markers and that doesn't reach the drawing's edge (an alcove behind a closed mouth counts).
- **Right beside, right behind:** the 0.5 m cell 0.75 m from the wall's centre line. A sample that lands in a wall cell reads the ground next to it.
- **The outline right beside the room:** markers' ground right beside the wall on the room's side, and the same outside ground right behind it.
- **Same straight wall:** pieces end to end that turn less than 20°.
- **1 m** (`MIN_OUTLINE_M`): only a safety margin; at 0 no table row changes.
- **Room side walls:** any wall within 0.75 m of that freed stretch of outline is not drawing in the outside, on either face. A wall leaving the outer face there gets the region asked about, as it would with no room; it never goes silently.

**Questions the user answered**
1. A wall the code cannot tell from the outline keeps the ground, without a question (the safe side).
2. A room in a corner of the outline is asked about: one side of outline beside it is enough.
3. A room filling a whole outline wall keeps the ground: no outline is left beside it. At 2.5 m deep it is a doubled line and is asked about (#177).

**Speed:** the same as main on the samples (paper 5.1 ms, digital 3.4 ms, same run); random maps of 400 walls inside a 100 × 80 m outline with a slanted bottom wall, a 3 m gap and, on every other map, a room on that wall: median 84 ms against main's 82 (about 3% more). On those 120 maps the map without answers is the same as main's, the stroke order never changes the questions, and each room map is asked about exactly as the same map without the room. 15 maps get a question main doesn't ask: 14 have the planted room; on the other, the random walls close off ground along the outline, which then is a marker-free room too. Every one is asked, none goes silently.

The side-wall measure also settles the room that starts 1 m from the gap (row 8 in #180, thought to need #217): the outline's free end is still closed to the room's side wall, but the bit of that side wall in the outside ground is not drawing, so the outside is asked about (221 cells).

**Limits.** Several "outside" answers together could cut off ground that no question showed; fixed in #216 (below). A wing's door closed to the end of a yard-wall piece instead of across the door joined the wing to the markers; fixed in #217 (below).

## Where a gap is closed when walls come in pieces (#217)

A free wall end is closed to the nearest point ahead of it on another wall, within 4 m. Before, each piece was measured on its own, so the end of a piece in the middle of a wall could win: drawn whole, the wall's nearest point is behind the free end and doesn't count; in pieces, the second piece's end passes as "ahead" and is nearer than the door (2.7 m against 3 m).

**Rule.** A wall's end that sits on another wall (within a wall's thickness: the next piece of the same stroke, or a T) is a point of that wall too. When that other wall (the whole straight wall, all its pieces end to end that turn less than 20°) comes nearer to the free end than the joint, the joint is not a closing's end: the nearer wall decides, and if its nearest point is behind the free end, nothing is closed there. A tie (an L corner, or the foot exactly on a joint) keeps the closing. So a wall in pieces closes exactly as the same wall drawn whole. Code: `_skip_joints` in `app/rules/map_area.py`; tests in `backend/tests/test_map_area.py` under "where a gap is closed", plus rows in the tables above.

| # | Layout | Expected | Why | Result |
|---|---|---|---|---|
| 1 | Two wings with 3 m doors into the building, a yard between them (#180 row 11), walls whole | kept, no question | each door closed across; the yard walls are drawing | kept, no question (both orders) |
| 2 | The same with every wall in 2.5 m pieces (#180 row 12, `wing-doors-in-pieces`) | kept, no question | the yard-wall and top-wall piece ends next to a door are joints of walls whose nearest point is behind the jamb; the door is closed across (3 m) | kept, no question (both orders). Main: asked, 722 cells (180.5 m²) |
| 3 | Pieces equal whole: every layout in the map-area tables, each wall in 2.5 m pieces | the same closings as drawn whole | the rule | the same on the 21 table layouts probed (18 kept as a test), both orders (main differs on 4: the wing doors, the store room at y 10, the room by the gap, the three-question layout); the same on 20 of 20 random maps of 400 walls (main: 0 of 20) |
| 4 | Slanted outline, a 3.2 m gap between 2.5 m end pieces; the end pieces splayed or converging up to 20° | asked; 221 go (as before) | the gap's far end is a free end, not a joint | asked, 221 |
| 5 | A door between short pieces in one straight wall | closed across the door, not back along the wall (as before) | the jambs are free ends | as before |
| 6 | #180 row 8: a room starting 1 m from the slanted outline's gap | asked; 221 go (as on main) | the left wall's end still closes 3 m to the middle of the room's side wall, its nearest point; the gap is closed across too | asked, 221 |
| 7 | Issue comment: a 1 m stub straight out from the outline's outer face at x 28, behind a 12 m room (side wall at x 25); also a 2 m stub at 45° from x 28 | kept, no question | before, the stub's tip was closed 3.3 m to the side wall's end on the outline and the pocket was asked about (199 / 194 cells). That end is a T on the outline, which runs nearer and behind the tip: no closing. The stub is drawing (#180 rule 2), as `room-with-a-stub-behind` | kept, no question, both stubs, both orders. A sweep of 240 stubs (5 angles, 4 starts, 3 lengths, either side wall, with and without the room) changes only these 4 layouts, each exactly as if that one closing were left out |
| 8 | L corner: a free end closed to the corner where two walls meet | closed to the corner (tie) | neither wall comes nearer than the corner | closed to the corner |
| 9 | A door whose far jamb has an interior wall leaving it that passes nearer and ahead | closed to that interior wall instead; the door stays sealed | the interior wall joins the jamb, so the closing still seals the door | closed to the interior wall, between the jambs |
| 10 | The other rows of the #177, #180 and #182 tables, the paper and digital samples | unchanged | none of their closings ends on a joint with a nearer wall | unchanged: every map-area, rules and bots test passes; on 120 random maps the questions, the regions and the map with and without answers equal main's. The closings themselves move on every random map (2 to 15 dropped, 2 to 11 added): random walls often end on one another |

**Speed** (fresh `map_area`, same run as main): paper sample 6.8 ms (main 6.7), digital 4.9 ms (4.7); random maps of 400 walls inside a 100 × 80 m outline with a slanted bottom wall and a 3 m gap (a room on every other map): median 109 ms against 108; the same maps with every wall in 2.5 m pieces: 340 ms against 335. On those, one map in 40 changes: main asked about 170 m² that the same map drawn whole doesn't ask about; now neither does.


## Several "outside" answers (#216)

**Decision (user, 2026-11-27, variant B):** a question never takes more than it shows. Before, ground that markers reach through either of two regions belonged to neither question, so answering both cut it off unseen. In the #216 repro (70 × 60 m, questions of 99, 16 and 14.25 m²) that was a 33-cell pocket between two closed gaps on the outline's right wall. In a fuzz of 4000 random loosely drawn outlines, 63 have two or more questions and 11 of them lost unshown ground under some set of answers (4 to 303 cells). Code: `_shared` in `app/rules/map_area.py`, and `map_area` drops that ground; tests in `backend/tests/test_map_area.py`.

**Rule.**
1. Ground that markers reach through two or more asked regions, but not once all of them go, is shown with the biggest region that alone keeps it reachable: in its tint and in its m². This extends #177's "ground markers reach only through a bigger region is part of its question". Only regions that are asked (10 m² of their own) count: a sliver is never answered, so ground reachable through it never goes and is not shown.
2. That ground goes only once every region it is reachable through is answered "outside". A lone answer takes exactly what it took before, so it can take less than its tint shows: never more.
3. The questions don't depend on the answers, and their number doesn't change.

**Rejected:** A, where the shared ground goes with the bigger question's lone answer (exact, but that answer would take ground the markers still reach through the region the user kept: 107.25 m² instead of 99 in the repro). C, a follow-up question after the answers, would make the questions depend on the answers and needs the read stage.

| # | Layout and answers | Expected | Result |
|---|---|---|---|
| 1 | One question (slanted outline, paper sample, every #177 and #180 row) | unchanged | unchanged: every map-area test passes |
| 2 | Two questions sharing nothing (#182 "Two gaps, two regions"), any answers | unchanged | unchanged |
| 3 | Repro: what is asked | 107.25, 16, 14.25 m² (the pocket tinted in the biggest) | 107.25, 16, 14.25 |
| 4 | Repro: all three "outside" | 550 cells go, all shown | 550, all shown |
| 5 | Repro: 107.25 "outside", 14.25 "part of the map" | 396 go; the pocket stays, reached through the kept region | 396 |
| 6 | Repro: 14.25 "outside", 107.25 "part of the map" | 57 go; the pocket stays | 57 |
| 7 | Repro: 107.25 and 14.25 "outside", 16 "part of the map" | 486 go, all shown | 486 |
| 8 | Any single answer | as before | the same cells go as on #217's branch, for every single answer on the 63 fuzz layouts; the stored points are the same on all 4000 |
| 9 | No answers | nothing goes | nothing goes |
| 10 | Shared ground with no single region that keeps it reachable | none expected | none found (repro and fuzz) |
| 11 | Shared ground split between regions (fuzz seed 1619: 13 cells reached through one, 27 through another) | each part with the biggest region that alone keeps it reachable | as expected; every tint stays one piece, and no region crosses the 10 m² line |
| 12 | Fuzz: every set of answers on the 63 multi-question layouts | only shown ground goes | 62 of 63; seed 1619 is the open question below, answered in #253. 17 seeds are a test |
| 13 | Repro with questions asked only from 15 m², so the 14.25 m² region is a sliver | the pocket is not shown (it never goes); all "outside" takes exactly the tints | 99 and 16 m² asked; exactly the tints go |
| 14 | All 878 fuzz layouts with a question: all "outside" | takes exactly the tints | all 878 |

**Open question (not in this decision).** A whole region that markers reach only through two others is cut off when both are answered "outside", whatever its own answer. That breaks "part of the map: it stays" (#182). In the fuzz it is 1 layout in 4000 (seed 1619: a 61 m² corner region between two strips, 245 cells); main does the same. Answered in #253 (below): the user is told and changes one answer.

**Speed** (fresh `map_area`, same run): paper sample 7.1 ms (main 7.0), digital 5.0 ms (4.9); random maps of 400 walls, median 108.1 ms (106.7). Layouts with two or more asked regions pay one more walk: the repro 11.1 ms (main 9.0, #217's branch 10.0), the multi-question fuzz layouts median 8.9 ms (7.7, 8.0).

## A door edge ending in a very short piece (#252)

A wall end is joined, and gets no closing, when it sits within a wall's thickness (0.4 m) of another wall. When the last piece at a door's edge was shorter than that, its end sat on the stroke's own previous piece, so that side of the door was never closed; with short pieces on both sides the door stayed open.

**Rule.** An end does not count as joined to its own straight wall (the pieces end to end that turn less than 20°) when that wall lies behind it: more than 30° behind square, as for a closing. That is the stroke itself, not another wall. Every other touch still joins: another wall, a T, a corner, and the next piece where two pieces meet. Two pieces meet end to end only when each runs on past the other's end, so a tiny piece lying back alongside a wall's end doesn't make a stroke beside it part of that wall. So a door edge closes the same whether its wall is drawn whole or in pieces of any length. Code: `_closings` and `_straight_runs` in `app/rules/map_area.py`; tests in `backend/tests/test_map_area.py` under "where a gap is closed", each row drawn and reversed.

| # | Layout (a wall along y 10) | Expected | Why | Main | Result |
|---|---|---|---|---|---|
| 1 | Pieces of 9.7 and 0.3 m, a 3 m door, then a 7 m wall | closed across from both jambs, (10, 10) to (13, 10) and back | as the wall drawn whole | only from the far jamb | as expected |
| 2 | Both sides of the door end in 0.3 m pieces | closed across from both jambs | as drawn whole | door open | as expected |
| 3 | Slanted outline, the 3.2 m gap between 0.3 m end pieces on both sides | asked; 221 cells go | the gap closes as drawn whole | door open, nothing asked, nothing goes | asked, 221 |
| 4 | Row 1, the 0.3 m piece's end 0.2 m from a crossing wall at x 10.2, a wall 2 m ahead | no closing from that end | it sits on the crossing wall, as drawn whole | the same | as expected |
| 5 | A 0.3 m stub straight out of the middle of a wall (a T), a wall 2 m ahead of its tip | no closing from the tip | it sits on the wall it leaves: another wall, not its own stroke | the same | as expected |
| 6 | Row 1 with a wall going on at a right angle from the 0.3 m piece's end (an L corner), a wall 2 m ahead | no closing from the corner | it sits on the corner's other wall | the same | as expected |
| 7 | A 0.3 m last piece that turns 45° at the jamb (a pen hook) | unchanged: the hook's tip stays joined, the door closes only from the far side | the hook turns more than 20°, so it is not the same straight wall; drawn whole gives no answer here | the same | as expected (a limit, below) |
| 8 | A stroke drawn 0.1 m beside a wall's free end, overlapping it, with its last 0.09 m a piece of its own | the same closings as with that stroke whole | the tiny piece lies back alongside the wall's end; it doesn't run the wall on | the same | as expected |
| 9 | Random check: loosely drawn outlines (the #216 fuzz), each wall cut at random points (pieces down to a few cm, a short piece at an end on 30% of walls), strokes flipped and shuffled | the same closings as drawn whole | the rule | 1808 of 2000 maps differ (981 with no forced short end pieces) | the same on 1999 of 2000 maps, also with a short end piece on 80% of walls or on none; seed 392 is row 11. 20 seeds are a test |
| 10 | Every other row of the map-area tables, the samples | unchanged | none of their door edges ends in a piece under 0.4 m | | unchanged: every map-area, rules and bots test passes. Of 2000 random maps drawn whole, 11 change their closings; of the first 300, none changes a question or the map. 10 of the 11 have a 0.32 to 0.38 m piece at a door's edge, now closed from both jambs. On the other (seed 731), a 0.6 m stroke lies 0.1 m beside a wall's end and runs 0.2 m past it: it reads as the wall running on, so its tip gets a closing too; the far jamb's closing seals the door either way |
| 11 | Seed 392: a stroke drawn 0.1 m beside a wall's end, alongside it for 2.7 m, both cut where they pass each other | the same closings as drawn whole | the rule | the same | not met: the stroke's joint 0.1 m from the wall's joint links the two as one straight wall, and the wall's end gets a closing it doesn't get drawn whole. A strict expected failure in the test; main reads it the same whole and in pieces |

**Limits.**
- A last piece that turns more than 20° (row 7) still joins its own stroke. Code can't tell a pen hook from a short wall turning into the door.
- A stroke drawn on top of a wall, within a few centimetres of parallel, can read as that wall running on (rows 10 and 11). Linking each end only to its nearest end fixes row 11 but breaks seed 731 the other way, so it is left as it is. The check that two pieces each run on past the other's end only matters for pieces under about 0.43 m (0.4 m over cos 20°), so #217's 2.5 m pieces are untouched.
- Only the closings are covered. The checks for drawing in the outside ground (#177, #180) had their own 0.4 m end test and sampling, so short pieces still changed the question; fixed in #257 (below).

**Speed:** the same as main (paper sample 5.7 ms against 5.6, digital 3.9 against 3.8; the work per closing is one more mask).

## Short pieces and the outside question (#257)

The check for a corner drawn past (#177) followed a straight wall piece by piece with its own 0.4 m tests, so a wall in short pieces could get a different question from the same wall drawn whole. With #252's random check (each wall cut at random points, a 2 to 38 cm piece at an end on 30% of walls, strokes flipped and shuffled), 9 of the first 300 maps were asked differently (2000 maps: 60).

**Causes**, found by tracing the maps that differ:
1. A free end on a last piece under 0.4 m sat on its own previous piece, so it was never a corner drawn past: #252's blind spot, in this check. 5 of the 9.
2. The walk along the wall went to the first piece end within 0.4 m, not the nearest: it could skip a piece under 0.4 m, whose stretch stayed drawing, or go back and forth between two short pieces until it ran out of length. 2 of the 9.
3. The wall had to run on past the corner, so a spur that only starts at it is drawing. Drawn whole that means more than 0.4 m past it; in pieces any next piece counted, however short. 2 of the 9.
4. A wall's joint within 0.4 m of the stroke counted as that wall ending on it (a T), and a corner past a piece's end was put at the joint. Both move the corner along the stroke. 3 more maps in the 2000.

**Rule.** As in #217 and #252: a straight wall in pieces is read as the wall drawn whole.
- An end can be a corner drawn past when it is free by the closings' test: touching only its own straight wall behind it doesn't join it.
- The walk goes from each piece to the nearest piece end that runs straight on, never to a piece it has been on.
- The wall must run on more than a wall's thickness (0.4 m) past the corner, measured over its pieces.
- A joint between pieces is no wall's end, and the gap between the two pieces is part of the wall: a wall or a stroke cut where they cross still crosses, and the gap's length counts in the 3 m.
- A corner whose foot lies past a piece's end belongs to the piece or gap of the same straight wall that has the foot within it, however many pieces on; when none has (a kinked joint, the foot outside both pieces) it stays at the piece's end, as on main.

Code: `_wall_ends`, `_overshoots`, `_feet_past_joints`, `_crossings` and `_Walls.after`, `_Walls.beyond`, `_Walls.runs` in `app/rules/map_area.py`. The room check (#180) walks a straight wall the same way. Tests in `backend/tests/test_map_area.py` under "short pieces and the outside ground", each row drawn and reversed and checked against the same wall drawn whole.

| # | Layout (SLANTED, sheet 50 × 45 m) | Expected | Cause | Main | Result |
|---|---|---|---|---|---|
| 1 | Right wall 2 m past the bottom corner, its last 0.3 m a piece of its own | asked; 533 go, as drawn whole | 1 | nothing asked | as expected |
| 2 | The same 2.5 m past the corner, in 0.3 m pieces | asked; 612 go | 1 | nothing asked | as expected |
| 3 | 3 m past the corner in pieces of 2, 0.2 and 0.8 m | asked; 691 go | 2 | nothing asked (in this stroke order; asked in the reverse order) | as expected |
| 4 | A stub across the slant at x 30, 0.3 m in and 2 m out, its inner 0.2 m a piece of its own | nothing asked: a spur, as drawn whole | 3 | asked, 305 | as expected |
| 5 | Right wall 3.15 m past the corner, cut 0.3 m past the corner | nothing asked: over 3 m, as drawn whole | 4 (the corner put at the cut, 2.85 m from the end) | asked, 770 | as expected |
| 6 | A stroke across the slant at 45°, 1 m in and 3.15 m out; the slant cut 0.5 m from the crossing, its joint 0.35 m from the stroke | nothing asked, as drawn whole | 4 (the joint read as a wall ending 2.8 m from the end) | asked, 79 | as expected |
| 7 | 3.2 m past the corner in 0.32 m pieces; 4.5 m in 0.3 m pieces; a 2.5 m spur at 45° from the corner in 0.3 m pieces | nothing asked, as drawn whole | | the same | as expected |
| 8 | A stroke across the slant at x 30, 1 m in and 2.6 m out; the slant cut where it crosses, the pieces meeting on the stroke or each stopping 0.1 m short of it; the same at x 12, meeting on the stroke | asked; 354 go (x 12: 98), as drawn whole | the gap at a joint; at x 12 the pieces' ends sit a rounding error off the stroke, so crossings take a millionth of a metre of slack | as expected | as expected (a first version that only dropped joints lost the question when the pieces stop short; without the slack x 12 asks nothing) |
| 8a | The same stroke cut 0.1 m short of the slant on either side; and both the stroke and the slant cut so | asked; 354 go, as drawn whole | the stroke's gap crosses the slant, or the slant's gap | stroke cut: nothing asked; both cut: as expected | as expected |
| 8b | Random map 401: its bottom wall and the stroke across it both cut 0.1 m short of the crossing | asked, 60.25 m², as drawn whole | as 8a | as expected | as expected (the version before the review asked 17.5 m²) |
| 8c | The right wall to 3.1 m past the corner in pieces 5 to 35.8, 35.85 to 35.95, 36.05 to 36.15 and 36.2 to 39.1: the corner's foot in a 0.1 m gap two pieces on | nothing asked: over 3 m, as drawn whole | the foot looked for in every piece and gap of the wall, not just the next | asked, 192.5 m² | as expected |
| 9 | The right wall running on 2 m past the corner at a 15° kink, the slant's end 0.12 m out on the kink's outer side, past both pieces' ends | asked; 529 go, as on main (no whole twin) | a corner past a kinked joint | as expected | as expected |
| 10 | A sweep: the overshoot (1.5 to 3.1 m) as its own piece meeting the right wall at the corner; row 8 with the pieces 0 to 0.2 m short; row 9 at 5°, 10° and 15° to either side. Each at 4 placements (shifted, and turned 7° and −11°), each stroke flipped on its own | as drawn whole, or as main for the kink | | | as expected on all |
| 11 | Random check, 300 maps | the same questions (tint, size, stored point) as drawn whole | the rule | 9 differ | 0 differ. 31 maps are a test: the first 20, and 11 that main asks differently (the rest of the 9, and the 3 of cause 4) |
| 12 | The same, 2000 maps | the same | the rule | 60 differ | 4 differ, by rounding only (a limit, below); 0 when each piece at a wall's end keeps the wall's exact end point (main: 56) |
| 13 | The same, 2000 maps, a short end piece on 80% of walls, exact end points | the same | the rule | 99 differ | 3 differ (a limit, below) |
| 14 | Maps drawn whole; each wall in 2.5 m pieces (#217's check); every other table row, the samples | unchanged | | | 1999 of 2000 maps drawn whole equal main's (questions, stored points, maps with and without answers); 2.5 m pieces ask as drawn whole on 300 of 300; every map-area, rules and bots test passes |
| 15 | Map 1841 drawn whole: a 2.96 m stroke starting 0.26 m from the bottom-right corner, in line with the right wall (16° off), running on out | nothing asked: with the gap the wall runs 3.22 m past the corner, so it is drawing | gap counted in the 3 m | asked 75.75 m²: main measured 2.96 m from the stroke's end | as expected; the one map drawn whole that changes |
| 16 | Crossings in 800 random maps (548 pairs of a wall and a stroke across it): the wall, the stroke or both cut at the crossing, meeting on it or each stopping 0.1 m short | the same questions as drawn whole | the rule | meeting: 8 and 8 differ (stroke cut, both cut); 0.1 m short: 2, 46 and 12 (wall, stroke, both) | 0 differ in every case |

**Limits.**
- Rounding: the check's pieces put a wall's end point a rounding error off (1.9500000000000002 for 1.95). When a cell centre lies exactly half a wall's thickness from a wall, or from the box's edge, that cell can flip, and the question can change by a cell or two (4 of 2000 maps). Not a rule question: with exact end points none differ.
- Samples: the room check (#180) reads cells every 0.25 m along each piece, so the samples fall elsewhere in pieces. On 3 of 2000 maps with many short end pieces that flips its 1 m outline test and the question. Drawn whole, 952 and 1531 change their question too when the sample step goes from 0.25 to 0.255 or 0.26 m; 1950 drawn whole keeps its question from 0.22 to 0.3 m, but in pieces it asks as drawn whole at a 0.24 m step. So this is where the samples fall, not the pieces' ends. Fixed in #277 (below).

**Speed** (fresh `map_area`, same run as main, a busy machine): paper sample 5.6 ms (main 5.6), digital 3.8 ms (3.7); the random check's maps, median 3.4 ms (3.4), in pieces 4.6 to 4.8 ms (4.6); random maps of 400 walls inside a 100 × 80 m outline, median 95 to 96 ms (92 to 97); the same cut into about 1100 uneven pieces, about 570 ms (445): the joints' gaps are tested like pieces. Which wall ends are joined is found once per map, for the closings and this check.

## Samples along whole walls (#277)

The checks for drawing in the outside ground (#177, #180) read cells at points every 0.25 m along each piece, so where the points fell depended on where a wall was cut. The room check's 1 m outline test is sensitive to that: on 3 of 2000 random maps with a short end piece on 80% of walls (#257 row 13) the question changed.

**Rule.** A straight wall (pieces end to end that turn less than 20°, gaps at joints included) is sampled as one wall: evenly, every 0.25 m or less, from one end to the other. The room check reads only these points. Each piece keeps the wall's points that fall on it, and its own two ends, for the other checks and to cut the outline out of the drawing. A wall drawn whole samples as before.

- **The number of steps** is counted the same way for a wall drawn whole and for a run of pieces: a length a rounding error over a whole number of steps (7.750000000000002 m) gets no extra step. Before the review a wall drawn whole got one (33 points 0.242 m apart against 32 at 0.25 m in two pieces), on about one wall in nine with 2-decimal end points along an axis.
- **Each piece lies in exactly one straight wall**, whatever the order the walls come in. Two piece ends link when they run straight on and each is the other's nearest such end (a tie goes by where the pieces lie, not their order). Before, a stroke in line with a wall that starts within a wall's thickness of a joint could pull one piece into two runs, and the piece kept whichever came last. An exact tie (three ends in line at one point) was broken by position; see #324 below.

Sampling only the room check along the whole wall was not enough: on map 1048 (short end pieces on 30% of walls) the room check then found the same stretch as drawn whole, but the stretch it frees was cut back out of each piece at the piece's own points, so the question was lost. Code: `_Walls` (`linked`, `run`, `sampled`, `_lattice`), `_steps` and `_behind_rooms` in `app/rules/map_area.py`; tests in `backend/tests/test_map_area.py` (`test_a_random_map_with_short_end_pieces_is_asked_about_as_drawn_whole`, the rounding-error lengths, and the order of walls).

| # | Layout | Expected | Main | Result |
|---|---|---|---|---|
| 1 | Seeds 952, 1531, 1950: random maps, each wall cut at random points with a short end piece on 80% of walls, exact end points | asked as drawn whole: 17.75, 23.75, 38.25 m² | 952 asks 19.25 and 17.75 m²; 1531 and 1950 ask nothing | as expected |
| 2 | The same check, 6000 maps | the same questions (tint, size, stored point) as drawn whole | 7 differ (952, 1531, 1950, 2610, 3110, 3520, 5373) | 0 differ; the 7 are a test |
| 3 | The same, end pieces not kept exact (rounded end points), 2000 maps | as drawn whole | 3 differ | 0 differ |
| 4 | #257's check (a short end piece on 30% of walls), 2000 maps, with and without exact end points | as drawn whole | 0 differ | 0 differ (row 5's map 1048 shows why the pieces take the wall's points too) |
| 5 | Map 1048, short end pieces on 30% of walls, with only the room check sampled along the whole wall | asked 55.75 m², as drawn whole | as expected | nothing asked, so the pieces take the wall's points too; then as expected |
| 6 | #217's check: every wall in 2.5 m pieces, 2000 maps | as drawn whole | 1 differs (952) | 0 differ |
| 7 | Maps drawn whole, 2000 | unchanged | | the questions, stored points, and the map with no answers and with every answer "outside" equal main's on all 2000 |
| 8 | Every row of the map-area tables, the samples | unchanged | | every map-area, rules and bots test passes |
| 9 | A wall from x 15.67 to 23.42 (7.750000000000002 m), drawn whole or cut in the middle; also 3.13 to 9.38 | the same points | 33 points drawn whole, 32 in pieces | the same 32 points |
| 10 | Walls (0, 5)-(10, 5) and (10, 5)-(20, 5), a stroke (10.05, 5)-(17.03, 5), in any order | the same points whatever the order | the first wall 42 points with the stroke's run, or 41 with the second wall's | 41 points in every order (the first two walls are one run, the stroke its own) |
| 11 | After both: rows 2 to 7 again | as above | | the same: 0 differ on every random check; the 2000 maps drawn whole equal main's |

**Speed** (fresh `map_area`, same run as main): paper sample 6.0 ms (main 6.0), the random check's maps median 4.1 ms (4.3), in pieces 6.6 ms (6.8); random maps of 400 walls inside a 110 × 90 m outline 94 ms (92), the same cut into about 1100 uneven pieces 854 ms (801): each straight wall is walked once to share out its points. After the review fixes, same run as main: 88 ms (87) and 770 ms (754).

## Ties where piece ends meet (#324)

**Decision (user, 2026-11-30).** Since #277 two piece ends join into one straight wall when each is the other's nearest straight-on end. An exact tie (several ends at one point, as with snapped coordinates) went to the far end with the smaller coordinates, so where three ends in line meet, the wall could split, and which way depended on where the drawing sits and which way it points.

**Rule.** Two piece ends link when they run straight on (within a wall's thickness, turning less than 20°) and each is the other's first choice:
1. the nearest end; ends within a micrometre of the nearest tie with it (rounding);
2. of a tie, the pieces that turn least from this one; turns within 5° of the least count as equal;
3. then the piece that carries the wall farthest on: its far end farthest along this end's direction;
4. still tied (the same stroke drawn twice, or a fork and its mirror image): the far end's coordinates, as before.
5. Ends left without a partner then choose again among themselves, until no new pair links.

**Why.** "Farthest on" is what drawn whole means: across a joint the wall goes on, while a stroke laid over it from the joint stops inside it. Then the run samples exactly the drawn-whole points. On probe 2 that is all 81 points. The chain A-B-C would count the overlaps twice (20.4 m of run) and keep 3 of the 81. "Least turn" comes first because a longer stroke leaving the joint at 15° is not the wall (row 11); within 5° a wall drawn with a slight kink still carries on (row 12). Step 5 keeps a second stroke whole when both strokes are cut at the same point (row 13): without it, both its ends pick the winning pair and are left over.

Code: `_Walls.linked` and `_Walls._choice` in `app/rules/map_area.py` (`SAME_TURN_DEG`, `TIE_M`); tests in `backend/tests/test_map_area.py` under "ties where piece ends meet": each row placed rightward, mirrored, down, up and turned 37°, each stroke drawn either way, in two orders.

Pieces are letters in the order given; metres, y down. "Main" is the grouping before. Every row was also run turned 123°, with strokes flipped and in other orders: the same grouping each time (row 14: the same geometry; row 19: mirror images swap).

| # | Situation | Ends that link | Runs | Main | Why |
|---|---|---|---|---|---|
| 1 | Probe 1, → : A (0, 5)-(10, 5), B (10, 5)-(20, 5), C (10, 5)-(16, 5) | A's end, B's start | AB + C | AC + B | B and C tie at A's end and both run dead straight; B carries on to 20, C stops at 16 inside the wall. Drawn whole: a wall 0 to 20 and a stroke 10 to 16 |
| 2 | Probe 1, ← : A (20, 5)-(10, 5), B (10, 5)-(0, 5), C (10, 5)-(4, 5) | A, B | AB + C | AB + C | as row 1 |
| 3 | Probe 1, ↓ : A (5, 0)-(5, 10), B (5, 10)-(5, 20), C (5, 10)-(5, 16) | A, B | AB + C | AC + B | as row 1 |
| 4 | Probe 1, ↑ : A (5, 20)-(5, 10), B (5, 10)-(5, 0), C (5, 10)-(5, 4) | A, B | AB + C | AB + C | as row 1 |
| 5 | Probe 2, → : A (0, 5)-(10.1, 5), B (10, 5)-(10.3, 5), C (10.2, 5)-(20, 5) | A's end, C's start | AC + B | AB + C | at A's end B starts 0.1 back and C 0.1 on: a tie. C carries the wall to 20, B stops at 10.3. A and C are the wall 0 to 20 with a 0.1 m gap, sampled exactly as drawn whole; B is a 0.3 m piece lying over the joint, its own run (like a stroke laid over the wall). The user chose this over one chain ABC (row 16) |
| 6 | Probe 2, ← : A (20, 5)-(9.9, 5), B (10, 5)-(9.7, 5), C (9.8, 5)-(0, 5) | A, C | AC + B | AC + B | as row 5 |
| 7 | Probe 2, ↓ : A (5, 0)-(5, 10.1), B (5, 10)-(5, 10.3), C (5, 10.2)-(5, 20) | A, C | AC + B | AB + C | as row 5 |
| 8 | Probe 2, ↑ : A (5, 20)-(5, 9.9), B (5, 10)-(5, 9.7), C (5, 9.8)-(5, 0) | A, C | AC + B | AC + B | as row 5 |
| 9 | T: row 1 and a stem D (10, 5)-(10, 12) | A, B | AB + C + D | as row 1 (AC + B + D) | the stem turns 90°: never a candidate |
| 10 | L: A (0, 5)-(10, 5), D (10, 5)-(10, 15), and C (10, 5)-(16, 5) running on from the corner | A, C | AC + D | the same | a control: only one end runs straight on, no tie |
| 11 | Shallow stroke: A and B as row 1, C 12 m from (10, 5) at 15°, to (21.59, 8.11) | A, B | AB + C | AC + B (2 of 3 placements) | C reaches farther along A (11.6 m against 10) but turns 15°; B runs dead straight. Drawn whole: a wall and a stroke leaving its middle |
| 12 | A kinked wall: A (0, 5)-(10, 5), B 10 m on at a 3° kink, to (19.99, 5.52), C (10, 5)-(13, 5) dead in line | A, B | AB + C | AC + B or AB + C | 3° is within 5° of C's 0°, so both count as straight and B carries the wall farther (9.99 m against 3). The user chose this: a wall drawn with a slight kink is still the wall. A stroke under 5° off that runs farther than the wall's next piece takes the joint the same way |
| 13 | Two strokes cut at one point: W (0, 5)-(20, 5) as A to 10 and B from 10; V (4, 5)-(16, 5) as C (4, 5)-(10, 5) and D (10, 5)-(16, 5) | A, B; then C, D | AB + CD | AD + B + C, or A + BC + D | first A and B (they carry farthest); C's and D's ends are left and pair in step 5. Both strokes whole, every drawn-whole point kept. Without step 5: AB + C + D |
| 14 | The same stroke twice: A (0, 5)-(10, 5), B and B' both (10, 5)-(20, 5) | A and B or B' (by order) | AB + B', or AB' + B | the same | B and B' are the same line both ways; either way the same points |
| 15 | Chain of 4 and a stroke at its middle joint: A (0, 5)-(5, 5), B to (10, 5), C to (15, 5), D to (20, 5); E (10, 5)-(13, 5) | A-B, B-C, C-D | ABCD + E | ABE + CD (→, ↓) | at B's end C carries on to 20 (its run) and E stops at 13 |
| 16 | Known limit (accepted): a chain of 4 tiny overlapping pieces: A (0, 5)-(10.1, 5), B (10, 5)-(10.3, 5), C (10.2, 5)-(10.5, 5), D (10.4, 5)-(20, 5) | A-C, B-D | AC + BD | ABD + C or ACD + B | from A's end C carries farther than B; from D's end B farther than C. Together the two runs keep every drawn-whole point, but a 1 m outline stretch across 10 to 10.5 is split between them (the room check, #180). It needs pieces under 0.4 m overlapping by exactly the gap on the other side; not seen in the random checks. Preferring the piece that starts first gives ABCD here and ABC in row 5, but breaks row 17 and loses 78 of 81 points in row 5 |
| 17 | A short stroke starting before the joint: A (0, 5)-(10, 5), B (9.9, 5)-(12, 5), C (10.1, 5)-(20, 5) | A, C | AC + B | AB + C (→, ↓) | B and C tie at 0.1 m; C carries on to 20. Drawn whole: a wall 0 to 20 and a stroke 9.9 to 12 |
| 18 | Just outside a tie: A and B as row 1, a stroke (10.05, 5)-(17.03, 5) (#277 row 10) | A, B | AB + C | the same | B is nearer (0 against 0.05 m): no tie, as before |
| 19 | A fork and its mirror image: A (0, 5)-(10, 5), B and C each 10 m from (10, 5), at +10° and −10° | A with the one whose far end has the smaller coordinates | AC + B (here) | the same | equal turn and reach: nothing tells them apart, so a mirror image picks the other. Neither drawn whole is one wall with A |

**Checks.**
- #277's random checks (short end pieces on 30% and 80% of walls, exact or rounded end points; 2.5 m pieces), 6000 maps each: 0 differ from drawn whole, except 2 maps with short end pieces on 30% of walls (3928, 4304: main asks the same there, so not ties; fixed in #400, below). Maps drawn whole: the questions, and the maps with no answers and with every answer "outside", equal main's on all 3000 compared. These checks never meet a tie, so they don't choose a rule.
- A new check that does meet ties, 2000 maps: each wall over 2 m, by chance, cut at a point with a stroke laid over it from the joint, or through the joint and cut there too. Does each piece carry the points of the wall and stroke drawn whole? Main misses points on 1887 and 1992 of the 2000 maps; now none. Without step 5 the rule misses points on 9 and 1992 maps. 10 maps are a test. The questions on these maps differ from drawn whole on about 1 map in 100 before and after: the closings read a stroke over a wall as that wall running on (#252's limit), not the runs.

**Speed:** linking the ends of 150 uneven pieces takes 4.2 ms (main 2.8); `map_area` on those maps is the same (17.4 ms against 17.5): the runs are only walked when outside ground is checked for drawing.

## A piece's end cuts the drawing as the wall drawn whole (#400)

**Cause.** On #277's random check (short end pieces on 30% of walls) maps 3928 and 4304 lost one question in pieces (52.75 m² and 28.75 m²). The closings, the walls' cells and the samples were the same as drawn whole; the first difference was in the drawing check (`_drawing`). On map 3928 a stray stroke from (32.88, 5.22) to (28.18, 5.72) runs about 2.3 m outside the top outline wall (y 7.81), which has a gap from x 28.48 to 30.54. The doubled-line pass marks the stroke's samples that lie beside an outline wall as that wall drawn twice; over the gap there is no wall, so x 28.67 to 30.41 stay unmarked and 28.43 and 28.18 are marked again. The marked samples are cut out of the drawing, which then runs between the unmarked samples. Drawn whole its end is the wall's own sample at x 28.67. In pieces, a piece ending at x 28.535, between the wall's samples 28.43 (marked) and 28.67, keeps its own end as a sample (#277), unmarked, and the drawing reached it: 0.135 m further. Grown by a cell, that covered one more cell of ink beside the outside ground, the region counted as drawn in, and it was not asked about. Map 4304 is the same: a stroke from (13.24, 39.89) to (14.18, 40.08) along the bottom wall, marked at 13.24 and 13.48, a piece end at x 13.646 before the wall's next sample 13.71. Map 4304 also closes a gap to a foot y 24.7 in pieces and 24.699999999999996 drawn whole, which marks 3 more cells; that region is drawn in either way, so it changes no question.

**Rule.** In a straight wall in pieces, a piece's own end is marked when either of the wall's own samples right before and after it (every 0.25 m along the whole wall) is marked. So the drawing is cut at the wall's own samples, as drawn whole. Where pieces leave a gap at a joint, one of those samples can lie in the gap, on no piece; then the end is left as it is (judging it by samples further off made one gapped map worse in review, seed 1508). Code: `_Walls.as_whole` in `app/rules/map_area.py`, called in `_drawing`; tests `test_a_random_map_cut_where_a_stroke_is_drawing_is_asked_about_as_drawn_whole` (both maps, exact and rounded end points) and `test_a_piece_end_beside_a_gap_at_a_joint_is_left_as_drawn` (seed 1508).

**Checks** (6000 maps each, with and without the rule): short end pieces on 30% of walls, exact or rounded end points: 2 differ → 0; on 80% of walls, exact or rounded: 0 → 0; every wall in 2.5 m pieces: 0 → 0. Maps drawn whole: the questions, and the maps with no answers and with every answer "outside", equal on all 6000. #324's maps with strokes laid from joints (2000, from and through the joint): 16 and 24 differ from drawn whole with or without the rule (#252's known limit, above). Pieces with gaps at the joints (each wall cut at 0 to 3 points, inner ends pulled back 0.02 to 0.17 m), 2000: the same 8 maps differ with and without the rule; those 8 are #427 (gapped joints), and map 4304's closing foot rounded across a cell line is #428 (float noise at a cell edge). The 6000-map check takes about 80 s on 8 processes (`cut_off_ground` on each map in pieces and drawn whole), as before.

## Small gaps at joints (#427)

The gapped-joint check (each wall cut at 0 to 3 points, each inner end pulled back 0.02 to 0.17 m, so gaps of 0.04 to 0.34 m: still one straight wall by the joint rule, ends within a wall's thickness of 0.4 m turning less than 20°) differs from the same map drawn whole on 8 of 2000 maps and 34 of 6000 on main (after #428). Each map was traced to the first step that differs.

**Causes.**
1. **Doubled lines (23 maps).** The check for a stroke drawn alongside the outline (#177) looks for the outline wall beside each of the stroke's samples piece by piece. A sample whose foot on the outline falls in the gap at a joint is beside no piece, so it stays drawing; drawn whole it is the outline drawn twice. One sample is enough: grown by a cell it covers ink beside the outside ground, the region counts as drawn in and is not asked about. Map 242: a stroke from (4.2, 16.51) to (3.41, 12.36) runs beside the left wall; its sample at (3.64, 13.58) faces a gap; drawn whole 49 m² is asked about, in pieces nothing. Maps 198, 242, 392, 996, 1205, 1529, 2158, 2237, 2256, 2362, 2387, 2728, 3429, 3471, 3562, 4197, 4226, 4475, 4930, 5076, 5182, 5395, 5805.
2. **A wall cell beside the gap (4 maps on the first check: 1048, 3402, 3690, 5809; 3 on the corrected one: 3690, 3870, 4250).** A cell within 0.2 m of the wall drawn whole but more than 0.2 m from both piece ends at the gap is wall drawn whole and open in pieces. This is the walk grid itself (`grid.py` marks each piece on its own), so the region is one cell bigger (on 3690 and 3870 the question grows by that cell; on 4250 the region with the extra cell no longer touches the stroke's ink, so it is asked about, 22.25 m², where drawn whole it counts as drawn in). A known limit here; fixed in #446 (below). With the gaps at joints filled as wall in the map area, all 3 ask as drawn whole (a test), 4250 only with cause 6's rule too.
3. **A piece dropped by the check (6 maps: 1884, 3801, 4515, 4719, 5042, 5049).** The check dropped a piece when two cuts lay closer than their pulled-back ends, which left 0.40 to 0.52 m between the pieces left: more than a wall's thickness, so by the joint rule two strokes with free ends, closed across. The check was wrong, not the code (decided 2026-12-01, the joint stays at a wall's thickness): `gapped` now leaves out a cut under 0.4 m from a wall's end or another cut, so every gap is 0.04 to 0.34 m. That changes every map the check draws, so its counts below are for the corrected check.
4. **A closing's foot in the gap (1 map: 4040).** Drawn whole, the free end at (22.73, 40.07) closes 1.137 m to a stroke, the foot in what becomes a 0.23 m gap and just inside the 30° a closing may point behind square. In pieces the two piece ends lie 1.14158 m (behind square) and 1.14164 m (ahead); the joint rule (#217) skips the ahead one because its straight wall comes nearer, and the end closes 2.78 m to another wall. The same shift (a closing to a piece end instead of the foot in the gap) moves closings on 198, 392 and 1529 without changing a question.
5. **A crossing in the gap past a piece (1 map on the corrected check: 2012).** The corner check (#177, #257) needs the stroke to run on more than a wall's thickness past the junction, measured over its pieces. When the junction (the outline crossing the stroke) lies in the gap past a piece's end, the measure started at that piece's end and stopped once 0.4 m was reached, then took off the stretch from the piece's end to the junction: 0.42 − 0.08 m, under 0.4, though drawn whole the stroke runs 1.26 m on. Fixed: the run is measured until it is 0.4 m past the junction itself.

6. **The drawing mask across a gap (found in review, map 4250).** The strokes left as drawing are marked one capsule per piece, so a stroke drawn in pieces with a 0.17 m gap left the gap unmarked, and the ink beside the gap was read otherwise than drawn whole (with the cell of cause 2 filled, the pieces still asked a question that drawn whole doesn't). Fixed: where the drawing reaches both piece ends of a joint, it runs on across the gap.

**Rule (cause 1).** The gap at a joint is part of the wall for the doubled-line check too, as it already is for the corner check (#257): a stroke's sample whose foot falls in the gap between two pieces that run straight on is beside the outline wall there. What counts as a joint is unchanged. Pieces a rounding error apart (a micrometre or less) are no gap here either: a gap of 1e-13 m has no direction, so a stroke at right angles to it read as running alongside (found in review: SLANTED's bottom wall cut at its middle that way, a stroke 0.5 m beside the joint, asked 230 m² where the exact joint asks nothing; a test).

**Rule (cause 4).** The same for the closings (#217): a free end's nearest point may lie in the gap at a joint of a straight wall (a foot strictly between the two piece ends), and a joint is skipped when the straight wall, gaps included, comes nearer. So a free end closes to the foot in the gap when that is ahead and nearest, as drawn whole. Pieces meeting a rounding error apart (a micrometre or less) leave no gap: almost every foot would fall within it, and its joint could never be skipped. This reads #257's "the gap is part of the wall" into #217's closing rule; it is its own commit and can be dropped without the doubled-line fix.

**Known limit.** An end that sits on the gap itself (within 0.4 m of it but more than 0.4 m from both piece ends, so about 0.36 to 0.4 m off a wall with a gap over 0.3 m) is joined drawn whole and free in pieces: it gets a short closing to the foot in the gap, which seals the same ground. Not seen in the random checks. Main has it too (the free end closes to a piece end instead); accepted as a known limit, follow-up #452.

**Cases.** SLANTED with a stroke drawn again 0.8, 1.6 or 2.5 m outside its bottom wall (#177's doubled rows) or 0.8 m inside; the bottom wall cut at 33 points from 10% to 90% along it, a gap at the cut. "Differ": cut points where the question or the loss after "outside" differs from the wall drawn whole (255, 394 and 481 cells out; 223 in).

| # | Gap at the joint | A joint? | Expected | Main: differ of 33 (0.8 / 1.6 / 2.5 out) | After |
|---|---|---|---|---|---|
| 1 | 0.04 m, straight on | yes | as drawn whole | 3 / 4 / 5 | 0 / 0 / 0 |
| 2 | 0.2 m | yes | as drawn whole | 11 / 26 / 22 | 0 / 0 / 0 |
| 3 | 0.34 m, the check's largest | yes | as drawn whole | 14 / 33 / 28 | 0 / 0 / 0 |
| 4 | 0.39 m | yes | as drawn whole | 15 / 33 / 28 | 0 / 0 / 0 |
| 5 | 0.41 or 0.45 m | no: over a wall's thickness, two strokes | as main: a closing crosses it, nothing beside the gap | 15 / 33 / 28 | as main |
| 6 | Any of these, the stroke 0.8 m inside | either | as drawn whole | 0 | 0 |
| 7 | 0.3 m, the second piece turned 25° (a corner) | no straight run | as the corner drawn joined | 0 (1.6 out) | 0 |
| 8 | 0.3 m, the second piece turned 2° either way | yes | as the kinked wall drawn joined | 26 and 26 (1.6 out) | 14 and 0: on the outer side of a kink a sample's foot lies on neither piece, joined or with a gap, so which samples fall there is chance. A limit of the doubled-line check at kinks, not of gaps (follow-up) |
| 9 | Cause 2: a cell beside the gap | yes | as drawn whole | one cell more on 4 of 6000 maps | known limit (#446); the test expects the 3 maps of the corrected check to fail |
| 10 | Cause 3: 0.40 to 0.52 m left by a dropped piece | no | not a case: the check no longer drops a piece | 6 of 6000 maps differ | the check corrected |
| 11 | Cause 4: a free end's nearest point on a straight wall in the gap, ahead | yes | closed to the foot in the gap, as drawn whole | 1 of 6000 maps | 0; and a wall ending at (10, 10) with a straight wall 2 m off whose foot lies 28° behind square, cut 0.15 m before and 0.1 m past the foot: closed to the foot (main: no closing from that end) |
| 12 | Cause 5: a stroke crossing the outline in the gap 0.08 m past a piece's end, running on 1.26 m (map 2012) | yes | the outside part is a corner drawn past, as drawn whole | 1 of 6000 maps (corrected check) | 0 |

**Checks** (6000 maps each). The first check (it dropped pieces): 34 differ on main → 11 with cause 1's rule → 10 with cause 4's (1048, 1884, 3402, 3690, 3801, 4515, 4719, 5042, 5049, 5809: causes 2 and 3). The corrected check: 23 on main (260, 996, 1205, 1959, 2012, 2158, 2520, 2728, 3394, 3471, 3690, 3870, 4073, 4226, 4250, 4475, 4930, 5076, 5182, 5395, 5475, 5709, 5805) → 5 with cause 1's rule → 4 with cause 4's (4073) → 3 with cause 5's (2012): 3690, 3870, 4250, cause 2 (with cause 6's rule, found in review, still 3: 4250 now differs by the walk grid's cell alone). Short end pieces on 30% and 80% of walls, exact and rounded end points, and 2.5 m pieces: 0 → 0; maps drawn whole: the questions, the closings and the maps with no answers and with every answer "outside" equal main's on all 6000. Gapped maps whose closings differ from drawn whole (first check, 2000): 265 → 168; what is left are the dropped pieces (closed across, 0.4 to 0.62 m) and seed 392's stroke beside a wall's end (#217 row 11). #324's maps with strokes laid from joints: 16 and 24 differ, as on main. With these rules #400's guard (an end beside a sample in a gap is left as drawn) changes no gapped map on either check; its test map 1508 is drawn anew by the corrected check and still asks nothing. The 4 samples' rules results, map areas and recorded fix runs are unchanged. Speed on a busy machine: `cut_off_ground` on 300 gapped maps, median 7.1 to 9.6 ms against 6.7 to 8.9 ms on main; drawn whole 5.3 to 6.3 against 4.7 to 5.8. Code: `_doubled`, `_Walls.segments`, `_Walls.beyond`, `_overshoots`, `_drawing` (the gap bridged), `_wall_ends` (the gaps' columns), `_feet`, `_skip_joints` and `_straight_runs` in `app/rules/map_area.py`; tests `test_a_random_map_with_small_gaps_at_the_joints_is_asked_about_as_drawn_whole` (the first 20 maps, the 20 fixed maps of the corrected check, and the maps of cause 2, which pass since #446), `test_a_stroke_beside_a_gap_at_an_outline_joint_is_that_outline_drawn_twice` (rows 2 to 4), `test_a_free_end_is_closed_to_the_foot_in_the_gap_at_a_joint` , `test_pieces_meeting_a_rounding_error_apart_leave_no_gap_to_close_to`, `test_a_stroke_across_a_joint_a_rounding_error_apart_is_not_the_wall_drawn_twice` (and `test_with_the_cell_beside_each_gap_filled_the_map_is_asked_about_as_drawn_whole`, removed in #446: the walk grid fills the gap itself).

**Decided (2026-12-01).**
- Cause 2 is a known limit for now: the map area reads the walk grid, and filling the gap at a joint there (tried in the map area alone: the map area and the walk grid then disagree on that cell) is a change to `grid.py` that every rule and the bots read. Follow-up #446 (the walk grid fills a small gap at a wall joint), done below.
- Cause 3: the joint stays at a wall's thickness; the check was corrected.
- Kinks (row 8): the doubled-line check finds no foot on the outer side of a kink, joined or with a gap. A follow-up, done in #447 (below).

## The walk grid fills a small gap at a joint (#446)

**Decision (confirmed by the user 2026-12-01).** The gap between two wall ends that make a joint (ends within a wall's thickness, 0.4 m, turning less than 20°: the joint rule above, and each the other's nearest such end) is wall. The walk grid marks the straight line between the two ends as wall, 0.4 m thick, as it marks a wall. The map area's own wall cells (`_walls_closings`, and the walls the box's pen reads) use the same marking, so the map area and the walk grid agree, and the bots walk on it too. Before, each piece was marked on its own: a cell corner within 0.2 m of the wall drawn whole but over 0.2 m from both piece ends stayed open (cause 2 above). Code: `mark_walls` and `onward` in `app/rules/grid.py` (`TIE_M` moved there too) (`_Walls.onward` reads the same `onward`); tests in `backend/tests/test_rules_grid_joint_gap.py` and the gapped seeds in `backend/tests/test_map_area.py`.

**Cases.** "Placements": the wall moved 0 to 0.5 m along and across in 250 steps; "differ": placements where the pieces block other cells than the wall drawn whole (1 cell, up to 2 at a right-angle corner).

| # | Case | Main | After | Why |
|---|---|---|---|---|
| 1 | Wall at 0°, gap 0.04 to 0.39 m | 0 of 250 differ | 0 | the band of a 0° wall reaches past the gap |
| 2 | Slanted 10°, 30°, 45°, gap 0.04 m | 0 | 0 | the ends' discs cover the gap |
| 3 | Slanted, gap 0.2 / 0.34 / 0.39 m | up to 11 / 32 / 43 of 250 | 0 | the cell corner near the gap's middle is wall drawn whole |
| 4 | Gap 0.41 m or more | 12 to 49 of 250 | as main | not a joint: two strokes |
| 5 | Pieces a rounding error apart | 0 | 0 | nothing to fill |
| 6 | Kinked joint, 2° to 19°, gap 0.2 or 0.34 m | 0 to 13 of 250 against the kink drawn joined | the straight line between the ends filled; about as often a cell off the joined kink (45° wall, 10° kink, 0.34 m: 7 → 7) | the user's choice: the line the map area's other gap checks use. Running both pieces on to where their lines meet would match a joined kink but not the map area |
| 7 | Corner (25° or 90°) with a gap | up to 2 cells at the outer corner | as main | not a joint |
| 8 | A cover with its corner 0.3 m off a 0.34 m gap | 2 of 250 | 0: the cover plus the wall drawn whole | |
| 9 | A wall ending 0.3 m short of a cover | | as main | a cover is not a wall |
| 10 | A stroke at 15° ending 0.25 m from a piece end in the gap, the other piece's end 0.248 m away (random map 1337); a stroke ending 0.28 to 0.4 m from a cut in a wall in 2.5 m pieces (914, 1302, 1559, 5683) | | not filled to the stroke: the cells of the wall drawn whole | the piece end's nearest straight-on end is the other piece's. Filling every pair within 0.4 m (as the confirmed table first said) blocked one cell more than drawn whole on these 5 maps, with no question changed; changed in review of the random checks |

**Checks** (6000 maps, #427's corrected gapped check, each map on its own walk grid): questions differ from drawn whole on 5 → 0 (1695, 2064, 3690, 3870, 4250; on the drawn-whole map's grid it was the 3 known seeds); the maps with no answers and with every answer "outside" differ on 14 → 0; the walk grid differs on 251 → 0. Each wall in 2.5 m pieces and short end pieces on 30% and 80% of walls (exact end points on 80%): 0 maps differ before and after, walk grid included. Maps drawn whole: walk grid, questions, maps and closings unchanged on all 6000. The 4 samples: walk grid, map area, questions, closings and open edges unchanged, so the recorded fix runs replay as before.

**Who reads it.** Everything built on `Grid.from_layout`: the rules, the bots' walking, the map area, and rule 9's walk test (`Reach`, which builds its own 0.1 m grid with it). On rule 9's 0.1 m grid the fill changes cells on 1031 of 1500 gapped maps and on 3 maps drawn whole (55, 797, 1022), but no rule 9 result on 2000 + 2000 maps against marking each piece on its own (measured in review); kept, so rule 9 walks the same walls as everything else. Rule 9's own gap finding (`gaps.py`), sight rays and the bots' sight capsules still read walls per piece: capsules under 0.4 m apart overlap there, so nothing passes through a joint gap; only the notch beside it differs.

**Known limits.**
- Whether two ends exactly 0.4 m apart are a joint is decided by float noise (`apart <= 0.4`, no tolerance), as for the joint rule everywhere and for a wall end on a gap (#452). It now decides walk-grid cells too: measured in review, on 10 of 50 axis-aligned and 12 of 50 slanted joints exactly 0.4 m apart the reading flips with the rounding, and on 1 of 50 slanted ones the walk grid differs from a gap a hair shorter. Kept: a tolerance there would change maps drawn whole.
- A stroke whose end runs straight on to a piece end, nearer than the other piece's end, is joined to it instead, and the real gap is not filled (a 10° wall, a 0.3 m stroke: 6 of 250 placements a cell off drawn whole, 4 on main). Not seen in the random checks.

## A stroke outside a kink is the outline drawn twice (#447)

**Decision (confirmed by the user 2026-12-01).** A stroke's sample is also beside the outline wall when the nearest point of the wall's straight run (all its pieces and the gaps at its joints) lies at a joint: on the gap between the two piece ends, or on one of those ends. It must be 0.4 to 3 m away, the stroke within 15° of either piece there (whichever way the gap itself runs), that point near the markers' ground. On the outer side of a kink the sample's foot falls past the end of both pieces (and of the gap's line), so it counted for neither, joined or with a gap (#427 row 8); at an exact straight joint, float noise put the foot 2e-16 past both pieces; with the second piece set off 0.1 to 0.3 m to the side, or starting 0.1 to 0.3 m back over the first, the gap runs across the wall and failed the 15° test. "The nearest point" holds within 1e-9 m. Only joints of a straight run (turning less than 20°) count: past a corner the stroke stays drawing (#177). A joint is two ends where each piece runs on past the other's end; two ends that face away from each other (a short end piece and the piece before it, their outer ends under 0.4 m apart) are no joint, so the wall's free end never counts. Code: `_beside_joints` in `app/rules/map_area.py`, called from `_doubled`; tests in `backend/tests/test_map_area_kink.py`.

Found in review: a first version tested a wedge past each piece end instead of the nearest point, which missed joints set off to the side or overlapping and wrongly marked samples at overlapping joints; testing the nearest point directly fixed both. Testing it on all joint pairs then misread a wall's free end as a joint on 4 random maps with short end pieces (5751, 1814, 5338, 5443; ends facing away), fixed by the rule above.

**Cases.** SLANTED's bottom wall kinked at 33 points from 10% to 90% along it, the kink pushed out (the outside of the map is its outer side), a straight 4 m stroke outside it, half the turn off each piece, its middle facing the kink. Counts are cut points where the doubled-line check leaves at least one of the stroke's samples as drawing.

| # | Kink | Stroke out | Main: joined / 0.3 m gap | After |
|---|---|---|---|---|
| 1 | 0° (straight) | 0.8 / 1.6 / 2.5 m | 5 / 1 / 1 of 33 (float noise at the joint); gap 0 | 0 |
| 2 | 2° out | 0.8 / 1.6 / 2.5 | 33 each; gap 0 | 0 |
| 3 | 5° out | 0.8 / 1.6 / 2.5 | 33 each; gap 0 / 0 / 33 | 0 |
| 4 | 10° out | 0.8 / 1.6 / 2.5 | 33 each; gap 0 / 33 / 33 | 0 |
| 5 | 15°, 19° out | 0.8 / 1.6 / 2.5 | 33 each, joined and gap | 0 |
| 6 | 2°, 10° in (the stroke on the inner side) | any | 0 | 0 |
| 7 | 25° (a corner) | any | 33 each, 1 to 5 samples | as main: the user's choice, a corner is no straight run |
| 8 | 5° to 19° out, 0.2 m gap, the second piece 0.1 or 0.3 m to the side (towards the stroke) | 0.8 / 1.6 / 2.5 | 33 each (review) | 0 |
| 9 | 5° to 19° out, joined, the second piece 0.2 m to the side | 0.8 / 1.6 / 2.5 | | 0 |
| 10 | 5° to 19° out, the second piece starting 0.2 or 0.3 m back over the first (also 0.2 m to the side) | 0.8 / 1.6 / 2.5 | 33 each at 15° and 19°, 2.5 m (review) | 0 |
| 11 | The stroke 30° off both pieces, or 0.3 m from the outline, at any of these joints | | | not marked by the joint |

At the question level, with the stroke 0.8 m out, main kept the outside without asking at 1 to 5 of 33 cut points for each kink from 0° to 19° joined, and at 3 of 33 for 15° and 19° with a gap (1.6 m out: up to 2, joined); after, every kink under 20° is asked about at all 33, joined or with a gap. The 25° corner is asked about as on main.

**Checks** (6000 maps each, against #446): pieces with gaps at the joints, short end pieces on 30% and 80% of walls, every wall in 2.5 m pieces: the questions, maps and closings are the same on every map, in pieces and drawn whole. Two new checks draw joints the others don't: each cut's next piece set 0.05 to 0.25 m to one side, and also starting 0.05 to 0.15 m back over the last piece. The question changes on 13 and 2 of those maps; on each, every newly marked sample has the outline's nearest point at a joint's piece end, 0.5 to 2.9 m away, the stroke 3° to 13° off the pieces (traced on 4). The kink cases above, rows 1 to 10, at all 33 cut points: no sample left as drawing and none kept without a question under 20°. The 4 samples are unchanged; the bots' recorded games are re-recorded for the new code and every game is the same.

## A wall end on the gap at a joint is joined (#452)

**Decision (confirmed by the user 2026-12-01).** A wall's end within a wall's thickness (0.4 m) of the gap at another wall's joint is joined, as it is when that wall is drawn whole: the gap is that wall too, as the closings (#217, #427) already read it. The same test as for a piece: the end sits on the gap's line between the two piece ends, and an end of the same straight wall lying behind it doesn't count; the joint's own two ends never count (they are its pieces). A gap of a rounding error is no gap. Fixed in `_wall_ends` (`app/rules/map_area.py`), so everything that reads `joined` gets it: the map area's closings, `border.py`'s closings and `_overshoots`; `border.py` is not changed. Before, such an end (about 0.36 to 0.4 m off a wall with a gap over 0.3 m) read as free in pieces and got a closing of 0.35 to 0.4 m to the foot in the gap, which sealed the same ground (the known limit in #427). Tests in `backend/tests/test_map_area_joint_end.py`.

**Cases.** A 20 m wall cut at its middle with a gap; a 5 m stem whose end sits along the wall from the gap's middle and off across it. Drawn whole, the end is joined when it is 0.4 m or less off the wall.

| # | Gap | End (along, off) | Main: pieces | After | Drawn whole |
|---|---|---|---|---|---|
| 1 | 0.04 m | middle, 0.35 to 0.39 | joined | joined | joined |
| 2 | 0.2 / 0.3 m | middle, 0.39 | free, closed 0.39 m to the foot in the gap | joined | joined |
| 3 | 0.34 m | middle, 0.37 / 0.39 | free | joined | joined |
| 4 | 0.39 m | middle, 0.35 to 0.39; 0.1 m along, 0.39 | free | joined | joined |
| 5 | 0.2 to 0.34 m | 0.1 m along, 0.35 to 0.39 | joined (within 0.4 m of a piece end) | joined | joined |
| 6 | 0.34 m | middle, 0.39; stem at 45°, 135°, 160°; wall at 37°; stem on the other side | free | joined | joined |
| 7 | any | 0.41 off | free | free | free |
| 8 | any | exactly 0.4 off | free | free | free: 10.4 − 10.0 is 0.4000000000000004 (the same comparison as for walls; a tolerance would change maps drawn whole) |
| 9 | 0.41 m | middle, 0.35 to 0.39 | free | free | joined: over a wall's thickness the pieces are two strokes (#427) |
| 10 | SLANTED, the right wall 1 to 2.5 m past the bottom corner ending 0.37 or 0.39 m from a stroke drawn again under the slant, a 0.34 m gap in that stroke at the end's foot | | 4 closings, the same questions, loss and open edges as drawn whole | 3 closings, as drawn whole | 3 |

**Checks** (6000 maps each, against #447): pieces with gaps at the joints, short end pieces on 30% and 80% of walls, every wall in 2.5 m pieces, and #447's pieces set to the side and overlapping: the questions, maps and closings are the same on every map, in pieces and drawn whole (no random map has an end on a joint gap). The 4 samples are unchanged; the bots' recorded games are re-recorded for the new code and every game is the same.

## Answers that clash (#253)

Some regions are reached only through two other asked regions. When both are answered "outside", the first is cut off whatever its own answer, so "part of the map" doesn't hold. Before, it went without a word.

**Rule.**
1. After the last outside answer, code checks each region not answered "outside" (answered "part of the map", or skipped: both keep the ground by #182 rule 4). If some of its walked-to ground is no longer reached on the map, the answers clash.
2. The clashing answers are the "outside" answers that each, changed alone to "part of the map", keep the region. When none alone does: the fewest "outside" answers that, changed together, keep it; when several sets of that size do, every answer in any of them. An "outside" answer that has nothing to do with the region is never among them.
3. The read stage then asks once more (kind `outside_clash`), the first clash first: the region tinted, the clashing regions outlined with their m². Sizes round half up, as the app rounds; when two would read the same they get a tenth of a m², and when still the same a place word (on the left, at the top). The outlines carry the same text as the buttons. The user picks one change: the region is outside after all, or keep one of the clashing regions on the map ("Keep all of that" when only several together keep it). Skip keeps the answers as they are, so that region goes; the text says so. Then it checks again, until nothing clashes: a skipped region is not asked about again, the next one is.
4. Only answers change. The region questions (their number, tint, m² and stored points) stay as they were, so this is not #216's rejected variant C: no question depends on the answers, only this follow-up does. The drawing is never changed.
5. One "outside" answer never clashes: it never takes more than its question shows (#216).

Code: `find_clashes`, `clash_ask` and `settle_clashes` in `app/reader/outside.py`, `lost_ground` in `app/rules/map_area.py`, the loop in `_outside` (`app/agent/read_stage.py`); the form in `question-dialog.tsx`. Tests in `backend/tests/test_map_area.py` (the #216 fuzz seeds, now with 1619), `test_map_area_question.py` (also two region graphs where no one change keeps the region, the geometry patched: no fuzz layout has one, and drawn by hand the walls between such regions count as drawing in them, #177) and `test_read_stage.py` (the replay).

| # | Layout and answers | Expected | Main | Result |
|---|---|---|---|---|
| 1 | Seed 1619 (61.25, 51.25 and 48.25 m²): 51 and 48 "outside", 61 "part of the map" | the user is told 61 can't stay; options: 61 outside, keep the 51, keep the 48 | 61 goes without a word (643 cells) | as expected |
| 2 | The same, 61 skipped | the same, worded "You skipped it" | the same | as expected |
| 3 | Row 1, reply "Outside the map" | all three go: 643 cells | | 643 |
| 4 | Row 1, reply "Keep the 51 m²" | 51 and 61 stay: 180 cells go | | 180 |
| 5 | Row 1, reply "Keep the 48 m²" | 48 and 61 stay: 178 cells go | | 178 |
| 6 | Row 1, reply Skip | the answers stand: 643 go | | 643 |
| 7 | Seed 1619, any one "outside" answer, all three, or 61 with either other | no clash | | no clash |
| 8 | The #216 repro, every answer set | no clash: its shared pocket is shown with the biggest region | | no clash |
| 9 | Fuzz: every answer set on the 63 multi-question layouts of 4000, the others "part of the map" or skipped | a clash exactly where ground no answered question showed goes, naming the region it is in; never on one answer | seed 1619 loses unshown ground on 1 answer set | the same 1 answer set clashes, naming the 61 m² region; 0 mismatches |
| 10 | One question (the paper sample), or none | asked as before | | as before: the read-stage tests pass unchanged |

**Decisions (user, 2026-11-27).**
1. Skip on the follow-up keeps the answers as they are, so the region goes; the text says so.
2. A skipped region counts like "part of the map" for clashes: #182 says no answer keeps the ground.
3. "Keep all of that" changes only the "outside" answers that cut the region off (rule 2), never an unrelated one.

**Speed.** The check runs only with two or more "outside" answers: one `cut_off_ground` and one `map_area` per "outside" answer per clash; on seed 1619 44 ms with the clash, 25 ms without; nothing with one "outside" answer.

## An open gap stays open in the scene (#259)

**Decision (user).** A gap in the outline stays open, as drawn, so the scenery outside can be seen through it. Where the map area closes a gap (the closing line from a free wall end to the nearest wall, with ground off the map beside it: `open_gaps` in `app/rules/map_area.py`), the scene and the `.glb` get an invisible barrier: players see through it but can't walk through it. A real wall or fence there is only ever a proposal the user approves, never added on its own. Nothing is added to the drawing or the layout JSON, and the bots already stay inside the map area.

- **Where.** One barrier per closing that `open_gaps` returns, so it follows the user's "outside" answers: a gap with no answer is not closed and gets no barrier. Doors between rooms inside the outline are not closings with ground off the map beside them, so they get none.
- **Shape.** A box on the closing line, as long as the closing, as thick and as tall as a theme wall (`edge_barrier` in `app/scene/generators.py`; it is not a model tool). It is added after every drawn part, so no other part's material pick moves.
- **Name.** `barrier-colonly` (`barrier_001-colonly`, ...), Godot's collision-only suffix (see [scene.md](scene.md)): Godot keeps the collision and drops the mesh. Blender hides it from the preview render. It still sits in the `.glb`, so three.js and other tools would show it: the 3D viewer hides every `-colonly` node (`hideCollisionOnly` in `frontend/src/lib/scene-view.ts`) and still stops the walker at it.
- **Checked in Godot 4.7.2** (paper sample, industrial): `barrier-colonly` imports as a `StaticBody3D` named `barrier` with one `CollisionShape3D` (a trimesh) and no `MeshInstance3D`; the other 102 `-col` meshes became bodies as before.
- **Footprint test.** The scene footprint test skips collision-only parts: the barrier lies on the gap line, outside every drawn shape.
- **Fence (#260).** After the fix rounds the user may approve a low fence along a closing ([rule](fix-rounds.md#a-low-fence-across-an-opening-260)). It lies inside the closing line, so the map area and the barrier stay as they are.
- **Border (#414).** Every other open edge of the map (a gap over 4 m, a missing side, no outline) gets a barrier too, on the line of the low fence offered along the map area's box, fenced or not ([rule](fix-rounds.md#a-border-round-every-map-414)). The map area doesn't change.

## The box never pens a marker in (#417)

**Problem.** The map area starts from the box round the walls and markers, 0.2 m (half a wall) past the outermost points. A wall end that is the outermost point therefore touches the box's edge, and the edge shuts the ground round that end. On the digital sample without walls 4–10 (no outline), walls 5–7 form an L whose top end and right end are the box's top and right: spawn B stands in that corner, cut off from A and X, though on the sheet B walks round either end. (Rule written by the agent from the ticket; not yet confirmed by the user.)

**Rule.**

1. **Penned in.** Two markers are joined on the whole sheet (walls only) but not inside the box. Covers don't count, so the box is still a function of walls and markers, and the border (`open_edges`, which looks at the walls alone) sees the same box.
2. **The fix.** The penned ground is the smallest marker ground that lacks a join it has on the sheet. Of the box sides it runs against, the one side that frees it with the least ground added moves out, one walk cell (0.5 m) at a time, until it joins. A side that hasn't freed it 3 cells out never will alone: past the walls' cells the new strip is open ground. If no side frees it alone, those sides all move 3 cells out, and the sides its ground now runs against are read again (row 13). Repeat while a marker is still penned. Every side that moved then moves 2 m more (rule 9's narrowest passage), so the way round the wall end is not a slit between the wall and the map's edge. A side stops at the sheet's edge. Ties go left, top, right, bottom.
3. **Nothing else moves.** A box that pens no marker stays exactly as it was; the outline check, the outside question and the border fence's line (#414) all start from the grown box. Ground off the box that no marker needs stays off. Since #416 (below) the box first grows at fully open sides, and this check runs on the grown box. One side, not all it touches, so outside regions stay apart where they can (row 12).

| # | Layout | Penned? | What the box does |
|---|---|---|---|
| 1 | Digital sample without walls 4–10: the L of walls 5–7 reaches the box's top and right, B in the corner | yes: B, from A and X | the right adds less ground than the top: it moves 0.5 m (B joins round walls 4/7's end), then 2 m: 2.5 m in all |
| 2 | A wall from the box's top to its bottom between A and B (its two ends set the box's top and bottom) | yes: A, from B (A's side is a cell smaller) | the top (first of top and bottom, equal) moves until a way round the end opens, then 2 m |
| 3 | The samples as drawn, and #414's variants with a closed or partly missing outline (paper without walls 0–7, 0/1/7, 3–4, 5–7; digital without 4–5) | no | unchanged |
| 4 | A spawn in a closed room | no: not joined on the sheet either | unchanged; rule 10 reports a sealed area |
| 5 | A wall from one sheet edge to the other between the spawns | no: not joined on the sheet either | unchanged |
| 6 | X (not a spawn) in the corner of case 1 | yes | as case 1: any marker counts |
| 7 | Ground without a marker shut in a corner by the box | no | unchanged: nobody walks there |
| 8 | The box makes a route longer (a way round a wall end shut, another way open) | no: still joined | unchanged |
| 9 | Case 1 with a crate across the top way out and one from wall 7 out to x 58, past the box's right edge (56.8) | yes | as case 1: covers don't move the box, so the box edge pens B though on the sheet, crates counted, B walks round the crate's end. **Accepted limit** (decided in review; for the user to confirm with the rule): crates that reach past the box edge can still pen a marker; the walls-only box can't see them. In return the box, the border and the fix rounds' checks don't move when a cover moves |
| 10 | Case 1's L with its top end on the sheet's top edge | yes | the top can't move; the right moves out to the sheet's edge |
| 11 | A marker on the box's corner, on a cell line (B at (30, 25), the outermost point both ways) | yes: its own cell is on the map, the cells round it were not | the bottom moves 0.5 m, then 2 m |
| 12 | Paper sample, spawn B moved 18 m right to (64.7, 18.7), outside the outline's right wall | yes: the box shuts the strip it stands in; on the sheet it walks round wall 0's top end | only the top moves (2.5 m). Moving all three sides it touches joined the whole outside ring, so B stood on the ground called outside behind the 2.9 m gap: a fix round's move cap message became "stands on ground called outside" |
| 13 | A C opening right on a 60 × 40 m sheet: walls (30, 10)-(40, 10), (30, 10)-(30, 30), (30, 30)-(40, 30), B (35, 20) inside, A and X left of it. The arms set the box's top, bottom and right | yes: B's ground runs against the right only, and the right alone never frees it | the right moves 3 cells; B's ground then runs against the top and bottom past the arms' ends; the top frees it after 2 cells; both then 2 m more |

**Checks.** Random maps without an outline (`random_map` in the rules tests, 40 walls, markers at the sheet's sides), 2000: the box penned a marker on 4, now on none. The 6000 loose outlines of the pieces checks: no box changes (their markers are inside). Case 1 measured in [the eval log](../evals/changes.md); its rule changes are those #416 measured for growing that map 4 m (1, 4 and 7 now pass, 3 now fails at 3.8 s).

**Speed.** `box_line` is cached per walls and markers, and each side is tried at most 3 cells out, labelling only the box's own cells. Uncached, best of 5: 1–2 ms on the samples and rows 1 and 13; on a 250 × 250 m sheet with one wall and a small box (review's worst cases: (20, 10)-(20, 40) with B at (22, 25); (150, 50)-(150, 200) with B at (152, 120)) 1.9 and 1.4 ms; at the caps (150 walls) 12 ms with no pen and 21 ms with a marker penned in a corner. A first version walked each side out one cell at a time to the sheet's edge, labelling the whole sheet each step: 372 and 199 ms on the review's cases.

Code: `box_line` and `_Pen` in `app/rules/map_area.py` (used by `_box` and by the border's line); tests `test_the_box_*` in `backend/tests/test_map_area.py`, one per row (row 12: the move-cap tests in `test_fix_validate.py`).

**Since #416** the box grows first at fully open sides (next section). Of these rows only row 13 has one: A's left side is 20 m from the walls, so it grows 4.2 m and the edge gets a 111.1 m border card. Rows 1 and 12 are unchanged: walls run along every side a marker is near.

## The map grows at fully open sides (#416)

**Problem.** On a map with walls but no outline, the box runs through a spawn or right next to it. #414's border fence must keep 4 m from spawns and X, so it is refused there, and the invisible barrier stands against the spawn.

**Decision (user, 2026-12-01).** A side grows only when it is fully open: no wall runs along it. A first rule, confirmed in the issue, grew any side a marker faced over open ground. Its re-recorded paper fix run ($0.030994, 35 live requests, discarded) no longer met the goal: in round 1 Luna tried spawn A above the box (18.1, 10.1) and inside the paper sample's open top-left (14, 14), the map grew there, and rules 1 and 3 still failed after round 4. Growing only for markers inside the drawn box still grew at (14, 14) and gave the digital sample without walls 4–10 no border card at all, so it was dropped.

**Rule.**

1. **Fully open side.** No wall comes within 4.2 m inside the side (the keep-out plus half a fence; `GROW_M`, from `keep_out_m`): every wall end is at least that far in. A wall within a float's noise (1e-9 m) of 4.2 m still leaves it open. A side set by a wall, or with a wall near it, never grows, so an outline, closed or with gaps, never moves.
2. **How far.** A fully open side moves out until every spawn and X less than 4.2 m from it is 4.2 m from it. Nothing can stand between such a marker and the side, and the grown side is at least 4.2 m from every wall, more than rule 9's 2 m.
3. **The sheet.** If the fence's line (0.2 m inside the sheet's edge, as #414 puts it) stops a moving side short, nothing grows: no fence fits there anyway.
4. **Order.** Growing comes first; #417's pen check then runs on the grown box.
5. **The grown ground is map ground.** The map area, the rules, the bots, the outside question and the border's line and barrier all read the grown box.
6. **No walls.** Unchanged: the map is the whole sheet.

**Cases.** Measured on 2026-12-01 with the rules engine and the Openings cards (`fence_cards`, bots stubbed, as `test_border.py` does).

| # | Map | After |
|---|---|---|
| 1 | The 4 samples; the digital sample with A 2 m from the bottom wall | Unchanged |
| 2 | #414 cases 2–8 and 11 (case 8: the digital sample without walls 4–10, its 51.2 m card) | Unchanged: walls set or run near every side a marker is near |
| 3 | #417 row 13: a C opening right, A (10, 20) 20 m left of the walls | The left grows 10.0 → 5.8; no card → a **111.1 m card** |
| 4 | #417 row 12: paper, B at (64.7, 18.7), 2.4 m right of the outline | Unchanged: the outline's right wall is within 4.2 m |
| 5 | 100 × 12 m sheet, walls at x 30 and 70, A (8, 6), B (92, 6), X (50, 9) | Left and right grow 4.2 m (8 → 3.8, 92 → 96.2); the same 39.6 m card, the long edge still refused 1.8 m from B. On a 95 m wide sheet nothing grows |
| 6 | The recorded paper fix run's tries: A at (18.1, 10.1), and A (14, 14) with B (58, 38) | Unchanged (rule 1's limit 58.1 and 41.4 m, as on main); the recorded runs replay |
| 7 | 120 random maps with no outline (14 walls in the middle 50 × 30 m of an 80 × 60 m sheet) | The box grows on 13. Keep-out refusals 139 → 135, fence offered 6604 → 6801 m, cards 221 → 222, no rule 1 flips |
| 8 | 150 `random_map` maps (25 walls), markers moved in to (10, 30), (70, 30), (40, 30) | The box grows on 4. Refusals 54 → 50, fence offered 17864 → 18277 m, cards 365 → 369, no rule 1 flips |

**Choices not taken.** The first rule (any side a marker faces with no wall or closing in between, plus 2.4 m past the outermost wall) gave the digital sample without walls 4–10 one 157.4 m card and cut keep-out refusals on the 120 maps from 139 to 8, but it grew the paper map round Luna's tries and turned rule 1 from pass to fail on 4 of them. A 2.4 m band for "along the side" (rule 9's 2 m plus half a wall and half a fence) also replays the paper run; it grows 23 of the 120 maps (refusals 139 → 130, one rule 1 flip) and the bottom of the digital sample without walls 4–10, without a new card there. The user's own reading, the band the growth tests (4.2 m), was taken.

**Speed.** Growing is a min and max over the wall ends inside the cached `box_line`: well under a millisecond.

Code: `_grown` in `app/rules/map_area.py`, called from `_box_line` before the pen check. Tests: the growth tests in `backend/tests/test_map_area.py` (`test_a_fully_open_side_*` and the ones after it), row 3's card in `test_border.py`.

## Float noise at a cell edge (#428)

**Problem.** Map 4304 (#400) closes a gap to a foot at y 24.7 in pieces and 24.699999999999996 drawn whole. A wall is a capsule of radius 0.2 m; 24.7 − 0.2 lands on the 24.5 cell line, so the row above it was blocked for one foot and not the other (5 cells against 10): the band of rows came from the rounded 24.5, while the distance test on the row past it gave 0.1999999999999993 < 0.2. A last-bit difference should not add or take away a row of blocked cells.

**Rule.** A capsule (any wall, closing or shut gap on the 0.5 m or 0.1 m grid) blocks a cell when the segment comes nearer to the cell than its radius minus 1e-9 m (`EDGE_TOLERANCE_M` in `app/rules/grid.py`). So a wall that only touches a cell (distance equal to the radius, give or take float noise) never blocks it; real geometry is thinned by at most 1e-9 m, never fattened. Covers and the map's box follow the same idea (#443, below): what the exact case decides holds within 1e-9 m. (Rule chosen by the agent from the ticket; not yet confirmed by the user.)

| # | Distance from segment to cell | Before | After |
|---|---|---|---|
| 1 | exactly the radius (touches the cell's edge) | not blocked, or blocked when rounding gave a hair less | not blocked |
| 2 | radius − 4e-15 (map 4304's foot, either value) | blocked or not, by which side of the line the rounding fell and whether the band reached the row | not blocked |
| 3 | radius + 4e-15 | not blocked | not blocked |
| 4 | radius − 1e-6 | blocked | blocked |
| 5 | radius + 1e-6 | not blocked | not blocked |
| 6 | 0 (runs through the cell) | blocked | blocked |

Both ends of a capsule (end − radius on a lower cell line, end + radius on an upper one) and both axes follow the same rule, on both grids.

**Why thinning, not fattening.** Either direction is stable; they differ on walls whose band exactly touches a cell line, which main decided by rounding (common with coordinates rounded to 0.01 m, such as a wall at x 10.8, whose band ends on the 11.0 line). Measured on the 6000 loose outlines of the pieces checks, maps drawn whole against main: thinning changes the questions of 19 (9 gain a question, 10 grow a region by one to five cells; the wall that touched a cell line is one cell thinner there), fattening by the same 1e-9 m changes 68 and adds a gapped map that differs in pieces (34 → 35). With thinning the samples' rules results, map areas and recorded fix runs are unchanged; only the digital sample's walk grid loses 2 cells (1156 → 1154).

**Effect on the bots (found later, #477).** Those 2 freed cells move both teams' flank lanes by one cell, and the digital sample's spawn_a share drops 51.3% → 43.1% (seed 0, 1000 per side); recorded as the map's reading on today's bots, see [bots](bots.md#the-digital-sample-reads-43-not-51-2026-12-01-477-confirmed-by-the-user-2026-12-01).

**Checks** (6000 maps each): pieces against drawn whole, short end pieces on 30% and 80% of walls, exact and rounded end points: 0 differ before and after; pieces with gaps at the joints: 34 → 34 maps (#427). Code: `_mark_capsule` in `app/rules/grid.py`; tests `test_float_noise_at_a_cell_edge_*` in `backend/tests/test_rules_grid_capsule.py`.

### Covers (#443)

**Problem.** Covers had the same noise. A rectangle from (8, 5) to (x, 8) marked 36 cells at x = 11.0 and 10.999999999999998, but 42 at 11.000000000000002. A slanted edge through cell corners blocked cells it only touches at a corner, or not, by rounding: the digital sample's cover 0 (edge x + y = 50, from (39.9, 10.1) to (37.1, 12.9)) blocked 2 such cells.

**Rule.** A cover blocks a cell when it reaches more than 1e-9 m into it: the cell's centre is inside the cover, or an edge runs through the cell shrunk by 1e-9 m on every side (`_mark_polygon`). A cover that only touches a cell, along a side or at a corner, give or take float noise, never blocks it; covers are thinned by at most 1e-9 m at a cell line, never fattened, as walls are. A cover however thin still blocks the cell it lies in. (The wall rule measures the 1e-9 m inside the wall, this one inside the cell; they differ only on overlaps under about 2e-9 m.) Rule chosen by the agent; not yet confirmed by the user.

| # | Case (0.5 m grid; tests also run the 0.1 m grid, both axes, both sides) | Main | After |
|---|---|---|---|
| 1 | edge exactly on a cell line: (8, 5) to (11.0, 8) | 36 cells | 36 |
| 2 | that edge one ulp short / past (10.999999999999998 / 11.000000000000002) | 36 / 42 | 36 / 36 |
| 3 | 1e-12 short / past | 36 / 42 | 36 / 36 |
| 4 | 1e-9 short / past: the tolerance itself | 36 / 42 | float rounding decides (36 / 36 here); not tested |
| 5 | 1e-6 short / past | 36 / 42 | 36 / 42: it reaches into the next column |
| 6 | slanted edge x − y = 5 through cell corners: triangle (9.1, 4.1), (11.9, 6.9), (9.1, 6.9), moved 0, ±4e-15, ±1e-12 | 21 or 26 cells; on the 0.1 m grid 407 or 434 | 21; 406: the cells it overlaps |
| 7 | narrower than a cell: 0.3 m inside one cell; exactly one cell on its lines; that cell ±1e-12; 5e-10 m wide inside a cell | 1; 1; 3; 1 cells | 1; 1; 1; 1 |
| 8 | against a wall: wall at x 10.8 (its band ends on the 11.0 line), cover from 11.0 (±1 to 3 ulps) to 12.3 | wall column 21, cover columns 22–24 | the same under every nudge |

**Checks.** The samples' rules results, map areas and cut-off ground are unchanged; the digital sample's walk grid loses cover 0's 2 corner cells (1154 → 1152). 2000 random maps (`random_map` in the rules tests: 40 walls, 12 boxes at 0.01 m) and 2000 with the boxes snapped to 0.5 m: the 0.5 m grid, map areas and cut-off ground are unchanged. Rule 9 copies covers onto its 0.1 m grid shifted to a window, so corners on 0.1 m lines carry noise there: its count of narrow gaps changes on 8 of the 2000, and on 10 with rule 9's own fixes below (7 lose one, 3 gain one; all fail before and after; the same 10 with the markers inside). Exact: every cell where main and after differ on 500 of those maps, and every cell near 400 random slanted covers on 0.05 m coordinates on both grids (305 000 cells), checked against the overlap area in exact decimal maths: after matches it on all, main was wrong on 567. Code: `_mark_polygon` in `app/rules/grid.py`; tests in `backend/tests/test_rules_grid_cover.py`.

### The map's box (#443)

**Problem.** A cell is in the box when its centre is on or inside the box line plus the 0.2 m margin. A wall end at x 10.45 puts the box's left side on the centre 10.25: that column was in at 10.45 and 10.449999999999998 but out at 10.450000000000001 (30 cells on a 40 × 30 m sheet). Ends at .05, .45, .55 and .95 do this. The pen (`_Pen._labels`, #417) reads the box the same way.

**Rule.** A centre on the box's edge, give or take 1e-9 m, is in the box: the margin is 0.2 m + 1e-9 m in both `_box` and `_Pen`. This keeps main's answer for the exact case (`>=` and `<=`). Walls were thinned (#428); the box is widened, because thinning it would take a column off maps drawn on 0.05 m (measured below). Rule chosen by the agent; not yet confirmed by the user.

| # | Case | Main | After |
|---|---|---|---|
| 1 | a side plus the margin exactly on a centre (ends at x 10.45 or 10.95; a bottom at y 20.05 or 20.55) | in | in |
| 2 | the same end ±1 to 3 ulps | in or out, by rounding | in |
| 3 | 1e-6 past the centre | out | out |

**Why widening.** The exact case is in. Measured against main: widening changes nothing on the samples or on 4000 random maps (`random_map` with the markers inside, 2000 at 0.01 m and 2000 with walls at 0.05 m); narrowing by 1e-9 m instead takes a row or column off the box of 105 of the 2000 at 0.01 m and 443 of the 2000 at 0.05 m, changing rules results on 100 and 409. Code: `_BOX_MARGIN_M` in `app/rules/map_area.py`; tests in `backend/tests/test_map_area_box_noise.py`.

### Other places that turn floor positions into cells (#443)

**Rule**, the same reading everywhere: what the exact case decides holds within 1e-9 m. A point on a cell line is in the cell past it (as `floor` gives for the exact value); a window from or to a cell line takes in the same cells as for the exact value; a centre on a band's edge is in or out as the exact comparison says; cells as near as each other within 1e-9 m go to the first one, not to the rounding.

| Where | Verdict |
|---|---|
| `_mark_polygon` (covers); `_box` and `_Pen._labels` (the box) | fixed, above |
| `_mark_capsule` (walls, closings, shut gaps) | fixed in #428 |
| A point's cell: `Grid.cell_of`, `standing_points`; the free cell `nearest_walkable` picks for a buried marker, and its 1.5 m limit | fixed: a marker on a cell line moved by an ulp changed rules 1, 5, 7, 8 and 11 on random maps (rule 11 passed on one, failed on the other); a free cell 1.4999999999999996 m away was found and one ulp further (1.5000000000000007 m) was not |
| Rule 9: the walk test's window (`WalkTest`), the side's cell nearest a gap (`_nearest`) and the bands beside a gap in `_sides` | fixed: each changed rule 9's count or the walk test's window under ulps (tests in `test_rule9_edge_noise.py`) |
| Rule 9: the windows of `_sides`, `_walk` and `_round_adds` (`_cells`) | fixed, but no map found where it changes a result: their edge is labelled and walked to, so it can matter; `_cells` takes the same cells as `floor` / `ceil` except for an edge within 1e-9 m of a cell line (or where dividing by 0.1 m rounds, as 1.2 / 0.1 = 11.999999999999998), and there it takes the exact edge's cells. Unit test only |
| Rule 9: the windows of `_touching` and `_slots`, their bands, `Reach`'s steps along a gap | not changed: the windows are supersets (the band lies a cell inside); the bands and steps are the same kind as the box, but moving 2000 maps by ulps gave the same rule 9 with or without a tolerance there |
| `_window`, `_window_rows`, the capsule's band, `nearest_walkable`'s window, the `gaps` buckets | fine: each is a superset and every cell or item in it gets the exact test |
| Sheet size: `ceil(size / cell)` in `Grid.from_layout` and `_box_line` | fine: a sheet size, not a drawn position |
| `_at` in the joint code (wall samples' cells) | fine, measured: no change under ulps (below); not touched |
| A cell centre inside a cover (`point_in_polygon`): sight targets, the reader's closed outlines, the bots' arena | fine, measured for rules (below); the reader and the bots were not measured |
| Kill zones, the text map for the model, the reader's pictures | fine: statistics and pictures, not rules geometry |

**Measured** by moving every wall end, cover corner and marker of a map by 1 to 3 ulps (seeded) and comparing with the map as drawn: the 4 samples; 750 random maps (`random_map`), 750 with the markers inside (on cell lines), 750 with covers on 0.5 m and walls on 0.05 m. Walk grid, box, map area and cut-off ground: identical on all. Rules: identical on the samples; rule 9 still differs on 60, 61 and 110 of the 750, all from how it finds gaps, not from cells: two parallel faces are as near along a stretch and an ulp moves the gap's middle along it, or a width on 0.05 m rounds to 0.1 m either way. Sight rules 2, 3 and 5 differ on at most 10 maps, 1 random and the rest snapped (not traced; sight casts rays, it doesn't read cells). Both are follow-ups. Rule 9's gap finding was made stable in #449 ([rules](rules.md)): what rule 9 still reads differently under ulps comes from the barrier lines (`open_edges` in `border.py`, #496). Fixed in #496, below.

### The border's lines (#496)

**Problem.** `open_edges` and `barrier_lines` compare measured lengths with exact limits in eight places: a step along the line 0.2 m from a wall, a wall end as far from two sides of the box, two ends as far from the line (which closes first), a corner 0.05 m from a step, two equally long or 0.05 m apart readings of one hole, and, through `map_area.py`, a wall end 0.4 m from a wall (joined or free) and a gap of exactly 4 m. On drawings on 0.01 m or 0.05 m these ties are everywhere, so 1 to 3 ulps moved the barrier lines on 351, 749 and 453 of 750 maps (random, snapped, markers inside), mostly an edge's end by one 0.05 m step, and rule 9's count on 3, 12 and 5.

**Rule (confirmed by the user 2026-12-02).** A wall end or cover corner moved 1 to 3 ulps changes no result; the answer is the drawing's as drawn. `border.py` reads the layout with every coordinate rounded to 1e-9 m (`snapped` in `app/rules/snap.py`, shared so other rules can read the same way): a coordinate with up to 9 decimals rounds to itself and its nudges round back to it, so the border computes on exactly the drawn numbers. The fence cards read the same way (`openings`, `borders` and the cards built from them in `fences.py`): which gaps and edges there are, which a cover already closes, their lengths, holes and wording (widths, places, distances to the markers), are read on the rounded copy, and each card's fence stores the layout's own points (a wall end, or a corner of the fence's line, within 1e-6 m; a gap's foot on another wall's end is that end). The sheet size is rounded with the points, so a wall end on the sheet's edge stays on it. Only a copy is rounded, for reading; the stored layout, and anything written into it, never is. `map_area.py` is not changed: the border hands it the rounded layout. (Rounding chosen by the agent from the example cases; the rule is the user's.)

**Why rounding, not tolerances.** On a drawing the exact tie is already decided by rounding, one way or the other. A 1e-9 m tolerance at each comparison picks one side for every tie, so it moved drawn barrier lines by 0.05 m on 278, 741 and 346 of the 750 (the other side: 253, 741, 329), and left the two `map_area.py` comparisons alone (the 0.4 m joint is kept without a tolerance on purpose, above; the 4 m limit has no decision either way). Rounding keeps every drawn answer and fixes all eight.

**Limits.** A coordinate with more than 9 decimals moves under 5e-10 m in what these readers see, and a drawn one that lies within 5e-10 m of a tie can then read the other way than main: a free end at (36.00000000012345, 4.00000000034567), 2 m from the top line and the right one give or take 3e-10 m, rounds onto the exact corner tie and closes to the top, where main, reading it a hair nearer the right side, closed nothing. Accepted: such a drawing is a tie in all but the tenth decimal. On 1500 loose outlines (full-precision coordinates) 3 drawn maps' barrier points move under 1e-6 m (one closed gap is listed the other way round), rule 9 unchanged. One within about 1e-14 m of a rounding midpoint can still flip (none in 6750 nudged maps). A tie is still decided by rounding the drawn numbers, so the same shape can read two ways: a wall end exactly as far from the top and right sides closes to the top in one drawing and to nothing in another (r43; a tie rule is #520). The map area itself and the props' placement read the layout unrounded; rule 9 reads it rounded since #500 (below).

**Measured** (3 nudges per map, against main as drawn): barrier lines differ under nudges on 351, 749, 453 → 0, 0, 0 of 750 maps; rule 9's count 3, 12, 5 → 0, 2, 1 (s382, s723, i161: the lanes, #500), a marker alone 1, 8, 4 → 0, 0, 1 (i402, lines identical, not traced; the same on main); the cases row `bend-walked-corridor-1.0-50cm-into` reads differently under one nudge before and after, lines identical (not traced); the paper sample's lines moved under all 3 nudges → none; the fence cards (stub bots) of 8 tie maps (r43, r251, r469, s382, s469, s505, s620, i469) differed under a nudge on 7 → 0, and every card's label, place, holes and stored points on 186 nudged random maps (31 seeds per family, 2 nudges) on 137 → 0; drawn, the cards and their stored points are identical to main on 768 random maps (4108 cards) and, with stub bots, on those 8 and 300 more. As drawn: lines, rule 9 counts and markers unchanged on all 2250 maps, the 4 samples, the 281 rule 9 cases rows and the cap maps (city, open, dense, walls, band: 0, 4, 49, 207, 2, the same under nudges before and after). Tests in `backend/tests/test_border_noise.py` and `backend/tests/test_snap.py`.

### Rule 9 reads the rounded layout (#500)

**Problem.** After #449 and #496, rule 9 still read 1 to 3 ulps differently through its lanes. 4 of 6750 nudged maps changed the count (s382 twice, s723, i161), and many more changed a lane without changing the count. Six causes were traced, each an exact tie on the drawing that an ulp broke:
- an opening exactly 4.05 m wide beside a lane (`_carries_on`);
- a cover edge exactly 0.05 m into a strip (`_reach_in`; flat as drawn, tilted by 1e-15 when nudged);
- the floor behind a door ending exactly where the door's wall resumes, or 0.15 m off its line (`_past`);
- a cut that only touches a strip of no length;
- a wall of no length that gets a direction when nudged;
- walls ordered by raw coordinates (`merged_walls`), so a tie at x 0.5 reorders them and a strip takes its direction from the other side.

The last one changed the cases row `bend-walked-corridor-1.0-50cm-into` from 1 to 2 under two nudges.

**Rule.** Rule 9 reads `snapped(layout)` from its first line, through a new context when the rounded layout differs (`_as_drawn` in `rule_passage_width.py`). The walk grid, map area, barrier lines, gaps, walk test, strips, chains and lanes all come from the rounded copy, so every tie is decided on the drawn numbers. A tolerance per comparison was tried first. It also fixed the noise, but it moved drawn lanes on 3 maps (s670, s685, s111) where float rounding had already decided a tie. Rounding keeps every drawn answer; those three ties are #522. Rule 9 returns only positions it measures (passage markers, shown to 0.1 m after snapping to 1e-9 m), never the layout's own points, so nothing returned or stored is rounded. (Chosen by the main session from the example cases; the rule is the user's.)

**Limits.** A shape that reads two ways as drawn still does (#522). A cover filling a strip without an edge inside it doesn't cut the strip (#523). The near-tie limit above (a drawn point within 5e-10 m of a tie) applies to rule 9 too. Rebuilding the grid and map area costs a little when the drawing or its sheet size isn't on 1e-9 m (cap maps: band 7.4 → 7.7 s, crossing walls 0.9 → 1.1 s, under the lock); a drawing already on 1e-9 m reuses the shared context.

**Measured** (3 nudges per map, every wall end, cover corner and marker 1 to 3 ulps, never off the sheet; barrier lines found, not pinned). Draws whose lanes / count / markers differ from the map as drawn, on main (`df8424f`), after #496 alone, and after #500:

| Maps | Main | After #496 | After #500 |
|---|---|---|---|
| random, 750 | 29 / 6 / 7 | 8 / 0 / 0 | 0 / 0 / 0 |
| snapped, 750 | 164 / 23 / 41 | 54 / 3 / 3 | 0 / 0 / 0 |
| markers inside, 750 | 60 / 9 / 13 | 27 / 1 / 2 | 0 / 0 / 0 |
| rule 9 cases, 281 | 14 / 2 / 2 | 14 / 2 / 2 | 0 / 0 / 0 |
| samples, 4 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| cap maps (city, open, dense, walls, band) | 2 / 0 / 0 | 2 / 0 / 0 | 0 / 0 / 0 |
| loose outlines, 1500 | 0 / 0 / 0 | not run | 0 / 0 / 0 |

The two cases #496 left untraced are fixed: i402's marker (a lane) and `bend-walked-corridor-1.0-50cm-into` (walls ordered by tied coordinates). As drawn, against main, lanes, counts and markers are identical on all of these. That includes 158 cases rows, the cap maps and the loose outlines, whose coordinates the rounding moves. Tests in `backend/tests/test_rule9_lanes_noise.py`.

### A wall end as far from two sides of the line (#520)

**Proposed, waiting for the user's OK.** Nothing is built yet; the numbers come from a prototype on main.

**Problem.** A free wall end up to 4 m from the fence's line closes to the nearest side (`_Line.project` keeps a side only when it is strictly nearer). An end on a corner's diagonal is as far from two sides, so float rounding picks: r43's end (77.84, 3.89), on a wall from (79.5, 4.94) on the right line, is 1.6600000000000001 m from the top and 1.6599999999999966 m from the right. It closes to the right, which cuts nothing off, so the corner pocket stays open and rule 9 flags the 1.46 m gap into it (15 markers). The same shape snapped (s43) or hand-built (end (36, 4), wall from (38, 5)) is an exact tie, goes to the first side in the loop (top) and seals the pocket. The hand-built shape turned on its diagonal reads open, because the loop meets bottom before left. #496 made each drawing read the same under ulp nudges (on main too); this decides what the drawing itself means.

**Proposed rule.** A wall end as far from two sides (within 1 µm, as the joint ties in #324) closes to each of them. Each closing is then kept or dropped exactly as any closing is: kept only when it cuts off ground at the edge that nobody is asked about. So the side that seals wins, a side that cuts nothing off adds nothing, and when both seal, both close. No order of sides is used, so the shape reads the same turned or mirrored. The two closings are tried one after the other on the map as it then stands, the one whose foot has the smaller coordinates first (as two ends equally far are today). If the first already cuts off all the ground the second would, the second cuts nothing more off and is dropped: the ground cut off is the same either way, only which line stands there can depend on the order. On every drawn tie the four turnings agree.

**Rejected:**
- *Fixed order* (top and bottom before left and right, or the reverse): r43 reads 14, but r43 turned on its diagonal reads 15. Every order reads one of the two turnings open, as main already does with the hand-built corner.
- *The side that seals, one side when both do:* the same as the proposal except where both seal, which then needs an order again (loose299: the left or the bottom triangle).
- *The larger reached floor* (close nothing when a tied side cuts nothing off): never seals a corner like r43's. s43 goes 12 → 13 markers and the hand-built corner opens (its test pins it sealed today).

**Cases** (prototype on main; "sealed" means the corner pocket is cut off behind a closing, "open" means the fence runs round the corner and rule 9 flags the gap into the pocket; every row reads the same under 3 nudges of 1 to 3 ulps, before and after, from #496's rounding):

| Case | Drawing | Main | Proposed | Why |
|---|---|---|---|---|
| r43 | end (77.84, 3.89) of a wall from (79.5, 4.94) on the right line, 1.66 m from the top and the right | right side, open; rule 9 15, marker (77.8, 3.1) | top, sealed; 14 | only the top closing cuts ground off |
| r43 mirrored, turned on its diagonal, both | the same corner at top left, bottom left, top left turned | sealed, open, open | sealed, sealed, sealed | the same shape every way round |
| r43 end 1 cm left / right | (77.83, 3.89) top nearer / (77.85, 3.89) right nearer | sealed (14) / open (15) | the same (not ties) | the tie reads as its sealing neighbour |
| s43 | r43 snapped: end (77.85, 3.9), 1.65 m from both | top (exact tie), sealed; 12 | sealed; 12 | unchanged |
| corner (test) | 40 x 30 m U open at the top; end (36, 4) of a wall from (38, 5), 2 m from the top and right | top, sealed; 1 (the 0.6 m gap at (38, 5.5)) | the same | unchanged |
| corner mirrored; turned on its diagonal; both | the tie on top and left; bottom and left; left and top | sealed; open (loop order picks bottom), marker (3.0, 36.0); open, marker (3.0, 4.0) | sealed, sealed (marker (5.5, 38.0)), sealed (marker (5.5, 2.0)) | main reads two of the four turnings open |
| corner end 1 cm off | (35.99, 4) or (36, 3.99): top nearer; (36.01, 4) or (36, 4.01): right nearer | sealed; open | the same (not ties) | as r43 |
| just outside the tie width | (36.000002, 4), 2 µm nearer the right; (35.999998, 4), 2 µm nearer the top | open; sealed | the same | a tie is within 1 µm only |
| s408 | end (6.05, 55.7) of a wall standing on the bottom line, 3.45 m from the bottom and the left | bottom: its foot lies on its own wall, nothing closes, fence round the corner; 8 | left closing seals the 3.45 m corner square; 8; the edge ends at the wall end | the bottom side can't cut anything off |
| s430 | end (75.75, 6.8) of a wall from the right line, 3.75 m from the top and right | top (exact tie), sealed; 5 | the same | unchanged |
| loose299 | end (11.9, 45.55) of a stroke from the line's corner (9.56, 47.89), 2.34 m from the bottom and left | left (float), seals the left triangle; 3 | both triangles sealed (two closings); 3 | both sides cut ground off |
| the other drawn ties | r99, r331, r598, i99, i293, i331, i598, s99, s182, s293, s331, s342, s598, loose321, loose1475 | as drawn | the same | the side main picks is the only one that cuts ground off, or neither does |

**Drawn maps that change** (searched: the 14 committed layouts (samples, sketches, walkthrough and planted maps, spike layouts; the recorded runs hold no other layout), the 292 rule 9 cases rows, the 5 cap maps, 750 random maps in each of three families, 1500 loose outlines; exact ties (within 1 µm, the two feet apart) in 4 random, 9 snapped, 5 markers-inside and 3 loose maps, none in the samples, the cases table or the cap maps; the walls cap map's ends past a corner give one foot, so no choice. Near ties up to 5 cm, which no 1 µm rule touches: 13, 14, 12 and 18 maps):
- r43 and i43: rule 9 15 → 14 (the marker at (77.8, 3.1) goes); the open edge's fence card 47.8 m → 45.2 m.
- s408: rule 9 the same (8); the edge ends at the wall end, its card 45 m → 41.7 m.
- loose299: rule 9 the same (3); a second 2.3 m closing, so a second border card with the same words as the first.
- Pinned tests (border, map area, fence cards, scene barrier, rule 9 suites: 2292 on main): only `test_border_noise`'s r43 row, which pins the open reading, changes.
- Under the larger-reached-floor rule instead: s43 12 → 13, s430 and loose299 edges, and the corner test opens.
