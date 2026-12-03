# Fix cards: the line each change is about

**Decided (2026-12-03, #549; the simplest reading of "as the rule 8 sight line is drawn today").** A fix card draws, on its **Now** map, the line of each rule the option fixes: dashed, in the suggestion colour, with a dot at each end, and a caption under the map. The After map draws none, as for rule 8 before. Nothing is drawn for a rule the option does not fix.

## The lines

The backend sends them on the question (`lanes`), made from the current map and its stored check. The frontend only draws; it works out no geometry.

| Rule | `location` of the failing check (unchanged) | Line on Now | Caption |
|---|---|---|---|
| 2 Spawns can't see each other | `[A, B]` | A straight line A to B | The dashed line is where the spawns see each other. |
| 5 X not visible from a spawn | `[X, A]`, `[X, B]` or `[X, A, B]`: X, then each spawn that sees it | One straight line from each seeing spawn to X (two when both see it) | The dashed line is where a spawn sees X. |
| 8 No extreme sightlines | `[start, end]` of the longest line | That line (as before) | The dashed line is the long sight line this fix blocks. |
| 11 Similar timing to X | `[A, B, X]` (points only) | The two walks, A to X and B to X: the shortest walks on the map's walk grid, the same grid rule 11 measures (`main_routes`), corners only | The dotted lines are the walks to X this fix evens out. |

No line when the rule passes now, when it could not be measured (`value` is null: a marker buried in a wall or cover, or rule 8's route problem), or for rule 11 when a spawn can't reach X (that walk only is left out). Two lines of one rule share one caption; a card that fixes two of these rules shows both captions.

`location` itself is not changed: rule results go into the proposer's prompt, and a change there would change recorded model calls and the rules' eval.

## Today's numbers

The question also carries `today`: the current playtest's `normal`, `swapped`, `spawn_a_win_rate` and `kills_near_x`, so the cards compare an option with the map as it is.

| Today's play | Rule 12 chip in "Still failing" |
|---|---|
| pooled spawn A share 0.69 | Bots: leans A, 69.0% |
| pooled spawn A share 0.30 | Bots: leans B, 70.0% (the leaning side's share) |
| pooled in band, team A wins 0.60 as laid out and 0.58 swapped | Bots: team A wins 60.0% (the share furthest from 50%, as in the escalation line) |
| no rate measured | Bots: not measured |

The green "Fixes 12" chip on a card keeps its name only. The Kills near X hover adds "Today: 31%." (or "Today: not measured.").

Old questions (paused before this) have neither field: the cards fall back to the rule 8 line from the run's check and show no today numbers.

## The change on the 3D model (#551)

Hovering a card, or moving focus into it, swaps the layout the ink model is built from for that card's `after`; leaving it (pointer out, focus out) shows the map as it is again. The hovered card wins over the focused one, and leaving it falls back to the focused card. While a card is shown the model has no kill zones (they were played on the map as it is) and a note says "After: <card name>". The swap happens outside the viewer: `RunView` holds the previewed card and `ThreePanel` passes its layout in, so the viewer only sees a new `layout`. A themed scene is not changed; during the fix rounds the ink model is the one shown.
