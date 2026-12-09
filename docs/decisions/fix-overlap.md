# Fix rounds: a new wall or cover may touch a cover, not run into it

**Proposed (2026-12-09, #888), not yet confirmed by the user.** Found in the walkthrough of 2026-12-09 (run `984693f99450`). Extra round 1 (round 5) added a wall from (46.5, 27.2) to (46.5, 34.0); its last 1.3 m runs inside the user's low cover at x 44.8–47.3, y 32.6–35.5, so in 3D the wall goes straight through the box. Round 3 had added a low cover at x 45.9–46.4, y 35.2–37.4 that starts 0.2 m inside the same cover.

**No check today, in any round.** Validation (`app/fixes/validate.py`) checks markers against shapes (clearance) and changed shapes against markers (keep-out), never shapes against shapes. The extra round runs the same `validated()` as rounds 3 and 4. On the walkthrough map, round 4 accepts the same wall, and also a wall that runs right through the cover. Round 3 accepts a cover 1 m into it. The overlap shows up now because the extra round aims at rule 8, and rule 8 asks for a blocker near X, where the user's cover stands. 3 of 12 recorded extra-round answers run into a cover past the tolerance below, against 4 of 609 answers in normal rounds (measurements below).

**Round 3's cover is the gap filler** ([#618](fix-gap-cover.md)). It reaches 0.2 m into each side of the gap by design ("up to 0.3 m once rounded out", confirmed by the user). Measured 0.24 m into the cover, so it is within that confirmed tolerance.

## The rule

1. **Which shapes.** Every shape a fix changes is checked: a new wall, and a new, moved or resized cover. It is checked against every other cover and wall on the map after the fix: the user's own, those added by earlier approved fixes, and the other new shapes of the same fix. Two walls are never checked against each other, because walls joining walls is normal. Overlaps the user drew are never judged.
2. **The measure: overlap thickness.** This is how thick the part the two shapes share is, across its thinnest direction (twice the largest circle that fits inside both). A cover's shape is its outline. A wall's shape is the 0.4 m strip between its end points. The rounded 0.2 m that the rules and the scene add past each end is left out, so a wall that ends on a cover's edge doesn't count as being inside it.
3. **Touching is allowed: an overlap up to 0.3 m** (`touch_m`, config). Within that:
   - a wall may end up to 0.3 m inside a cover;
   - a wall may run along a cover's side with its centre line up to 0.1 m inside the cover;
   - a cover may reach up to 0.3 m into another cover, or up to 0.1 m past a wall's centre line. That is the gap filler's confirmed reach.
4. **A new wall with one end inside a cover is trimmed.** Past 0.3 m, the end moves back along the wall to where its centre line meets the cover's edge, so the wall closes against the cover. The trim happens before validation, wherever a new wall is read: the agent's answer, `rule_check`, variants, snap, and the random proposer. So the card, the rules and the bots all see the trimmed wall, and two versions that trim to the same wall count as one. A trimmed wall still has to meet the wall limits (at least 1 m, and 2 m when it touches no other wall), or it is refused. On the walkthrough map the trimmed wall, (46.5, 27.2)–(46.5, 32.68), still takes rule 8 from 47.6 m to 39.6 m, the same as the card.
5. **Everything else past 0.3 m is refused,** as a validation step after keep-out and before the outside answers and the rules. That covers:
   - a wall that crosses a cover (it enters and leaves);
   - a wall with both ends inside a cover;
   - a new, moved or resized cover that overlaps another cover or a wall.

   The reason names the shape and the edge, for example: "the new wall (46.5, 27.2)–(46.5, 36) runs through cover 2; end it at the cover's edge", or "the new cover at (47.3, 33.5) overlaps cover 2 by 1 m; it may touch it, at most 0.3 m in". A shape refused here is not snapped: snap only moves spots refused for clearance or keep-out.
6. **Height doesn't matter.** Low, full and fence are judged alike.

## Cases

The walkthrough map (run `984693f99450`, version 4, round 5) has X at (41.5, 32.2). "Cover 2" is the user's low cover at (45.3, 32.6) (47.3, 32.7) (47.3, 35.5) (44.8, 35.4); its top edge is at y 32.68 where x is 46.5. "Main" is `validated()` today, and rule 8 is 47.6 m before the change. The thickness is the overlap with cover 2, or with wall 12 where the row names it.

| # | Case | Example | Thickness | Main | Proposed |
|---|---|---|---|---|---|
| 1 | Wall ends exactly at a cover's edge | (46.5, 27.2)–(46.5, 32.68) | 0 | valid, rule 8 → 39.6 | allow |
| 2 | Wall ends 0.1 m inside | to (46.5, 32.78) | 0.09 | valid | allow |
| 3 | Wall ends 0.34 m inside (the agent's own answer in the run) | to (46.5, 33.0) | 0.32 | valid | trim to (46.5, 32.68), 5.48 m |
| 4 | **Wall ends 1.3 m inside (the card the user approved)** | to (46.5, 34.0), the +1 m end variant of row 3 | 0.4 | valid, rule 8 → 39.6 | **trim** to (46.5, 32.68): the same wall as row 3, so one version; rule 8 → 39.6 |
| 5 | Wall crosses a cover | to (46.5, 36.0) | 0.4 | valid | refuse: runs through cover 2 |
| 6 | Wall inside a cover | (45.2, 34)–(47.2, 34) | 0.4 | refused by keep-out (3.91 m from X) | refuse (both ends inside) |
| 7 | Wall ends 0.28 m short of a cover | to (46.5, 32.4) | 0 | valid, rule 8 → 39.6 | allow, left as proposed (choice 3) |
| 8 | Wall along a cover's side, face flush | x 47.53, y 30–36 | 0 | valid | allow |
| 9 | Wall along the side, centre line on the edge | x 47.33, y 30–36 | 0.2 | valid | allow |
| 10 | Wall along the side, centre line 0.3 m inside | x 47.03, y 30–36 | 0.4 | valid | refuse: runs through cover 2 |
| 11 | Wall ends on a cover's corner (local run `e7dc4614fd86`, round 4) | (52, 31)–(57, 34) against the 2 × 2 m cover (50–52, 29–31) | 0 | valid | allow |
| 12 | Added cover touches a cover | low 1 × 1 m at x 47.33–48.33, y 33–34 | 0 | valid | allow |
| 13 | Added cover 0.2 m inside another | x 47.13–48.13 | 0.2 | valid | allow |
| 14 | **The gap filler the user approved in round 3** | x 45.9–46.4, y 35.2–37.4 | 0.24 with cover 2, 0.08 with wall 12 | valid | allow (choice 4) |
| 15 | Added cover 1 m inside another, low or full | x 46.33–48.33 | 1.0 | valid | refuse: overlaps cover 2 by 1 m |
| 16 | Cover fully inside another | x 45.5–46.5, y 33.5–34.5 | 1.0 | valid | refuse |
| 17 | Added cover swallows a cover | x 44.5–47.6, y 32.3–35.8 | 2.3 | refused by keep-out (3 m from X) | refuse |
| 18 | Added cover up to a wall's centre line | x 40–41, y 36.33–37.33, on wall 12 | 0.19 | valid | allow |
| 19 | Added cover across a wall | x 40–41, y 36.8–37.9, across wall 12 | 0.39 | valid | refuse: overlaps wall 12 |
| 20 | Moved cover pushed into another | the filler (cover 4) moved 0.5 m up | 0.48 | valid | refuse |
| 21 | Paper sample's filler (recorded run, round 3) | low 2.1 × 0.5 m at (61.2, 17.25) | 0.10 with a cover, 0.20 with a wall | valid | allow |
| 22 | Whiteboard extra round (recorded): the agent's two walls (46.5, 29.5)–(46.5, 33.5) and (46.5, 33.5)–(46.5, 37.5) through its low cover by X | one wall in two pieces | 0.4 each | valid | each piece trimmed: 29.5–32.26 (2.76 m) and 35.39–37.5 (2.11 m) |

Every number was measured with a scratch version of the rule and `validated()` on the run's layout; no bots, no model call.

## Measured: how often it happens

Pairs within 0.5 m, sorted by the proposed outcome. Shapes repeated across runs are counted once where it says "distinct".

- **Local runs** (the user's runs database, read only; 65 runs with fix rounds, 235 distinct cards). 82 cards add, move or resize a shape. Of the 5 from live agent runs, 4 are the same gap filler on the walkthrough map (allow, 0.24) and 1 is the row 4 wall (trim, approved). The 77 stub and older runs give 3 refusals: a stub's 3 m full cover with wall (48.1, 44.0)–(29.9, 43.9) through it (0.4), and a stub's low cover on another stub cover (1.28). Agent proposals that add a shape: 34 in normal rounds (24 with a layout to measure them on: 22 clear, 2 touch, row 11) and 3 in the extra round. All 3 extra-round ones hit cover 2: two walls ending 0.34 m inside (trim) and a full cover 0.3 m in (allow, at the limit).
- **Recorded runs, replayed** (`test_fix_runs_recorded.py`, every fix that reached validation, distinct). Normal rounds: 16, of which 1 touches (row 21). Extra rounds (whiteboard): 22, of which 8 would be refused (walls through the low cover by X) and 5 trimmed.
- **Every recorded agent answer in the repo** (live runs and the fix-agent eval's eight models; covers read from the map text, rounded to 0.1 m, so counts only). Normal rounds: 621 answers, 609 readable; 3 would be refused, 1 trimmed and 4 touch. Extra rounds: 12 answers; 2 would be refused and 1 trimmed. Probes sent to `rule_check`: 1095 normal (6 refused) and 22 extra (4 refused).
- **Gap fillers** (every filler `fillers()` builds on the 253 maps that fail rule 9: the rule 9 cases and the samples, including the live map; 171 distinct fillers). On the real maps they overlap 0.10–0.24 m. In 11 synthetic corner cases a filler goes past 0.3 m, up to 0.6 m. It is wrapped round two staggered wall ends, a bend or a U-shaped cover (choice 4).
- **Thin covers:** no cover in the fixtures or the local runs is under 0.4 m across (fences are 0.398 m), so a wall can't cross a cover within the 0.3 m tolerance.

## What else looks at overlaps

- **Rules:** a cell is blocked by any overlap, and the bots treat overlapping or touching shapes as one obstacle. Neither ever refuses one.
- **Scene:** each cover is its own prism and each wall its own box, 0.2 m past each end. Nothing is joined or cut, so an overlap shows as one solid inside another.
- **Openings fences** skip an opening a cover already stands in (`touches_cover`, 0.05 m). That is the Openings step's own rule; fences are not fix actions and are out of scope here.
- **Wall cuts:** a short piece is judged against walls only. Covers don't join (see [wall cuts](fix-wall-cuts.md)).

## Open choices (recommendation first)

1. **Tolerance: 0.3 m** (recommended). It is the filler's confirmed reach, and it lets a wall end slightly inside a cover, so no hairline slit is left. Alternatives:
   - 0.2 m: refuses the walkthrough's approved filler (0.24) unless fillers are exempt.
   - 0 m: any overlap is refused; the agent can rarely hit an edge exactly.
2. **A wall end inside a cover: trim** (recommended). The run keeps the agent's idea, and on the walkthrough the trimmed wall still fixes rule 8. Alternative: refuse, which loses the walkthrough card.
3. **A wall crossing a cover: refuse** (recommended). Alternatives:
   - split it into two walls, each closing against the cover. The whiteboard agent already draws it that way, and those pieces get trimmed.
   - keep the longer piece.

   And a wall ending just short of a cover: **leave it as proposed** (recommended). The alternative is to extend it to the edge when it stops within 0.3 m, which removes a hairline slit in 3D.
4. **Code's gap fillers: exempt** (recommended). Their shape is the confirmed #618 rule, and on real maps they stay within 0.3 m anyway. Alternative: check them too, which drops 11 of 171 fillers, all on synthetic corner maps, and rule 9 waits for round 4 there.
5. **Moved and resized covers: checked like new ones** (recommended). Alternative: new shapes only, as the ticket names.
6. **A wall closing against a cover still counts as standing alone for the 2 m minimum** (recommended, no change). A 1.5 m wall touching only a crate still reads as a post.
7. **Height doesn't matter** (recommended). Alternative: allow a low cover deeper into a full one.
8. **The agent's prompt: no new line** (recommended). The trimmed wall and the refusal reason already reach the agent through `rule_check` and call 2's refused list. Only the whiteboard recorded run changes, because its extra rounds hit the rule; re-recording it costs about $0.021, its recorded spend, and needs the user's OK. A prompt line would change every request, and every recorded run would need re-recording, about $0.06.
