# Scene dressing: where props may stand

**Decision (#350; confirmed by the user 2026-11-29, floor margin kept at 4 m):** a prop is scenery. It never changes what the rules and bots measure, so it stands only where nobody walks, sees through or takes cover. Code decides (`scene/placement.py`, #353); the model only proposes.

**What this means:** the open floor inside the outline stays bare, even in corners off every route. Props dress the ground outside the map (behind the outline, beyond a bare edge, past the sheet) and the inside of walled pockets nobody can enter. Tall props also keep 3 m from every opening in the outline.

## The check

The check reads the final layout (after fix rounds and answers) and one prop tool call (`scene/props.py`):

- **Footprint:** a disc round the prop's centre (x, y) whose radius is the prop's reach (`reach_m`, #606): crate 0.71 × size + 0.1 m, barrel 2.1 × radius + 0.02 m, sandbag stack 0.5 × length + 0.5 m, lamp 1 m (height / 5 m over 5 m tall), rock 1.3 × radius. The reach is the farthest any of the prop's shapes can stand from its centre, for that size and any turn or seed, so the check needs no seed and holds for every rotation. A tool's largest reach (`PROP_REACH_M`) is crate 2.23 m, barrel 1.7 m, sandbag stack 3.5 m, lamp 1.6 m, rock 3.9 m. Before #606 the reach was one fixed number per tool (the value at the old largest size), whatever the size asked.
- **Top:** the prop's highest point, from its params. Crate: size (plain), size + 0.02 (banded), 1.7 × size (stacked). Barrel: height. Sandbag stack: layers × the theme's bag height (0.2 m industrial, 0.22 m desert; never tall). Lamp: height + 0.15 × k (post), height + 0.03 × k (arm), k = 1 up to 5 m and height / 5 over it (a taller lamp has a thicker pole and a bigger light); always tall. Rock: 0.88 × radius (boulder), 0.35 × radius (slab), 0.6 × radius (cluster).

The checks run in this order; the first that fails is the reason:

| # | Reason | Refused when |
|---|---|---|
| 1 | `off_floor` | the footprint leaves the floor: the sheet plus the theme's 4 m floor margin on each side |
| 2 | `near_wall` | the footprint comes within 0.3 m of a built wall |
| 3 | `near_cover` | the centre is inside a cover (low or full), or the footprint comes within 0.3 m of its outline |
| 4 | `near_gap` | the footprint comes within 0.3 m of an open gap |
| 5 | `walk_ground` | the footprint overlaps a walk cell (sharing area; touching a cell's side is fine) |
| 6 | `tall_near_opening` | the prop is tall and its footprint comes within 3 m of an opening |
| 7 | `blocks_sight` | the prop is tall and a line of sight between two points of walk ground crosses its footprint |

- **Built wall:** the box the scene builds for a wall: 0.24 m each side of the centre line (the 0.4 m wall plus the top band's overhang) and 0.2 m past each end. Distances are measured to that box, so wall ends get the full 0.3 m too.
- **Walk cell:** a 0.5 m cell of the bots' grid (`Arena.grid`) that spawn A, spawn B or X can walk to. That grid is the walk grid less the ground off the map, plus the cells the bots open within 3 cells (about 1.5 m) of each spawn's and X's cell, through walls too, so it holds all the ground the rules walk on as well.
- **Open gap:** a closing ([map-area.md](map-area.md)) with ground off the map behind it: the line from a free wall end to the nearest wall, where the scene's invisible barrier stands (#259). Distances are measured to that line segment.
- **Opening:** anywhere the map's edge has no wall. Either an open gap (measured to its line), or a bare edge: a walk cell with one of its 8 neighbours off the map and free on the walk grid (measured to that cell). Cells beyond the sheet count as off the map and free, so walk cells on the sheet's border are bare edges too. A bare edge is where an opening wider than the 4 m closing limit, or a map without an outline, ends at the map area's box or at the sheet. There, no tall prop fits on the 4 m floor margin: its reach plus 3 m is more than 4 m (row N2). Since #414 a tall prop also keeps 3 m from an open edge's fence line ([border](fix-rounds.md#a-border-round-every-map-414)), so an approved border fence doesn't let tall props crowd the edge.
- **Tall:** top above 1.0 m, the low-cover height. The rules and bots let sight pass over 1 m cover, so a prop up to 1.0 m blocks no sightline.
- **Line of sight:** between two points of walk ground (walk cell centres, and the spawn and X points themselves), blocked only by walls and full cover (`Sight`), as the rules see it. Such a line reaches ground nobody walks wherever sight gets in but walking doesn't. Examples: a slit of up to 1 m between wall ends (the walk grid shuts it, sight does not), two gaps into the same outside region, or ground fenced by low cover. The check used for the rows below: take the walk cells visible from points on the footprint, and refuse when two of them see each other along a line that crosses the footprint.

**Why these numbers.** 0.3 m leaves a visible gap, so a prop never reads as part of a wall or cover (a crate against low cover looks like bigger cover). It is also more than the bevels and the scene footprint test's 5 cm. 3 m keeps an opening visibly open: through it a player sees at least 3 m of open ground, so it reads as the edge the user drew, not a wall. Low props there are fine, because the view passes over them.

## In code (#353)

- `Placement(layout, theme)` builds the ground once per final layout (about a second, mostly `Arena`); `check(name, params)` returns a `Verdict`: `reason` (one of the seven codes, `None` when allowed) and a plain-English `text`. An unknown prop or out-of-range params raise, as `Generator.run` does; they are not an eighth reason. `check_placement` is the one-call form.
- Numbers come from their source: reach from `reach_m`, the floor margin and bag height from the theme, the built wall box from the theme's wall thickness and rail overhang (0.24 m each side, 0.2 m past each end).
- **Open gap, read in code:** the closings that border ground off the map, found the way the map area finds the gaps of a cut-off region (`map_area._gaps` over the off-map cells), each gap once. There is no barrier code to reuse, so this is the reading; a slit between two pieces of ground on the map is not an open gap (S4).
- **Edges:** a prop exactly at a limit (touching the floor's end, 0.3 m from a wall, a walk cell's side) is allowed; "within" means closer. A wall shorter than 5 cm gets no box, as the scene builds nothing for it. The theme is the one passed, else the layout's, else industrial.
- **Sight sampling:** the footprint is sampled at its centre and on rings 0.75 m apart out to its edge, each ring with points about 0.75 m apart (130 samples at the largest reach), with exact sight (no snapping; only the markers are snapped, as the rules stand them). The walk points those samples see are the candidates; a pair is refused only when the line between them passes within the reach of the centre and they see each other. No shapely: plain numpy.

## Luna dresses the scene (#354)

`dress(run_id, layout, theme)` in `scene/dressing.py` asks Luna (`prompts/scene_dressing.md`: the prompt loader allows only `[a-z0-9_]` in names, so an underscore, not a hyphen) for props. The prop tools are bound with strict schemas (`prop_tool_schemas()`); the layout generators (walls, cover, markers) never are, so the model cannot touch gameplay. The layout is only read.

- **Each tool call:** `PROPS[name].run(theme, args)` (the tool limits), then `Placement.check`, then no overlap with a prop kept earlier (reach discs; reason `overlaps_prop`, kept here because it depends on the other props). Allowed: kept. Refused: dropped and answered `refused (<reason>): <text> Not placed.`. Out-of-range params, an unknown tool or unreadable arguments: answered `error: ...`, nothing placed.
- **Turns:** up to 3 requests: the first places, the next ones answer the refusals. Refusals Luna can still act on are sent back to it; those in its last reply are dropped and listed in the result's `refused`, without another paid request. A reply without tool calls ends it, and so do a spent budget, a failed request or a model that cannot be set up (`stopped` says which). Numbers in `config/scene_dressing.toml`: 3 requests, 24 props, $0.02 per dressing, 12000 output tokens per request.
- **Free ground hint:** code samples the floor every 2 m with a small low barrel and lists the 12 largest rectangles of allowed centres in the request. The allowed ground is almost all outside the outline, and working that out from wall lines alone is spatial reasoning Luna is weak at.
- **Theme:** placements are checked for the shown theme (the layout's, else industrial). Both themes have the same floor margin and wall box and sandbags are never tall in either, so the props hold in both today; the scene stage builds them per theme.
- **Cost:** every request goes on the run's ledger with the tag `scene dressing`; `Dressing.cost_usd` is that tag's spend during the call.
- **Output:** `Dressing`: theme, kept `props` (`{name, params}`, params as the tool takes them), `refused` (`{name, params, reason}`; `bad_params`, `unknown_tool`, `too_many`, `bad_json` have no params), cost, requests, tool calls, `stopped` and Luna's closing words.
- **Recorded (2026-11-30, again 2026-12-04 for prompt v2, #606):** both samples, 2 requests each, 24 props kept and none refused; digital $0.0018, paper $0.0018 (v1: $0.0018 and $0.0024). Script: `tests/record_scene_dressing.py`; the refusal path is tested on fake answers.

## Props in the scene (#355)

- **Switch `SCENE_DRESSING`** (`Settings.scene_dressing`, `.env.example`): `off` (default) builds the scene without props and makes no model call; `luna` dresses it. Same reason as `FIX_ROUNDS`: a default run never spends by accident. Tests clear it.
- **Where:** the scene node in `graph.py` calls `dress_scene` (`scene_stage.py`) in a worker thread once per scene, for the shown theme, then `build_scene` gives the same placements to every theme, each built in that theme's look (`scene_spec(..., props=)`, after the layout's own shapes, so those are unchanged). Both themes have the same margin and wall box, so a placement allowed in one holds in the other. The dressing's spend is added to the run's `cost_usd`.
- **Failure means no props.** A dressing that stopped (spent budget, a failed request, a model that cannot be set up), crashed or kept nothing gives a scene without props, and the run goes on. A dressing that stopped after placing some props is dropped whole, not half-used. The reason is logged and is in `state["scene"]["dressing"]` (`{props, note}`) and in `GET /runs/{id}/scene` (`dressing`, null when off). Its `note` is separate from the scene's `note`, which is about the rules. Setup faults (an unrecorded replay, an unpriced model, a recording error) are not caught: they fail the stage, as in `dress`.
- **Solid props (#375).** A prop's body (crate, barrel, sandbags, rock, lamp pole) gets `-col` like walls and cover, so a player bumps into it in an engine; straps, bands and the lamp's base, arm and light stay look-only ([which parts](scene.md#solid-props-375)). They stand where nobody walks, so the bots' map is unchanged; the viewer's walker treats every mesh but the floor and markers as solid, so it already stopped at them.
- **A paid dressing is kept** (`scene_dressings` table in `runs.sqlite`, `agent/dressing_memo.py`, keyed by run and layout version), like the fix round's calls. A Blender failure or a cancel in the build fails or stalls the scene node, which runs again on a continue and reuses the kept answer, so it never pays twice and builds the same props; its cost counts in the state once, as no state was written before. An answer that cost nothing (a model that could not be set up, a refused request) is not kept and is asked again. A cancel during the dressing itself waits for it to end (up to 3 requests), as `dress` has no stop flag.
- **Per scene:** a saved edit builds the scene again and dresses it again (another one or two requests, about $0.002).

## Few props: a top-up in code (#594)

A prop call takes no negative coordinate, so the floor margin left of and above the sheet can't be dressed, and the model sometimes places only a handful (a walkthrough run had two, in one corner). When it placed some but fewer than `top_up.min_props` (12, `config/scene_dressing.toml`), code adds the rest (`scene/top_up.py`): the biggest of each tool (a 3 m stacked crate, a 6 m sandbag stack, an 8 m lamp, a 3 m boulder, a barrel pair of 0.8 m radius) and last a 1 m low crate, one kind after the other, on the allowed ground farthest from every prop so far, each through the same `Placement.check` (the tall-prop rules included, so a tall one only stands where it is allowed) and the same overlap rule as a model's call; a kind that fits nowhere is skipped. No model call, same result every time, and it never runs when the model placed none or dressing is off. Added props are part of the kept answer, so they are the same in every theme and a scene built again.

The small crate is there so a tight or near-opening spot, where no big prop is allowed, still gets filled.

## Bigger props (#606)

**Decision:** props are scenery for an 80 m map seen from far above, so they are drawn well past real size: a crate up to 3 m, a barrel up to 0.8 m radius and 2 m high, a sandbag stack up to 6 m, a lamp up to 8 m, a rock up to 3 m radius (before: 1.6 m, 0.45 and 1.2 m, 3 m, 5 m, 1.5 m). The lower limits stay, so a small prop is still allowed where a big one does not fit.

- **Reach follows the size** (see Footprint). One fixed reach per tool at the new maxima would have taken a 4 m pocket away from every prop and pushed even a 0.4 m crate 2.5 m from each wall. Clearances hold for every size: `tests/test_scene_props.py` builds each prop at its smallest, middle and largest size, every variant, turn and seed, and checks no shape passes the reach; `tests/test_scene_placement.py` builds the largest prop of each kind everywhere the check allows it and measures its real shapes against walls (0.3 m past the built box), covers, spawns and walk cells.
- **Lamps scale their details** above 5 m (pole, base, arm and light grow with height / 5), or an 8 m lamp would be a thread.
- **The prompt asks for it** (`scene_dressing` v2): the upper half of each size range for at least three props in four, and says plainly that the big crates, barrels and boulders are tall, so they keep 3 m from openings. The recorded answers took the top of every range (crates 2.7 to 3 m, lamps 6.5 to 8 m).
- **No size floor in code.** Raising the lower limits would make every small call an error and cost the model another request; clamping a call up would change what the model said. The prompt does the job and the check stays the guard. The top-up (code) always uses the biggest size.
- **Sandbags** stay 0.6 m high (three bags, never tall) and only get longer; making them taller would make them tall props.

## Cases

Rows are tests for #353. Each prop is a tool call: name, params, centre (x, y) in metres; its turn doesn't matter (the footprint is a disc). Verdicts were checked against the real `Grid`, `map_area`, `Arena` and `Sight` with a throwaway script; the distances in "Why" are from the footprint's centre.

**Maps** (50 × 40 m sheet; spawn A (10, 20), spawn B (40, 10), X (25, 20)):

- **DOC.** The outline is `SLANTED` from `tests/test_map_area.py`: walls (5, 5)–(45, 5), (45, 5)–(45, 36), (45, 36)–(8, 33) and (6, 30.5)–(5, 5). It has one open gap, (6, 30.5)–(8, 33), 3.2 m wide. The ground under the slant is answered "outside" (point (6.25, 34.25)). It also holds:
  - *Pocket:* a walled square (20, 10)–(24, 14) that nobody walks into (9 m² of floor; a solid block to rule 10).
  - *Slit pocket:* a walled square (30, 10)–(34, 14) with a slit at y 11.55 to 12.45 (0.9 m between wall ends) in both side walls.
  - *Filled block:* a walled area (25, 24)–(35, 31), answered "solid block", so a full cover with the same outline fills it.
  - *Low cover* (30, 20)–(32, 21) and *full cover* (14, 24)–(18, 28).
- **BESIDE.** DOC with spawn A at (22, 14.9), 0.9 m below the pocket's wall.
- **WIDE.** DOC with the left wall running from (5.5, 28.5) to (5, 5) and no outside answer. This leaves a 5.1 m opening that is never closed, so the ground under the slant is walk ground. Its bottom edge (y 36.2, the map area's box) is a bare edge with no wall; the walk cells there end at y 36.0.
- **NOOUT.** The same sheet and markers with no walls and no covers: the whole sheet is the map, and its border is a bare edge.

| # | Map | Prop (top) at centre | Verdict | Reason | Why |
|---|---|---|---|---|---|
| W1 | DOC | crate 1.0 plain (1.0) at (20, 30) | refused | `walk_ground` | open floor on the map |
| W2 | DOC | barrel r 0.45, h 0.9 (0.9) at (7.5, 7.5) | refused | `walk_ground` | a corner off every route is still walk ground |
| W3 | DOC | lamp post h 4 (4.15) at (38, 20) | refused | `walk_ground` | on walk ground, height doesn't matter |
| F1 | DOC | crate 1.0 plain, turned 45° (1.0) at (46.1, 20) | refused | `near_wall` | behind the outline, 1.1 m from the wall's centre line, 0.86 m from its box; needs 1.11 (reach 0.81 + 0.3) |
| F2 | DOC | lamp post h 3 (3.15) at (46.6, 20) | allowed | | behind the outline, 1.36 m from the wall's box (needs 1.3); no opening or sightline near |
| F3 | DOC | barrel r 0.45, h 0.9 (0.9) at (4.95, 31.59) | refused | `near_wall` | 1.51 m from the end point of the wall (6, 30.5)–(5, 5), but 1.2 m from its box's corner; needs 1.27 (reach 0.97) |
| F4 | DOC | crate 1.0 plain (1.0) at (32.8, 21) | refused | `near_cover` | 0.8 m from the low cover; needs 1.11 (checked before walk ground) |
| F5 | DOC | crate 1.0 plain (1.0) at (16, 26) | refused | `near_cover` | centre on the full cover's roof |
| O1 | DOC | lamp post h 3 (3.15) at (14, 37.5) | allowed | | ground off the map under the slant, 7.5 m from the gap |
| O2 | DOC | sandbag stack straight, 2.0 m, 3 layers (0.6) at (25, 38.5) | allowed | | ground off the map, 3.87 m from the slanted wall's box (needs 1.8) |
| O3 | DOC | crate 1.0 plain (1.0) at (20, 41.5) | allowed | | past the sheet, on the floor margin |
| O4 | DOC | crate 1.0 plain (1.0) at (20, 43.3) | refused | `off_floor` | reaches y 44.11; the floor ends at y 44 |
| E1 | WIDE | lamp post h 3 (3.15) at (12, 38.5) | refused | `tall_near_opening` | 2.5 m from the bare edge's walk cells; needs 4.0 (reach 1.0 + 3) |
| E2 | WIDE | lamp post h 3 (3.15) at (12, 40.5) | allowed | | 4.5 m from the bare edge |
| E3 | WIDE | crate 1.0 plain (1.0) at (12, 37.4) | allowed | | low, beyond the bare edge, 1.4 m from the last walk cells |
| E4 | WIDE | crate 1.0 plain (1.0) at (12, 36.7) | refused | `walk_ground` | 0.7 m from the last walk cells, inside its reach of 0.81 |
| N1 | NOOUT | lamp post h 3 (3.15) at (51.5, 20) | refused | `tall_near_opening` | 1.5 m past the sheet's edge, whose walk cells are a bare edge; needs 4.0 |
| N2 | NOOUT | lamp post h 3 (3.15) at (53.5, 20) | refused | `off_floor` | reaches x 54.5; the floor ends at x 54, so 4.0 m out never fits |
| N3 | NOOUT | crate 1.0 plain (1.0) at (52, 20) | allowed | | low, 2.0 m past the sheet's edge |
| G1 | DOC | barrel r 0.45, h 0.9 (0.9) at (5.28, 33.12) | allowed | | low, 2.2 m outside the open gap |
| G2 | DOC | lamp post h 3 (3.15) at (5.28, 33.12) | refused | `tall_near_opening` | the same spot, tall: 2.2 m from the gap |
| G3 | DOC | lamp post h 3 (3.15) at (2.86, 35.06) | allowed | | tall, 5.3 m from the gap and 4.45 m from its walk cells |
| G4 | DOC | barrel r 0.45, h 0.9 (0.9) at (6.22, 32.37) | refused | `near_gap` | 1.0 m from the gap line, where the invisible barrier stands; needs 1.27 (reach 0.97) |
| S1 | DOC | crate 1.0 stacked (1.7) at (22, 12) | allowed | | inside the pocket: nobody walks in, no sightline crosses it |
| S2 | BESIDE | crate 1.0 plain (1.0) at (22, 12) | refused | `walk_ground` | the bots open the cells within 3 cells of spawn A, through the pocket's wall, so they can walk in |
| S3 | DOC | crate 1.0 plain (1.0) at (30, 27.5) | refused | `near_cover` | an area answered "solid block" is full cover |
| S4 | DOC | crate 1.0 stacked (1.7) at (32, 12) | refused | `blocks_sight` | in the slit pocket, on the sightline (28.25, 11.75)–(35.75, 12.25) through both slits |
| S5 | DOC | crate 0.9 plain (0.9) at (32, 12) | allowed | | the same spot, low: sight passes over |
