# Fix cards: the line each change is about

**Decided (2026-12-03, #549; the simplest reading of "as the rule 8 sight line is drawn today").** A fix card draws, on its **Now** map, the line of each of rules 2, 5, 8 and 11 that the option **clears**: the rule fails on the map as it is and passes on the option's After (rule 5 per spawn: a spawn that sees X now and not on After). Sight lines are dashed, walks dotted, in the suggestion colour, with a dot at each end that is not a marker, and a caption under the map. The After map draws none, as for rule 8 before.

Why "clears" and not the card's `fixes`: `fixes` lists only must rules and 12, and rules 8 and 11 are suggest rules, so a filter on `fixes` would never draw them (rule 8's line, filtered that way, never showed). So a card can show "Fixes 3" and still draw the walks to X when its move also evens them out. Rule 11 is the exception: a card that moves its timing gap also draws the walks (see "Walks when the timing moves", #891).

## The lines

The backend sends them on the question (`lanes`), made from the current map and its stored check. The frontend only draws; it works out no geometry.

| Rule | `location` of the failing check (unchanged) | Line on Now | Caption |
|---|---|---|---|
| 2 Spawns can't see each other | `[A, B]` | A straight line A to B | The dashed line is where the spawns see each other. |
| 5 X not visible from a spawn | `[X, A]`, `[X, B]` or `[X, A, B]`: X, then each spawn that sees it | One straight line from each seeing spawn to X, drawn on a card when that spawn no longer sees X on its After, even if the other still does (Now `[X, A, B]`, After `[X, B]`: A's line only) | The dashed line is where a spawn sees X. |
| 8 No extreme sightlines | `[start, end]` of the longest line | That line (as before) | The dashed line is the long sight line this fix blocks. |
| 11 Similar timing to X | `[A, B, X]` (points only) | The two walks, A to X and B to X: the shortest walks on the map's walk grid, the same grid rule 11 measures (`main_routes`), corners only | The dotted lines are the walks to X this fix evens out; "this fix changes" on a card that moves them without clearing the rule. |

No line when no card clears the rule (rule 11: or moves its percentage by 0.5 points), when the rule passes now, when it could not be measured (`value` is null: a marker buried in a wall or cover, or rule 8's route problem), or for rule 11 when a spawn can't reach X (that walk only is left out). Two lines of one rule share one caption; a card that clears two of these rules shows both captions.

`location` itself is not changed: rule results go into the proposer's prompt, and a change there would change recorded model calls and the rules' eval.

## Today's numbers

The question also carries `today`: the current playtest's `normal`, `swapped`, `spawn_a_win_rate` and `kills_near_x`, so the cards compare an option with the map as it is.

| Today's play | Rule 12 chip in "Still failing" |
|---|---|
| pooled spawn A share 0.69 | Bots: leans A, 69.0% |
| pooled spawn A share 0.30 | Bots: leans B, 70.0% (the leaning side's share) |
| pooled in band, team A wins 0.60 as laid out and 0.58 swapped | Bots: team A wins 60.0% (the share furthest from 50%, as in the escalation line) |
| in band, but with sides swapped no round was decided | Bots: not measured with sides swapped (or "as laid out") |
| no rate measured | Bots: not measured |

The green "Fixes 12" chip on a card keeps its name only. The Kills near X hover adds "Today: 31%." (or "Today: not measured.").

Old questions (paused before this) have neither field: the cards fall back to the rule 8 line from the run's check and show no today numbers.

## The change on the 3D model (#551)

Hovering a card, or moving focus into it, swaps the layout the ink model is built from for that card's `after`; leaving it (pointer out, focus out) shows the map as it is again. The hovered card wins over the focused one, and leaving it falls back to the focused card. While a card is shown the model has no kill zones or rule notes (they belong to the map as it is, not to the change) and a note says "After: <card name>". The swap happens outside the viewer: `RunView` holds the previewed card and `ThreePanel` passes its layout in, so the viewer only sees a new `layout`. A themed scene is not changed; during the fix rounds the ink model is the one shown.

### Barriers while a card is shown (#575)

The map-edge fences stay on the model, so the only difference is the change itself. A card's barriers are not guessed from Now's: a card can close a gap or move a wall, and then its edges differ. After a short pause on a card (0.12 s, so sweeping the pointer across the tray asks once), the browser asks `POST /check` with the card's `after` and draws the `barriers` of the answer: a rule check, no run and no cost. It keeps the answer per card layout, so pointing at a card again asks nothing. Until the answer is there, and if it fails, the model draws Now's barriers. Fence cards (gaps and open edges) come back with the same lines as Now: the barrier holds an open edge fenced or not. Code: `usePreviewBarriers` in `frontend/src/lib/use-preview-barriers.ts`.

## Removed pieces

**Decided (2026-12-04, #616; the user picked option A of three, and set the rule for what counts as removed the same day).** In the After view, and on the 3D model while a card is previewed or kept with Show on map, a removed piece is a red dashed outline (the destructive colour) with a faint red fill, empty inside, where it was. Nothing is drawn in the piece's own style, so it cannot read as new cover; the old grey ghost did, and a faded, crossed-out copy (option B) still looked like something there.

Red is by kind of change, with no shape subtraction: `remove_cover` draws the full outline of the removed cover (found by its index in the card's actions, also when it sits in the crook of another cover); `remove_wall`, `open_gap` and `shorten_wall` draw the removed span, as before. Moving, resizing (grow or shrink) and `set_cover_height` get no red and keep the magenta change outline. Added (solid magenta) and moved (magenta ring) are unchanged, and Now keeps the magenta outline. The 2D shapes are in `removed-shapes.tsx`, the 3D ones in `buildRemovedPieces`; both take their pieces from `removedPieces`.

## Walks on both maps, and what the card says (#886)

A card that clears rule 11 shows the walks to X on both its maps: Now draws the walks as they are, After draws the walks on the changed map (the backend adds them to `lanes` with `phase: "after"`, one per spawn, computed by the same route code as the rule). Each walk is labelled with its spawn, metres and seconds to X (`A 29.5 m, 5.9 s`); the numbers are the rule's own, so they match its explanation.

The walks and the sight lines are drawn under the markers, so no line crosses an A, B or X. A moved marker's old spot stays in After as a thin outline in the marker's shape with a small arrow to the new one, drawn over the marker because a spawn move is often smaller than the marker itself.

The card opens with one plain line from those numbers, no model: "B now reaches X about as fast as A: the walks were 1.9 s apart, now 0.2 s." (the spawn that was slower is named first). Cards that clear rule 11 have this line; a card that moves the timing without clearing it has its own wording (next section). The rule numbers stay below ("Fixes").

## Walks when the timing moves, and not only when it clears (#891)

**Decided (2026-12-09, confirmed by the user).** A card counts as moving the timing when rule 11's own percentage (the share by which the shorter walk is shorter than the slower one, to 0.1, as the rule's chip shows it) moves by at least 0.5 points between today's map and the card's After. A swap of the nearer spawn counts too (our call in review, not part of the user's confirmation). The backend runs rule 11 itself on both maps, so the number is never a second formula; it ignores nudges that leave the percentage where it was, also when both walks change by 0.1 s. Better or worse both count: a card that makes the timing worse shows its walks too, so the user sees the cost. A card whose percentage stays within 0.5 points gets no walks.

Such a card shows the walks on Now and After and an effect line, also when rule 11 still fails after it. Each walk carries `gap_pct` (rule 11's percentage on its map) and `limit_pct`; each After walk also carries `clears`, true when rule 11 passes on that card's map. A clearing card reads as before. The others say what happened to the walks in seconds and then give the rule's number:

| Card | Effect line |
|---|---|
| One walk changed | "B's walk is 0.8 s shorter; the walks now differ by 13.2% of the slower one (was 22.4%, limit 10.0%)." |
| Both walks changed | "A's walk is 0.5 s longer and B's is 0.5 s longer; the walks now differ by 56.5% of the slower one (was 61.3%, limit 10.0%)." |
| Percentage within 0.5 points | no walks, no line |
| Cleared | as above ("B now reaches X about as fast as A: ...") |

The Now caption says "walks to X this fix changes" for these cards, because the walks are not evened out. A question from before `clears` was sent counts as clearing, which is what it drew then; one without `gap_pct` falls back to the walks' seconds ("the walks are still 0.9 s apart").
