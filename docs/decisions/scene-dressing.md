# Scene dressing: where props may stand

**Decision (draft, #350; waiting for the user's confirmation in the issue):** a prop is scenery. It never changes what the rules and bots measure, so it stands only where nobody walks, sees through or takes cover. Code decides (`scene/placement.py`, #353); the model only proposes.

**What this means:** the open floor inside the outline stays bare, even in corners off every route. Props dress the ground outside the map (behind the outline, beyond a bare edge, past the sheet) and the inside of small walled pockets nobody can enter. The one exception inside the outline: a prop under about 0.2 m wide can stand at the foot of a wall, in a cell the walk grid already counts as wall (rows W4 and W5). It changes nothing the rules or bots measure.

## The check

The check reads the final layout (after fix rounds and answers). A prop is its **footprint** (the outline of all its parts seen from above, layout metres) and its **top** (highest point above the floor). The checks run in this order; the first that fails is the reason:

| # | Reason | Refused when |
|---|---|---|
| 1 | `off_floor` | the footprint leaves the floor: the sheet plus the theme's 4 m floor margin on each side |
| 2 | `near_wall` | the footprint comes within 0.5 m of a wall's centre line, ends included (half the 0.4 m thickness plus 0.3 m) |
| 3 | `near_cover` | the footprint is inside a cover (low or full), or within 0.3 m of its outline |
| 4 | `near_gap` | the footprint comes within 0.3 m of an open gap |
| 5 | `walk_ground` | the footprint overlaps a walk cell (sharing area; touching a cell's side is fine) |
| 6 | `tall_near_gap` | the prop is tall and within 3 m of an open gap |
| 7 | `blocks_sight` | the prop is tall and a line of sight between two points of walk ground crosses its footprint |

- **Walk cell:** a 0.5 m cell of the bots' grid (`Arena.grid`) that spawn A or B can walk to. That grid is the walk grid less the ground off the map, plus the cells the bots open within 3 cells (about 1.5 m) of each spawn's and X's cell, through walls too, so it holds all the ground the rules walk on as well.
- **Open gap:** a closing ([map-area.md](map-area.md)) with ground off the map behind it: the line from a free wall end to the nearest wall, where the scene's invisible barrier stands (#259). Distances are measured to that line segment.
- **Tall:** top above 1.0 m, the low-cover height. The rules and bots let sight pass over 1 m cover, so a prop up to 1.0 m blocks no sightline.
- **Line of sight:** between two points of walk ground (walk cell centres, and the spawn and X points themselves), blocked only by walls and full cover (`Sight`), as the rules see it. Such a line reaches ground nobody walks wherever sight gets in but walking doesn't. Examples: a slit of up to 1 m between wall ends (the walk grid shuts it, sight does not), two gaps into the same outside region, or ground fenced by low cover. The check used for the rows below: take the walk cells visible from points on the footprint, and refuse when two of them see each other along a line that crosses the footprint.

**Why these numbers.** 0.3 m leaves a visible gap, so a prop never reads as part of a wall or cover (a crate against low cover looks like bigger cover). It is also more than the wall's top band (4 cm past the face), the bevels and the scene footprint test's 5 cm. 3 m keeps an open gap visibly open: through it a player sees at least 3 m of open ground, so it reads as the opening the user drew. Low props there are fine, because the view passes over them.

## Cases

Rows are tests for #353. Every prop is an axis-aligned square seen from above: centre (x, y), side, top, all in metres. Verdicts were checked against the real `Grid`, `map_area`, `Arena` and `Sight` with a throwaway script.

**Maps** (50 × 40 m sheet; spawn A (10, 20), spawn B (40, 10), X (25, 20)):

- **DOC.** The outline is `SLANTED` from `tests/test_map_area.py`: walls (5, 5)–(45, 5), (45, 5)–(45, 36), (45, 36)–(8, 33) and (6, 30.5)–(5, 5). It has one open gap, (6, 30.5)–(8, 33), 3.2 m wide. The ground under the slant is answered "outside" (point (6.25, 34.25)). It also holds:
  - *Pocket:* a walled square (20, 10)–(24, 14) that nobody walks into (9 m² of floor; a solid block to rule 10).
  - *Slit pocket:* a walled square (30, 10)–(34, 14) with a slit at y 11.55 to 12.45 (0.9 m between wall ends) in both side walls.
  - *Filled block:* a walled area (25, 24)–(35, 31), answered "solid block", so a full cover with the same outline fills it.
  - *Low cover* (30, 20)–(32, 21) and *full cover* (14, 24)–(18, 28).
- **BESIDE.** DOC with spawn A at (22, 14.9), 0.9 m below the pocket's wall.
- **WIDE.** DOC with the left wall running from (5.5, 28.5) to (5, 5) and no outside answer. This leaves a 5.1 m opening that is never closed, so the ground under the slant is walk ground. Its bottom edge (y 36.2, the map area's box) is a bare edge with no wall.

| # | Map | Prop: centre, side, top | Verdict | Reason | Why |
|---|---|---|---|---|---|
| W1 | DOC | (20, 30), 1.0, 0.8 | refused | `walk_ground` | open floor on the map |
| W2 | DOC | (7, 7), 1.0, 0.8 | refused | `walk_ground` | a corner off every route is still ground a player can walk to |
| W3 | DOC | (38, 20), 0.4, 4.0 | refused | `walk_ground` | a lamp post too: on walk ground, height doesn't matter |
| W4 | DOC | (5.91, 12.75), 0.15, 0.8 | allowed | | at the foot of the left wall, 0.53 m from its centre line, inside a cell the wall already blocks |
| W5 | DOC | (5.91, 12.75), 0.15, 2.0 | refused | `blocks_sight` | the same prop, tall: sightlines along the wall pass there |
| F1 | DOC | (45.6, 20), 0.6, 0.8 | refused | `near_wall` | behind the outline, 0.3 m from the wall's centre line (needs 0.5) |
| F2 | DOC | (46.1, 20), 0.6, 2.0 | allowed | | behind the outline, 0.8 m from the centre line; tall is fine, no sightline gets there |
| F3 | DOC | (31, 21.6), 1.0, 0.8 | refused | `near_cover` | 0.1 m from the low cover (checked before walk ground) |
| F4 | DOC | (16, 26), 1.0, 3.0 | refused | `near_cover` | on the full cover's roof |
| O1 | DOC | (12, 35.6), 0.6, 2.0 | allowed | | ground answered outside, 4.4 m from the gap, 1.9 m from the slanted wall |
| O2 | DOC | (20, 41), 1.0, 0.8 | allowed | | past the sheet's edge, on the floor margin |
| O3 | DOC | (20, 44.2), 1.0, 0.8 | refused | `off_floor` | sticks out past the floor, which ends at y 44 |
| E1 | WIDE | (12, 37.5), 1.0, 2.0 | allowed | | beyond a bare edge: off the map, touches no walk cell |
| E2 | WIDE | (12, 36.3), 1.0, 0.8 | refused | `walk_ground` | reaches into the last walk cells (y 35.5 to 36.0) |
| G1 | DOC | (6.06, 32.5), 0.6, 0.8 | allowed | | low, just outside the open gap (0.78 m from it) |
| G2 | DOC | (6.06, 32.5), 0.6, 2.0 | refused | `tall_near_gap` | the same prop, tall |
| G3 | DOC | (4.03, 34.12), 0.6, 2.0 | allowed | | tall, 3.4 m from the gap |
| G4 | DOC | (7, 31.75), 0.6, 0.8 | refused | `near_gap` | on the gap line, where the invisible barrier stands |
| S1 | DOC | (22, 12), 1.0, 2.0 | allowed | | inside the pocket: nobody walks in, no sightline crosses it |
| S2 | BESIDE | (22, 12), 1.0, 0.8 | refused | `walk_ground` | the bots open the cells within 3 cells of spawn A, through the pocket's wall, so they can walk in |
| S3 | DOC | (30, 27.5), 1.0, 0.8 | refused | `near_cover` | an area answered "solid block" is full cover |
| S4 | DOC | (32, 12), 1.0, 2.0 | refused | `blocks_sight` | in the slit pocket, on the sightline (28.25, 11.75)–(35.75, 12.25) through both slits |
| S5 | DOC | (32, 12), 1.0, 0.8 | allowed | | the same prop, low: sight passes over |
| S6 | DOC | (32.8, 13.1), 0.6, 2.0 | allowed | | tall, beside the slits' sightlines |
