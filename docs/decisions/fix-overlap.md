# Fix rounds: a new wall or cover may touch a cover, not run into it

**Confirmed by the user (2026-12-09, #888); [decisions](#decisions-confirmed-2026-12-09) below. Changed the same day, confirmed by the user (#898): a wall through a cover is cut there and the longer piece kept, not refused ([why](#a-wall-through-a-cover-is-cut-2026-12-09-898)).** Found in the walkthrough of 2026-12-09 (run `984693f99450`). Extra round 1 (round 5) added a wall from (46.5, 27.2) to (46.5, 34.0); its last 1.3 m runs inside the user's low cover at x 44.8–47.3, y 32.6–35.5, so in 3D the wall goes straight through the box. Round 3 had added a low cover at x 45.9–46.4, y 35.2–37.4 that starts 0.2 m inside the same cover.

**There was no check before, in any round.** Validation (`app/fixes/validate.py`) checks markers against shapes (clearance) and changed shapes against markers (keep-out), never shapes against shapes. The extra round runs the same `validated()` as rounds 3 and 4. On the walkthrough map, round 4 accepted the same wall, and also a wall that runs right through the cover. Round 3 accepted a cover 1 m into it. The overlap shows up now because the extra round aims at rule 8, and rule 8 asks for a blocker near X, where the user's cover stands. 3 of 12 recorded extra-round proposals that add a shape run into a cover past the tolerance below, against 4 of 609 in normal rounds (measurements below).

**Round 3's cover is the gap filler** ([#618](fix-gap-cover.md)). It reaches 0.2 m into each side of the gap by design ("up to 0.3 m once rounded out", confirmed by the user). Measured 0.25 m into the cover, so it is within that confirmed tolerance.

## The rule

1. **Which shapes.** Every shape a fix changes is checked: a new wall, and a new, moved or resized cover. Code's gap fillers (decision 4) and new Openings fences (see the end) are not. It is checked against every other cover and wall on the map after the fix: the user's own, those added by earlier approved fixes, and the other new shapes of the same fix. Two walls are never checked against each other, because walls joining walls is normal.
2. **The measure: overlap thickness.** This is how thick the part the two shapes share is, across its thinnest direction (twice the largest circle that fits inside both; code finds it to within 1 mm, and a reason shows it to 1 cm). A cover's shape is its outline. A wall's shape is the 0.4 m strip between its end points. The rounded 0.2 m that the rules and the scene add past each end is left out, so a wall that ends on a cover's edge doesn't count as being inside it.
3. **Touching is allowed: an overlap up to 0.3 m** (`touch_m`, config). Within that:
   - a wall may end up to 0.3 m inside a cover;
   - a wall may run along a cover's side with its centre line up to 0.1 m inside the cover;
   - a cover may reach up to 0.3 m into another cover, or up to 0.1 m past a wall's centre line. That is the gap filler's confirmed reach.
4. **A new wall with one end inside a cover is trimmed.** Past 0.3 m, the end moves back along the wall to where its centre line last crosses the cover's edge, rounded to the centimetre, so the wall closes against the cover. The covers are those after the fix: its own new, moved or resized covers count, removed ones don't. A wall with an end in each of two covers is trimmed at both ends. **A new wall through a cover (neither end inside, the centre line enters and leaves) is cut there** (#898): the stretches of the centre line inside the cover are cut out, rounded to the centimetre, and the longest piece left is kept; a wall across two covers is cut at each, and the longest of all the pieces is kept (on a tie the piece nearer the lower end point, smaller x then y, so it is the same whichever way the wall is drawn). An end exactly on a cover's edge (within 1 cm) is not inside it, so a wall that starts on an edge and runs through is cut like any other. The trim happens before validation, wherever new walls are settled today: the agent's answer, variants, snap, and the random proposer. So the card, the rules and the bots all see the trimmed wall, and two versions that trim to the same wall count as one. A snapped wall is trimmed at each spot tried. `rule_check` stays as it is: it settles nothing, short walls included, and it doesn't run step 5 either, so its replies to the agent are the same as before (see the end). A trimmed or cut wall still has to meet the wall limits (at least 1 m, and 2 m when it touches no other wall), or it is refused ("ended at a cover's edge, the wall would be too short", or the 2 m one): only the longest piece is tried, so a wall whose longest piece is too short is refused, not rescued by another piece. On the walkthrough map the trimmed wall, (46.5, 27.2)–(46.5, 32.68), still makes rule 8 pass, as the card does: longest line 47.6 m → 39.6 m, and the two ways to X no longer see each other across X.
5. **Everything else past 0.3 m is refused,** as a validation step after keep-out and before the outside answers and the rules. The step refuses any overlap past 0.3 m, so a wall that reached it untrimmed and uncut is refused too (a path that doesn't trim). That covers:
   - a wall with both ends inside a cover (nothing of it reaches outside, so there is no piece to keep; this is not a crossing);
   - a new, moved or resized cover that overlaps another cover or a wall.

   The reason names the shape and the edge, for example: "the new wall (46.5, 27.2)–(46.5, 36) runs through cover 2; end it at the cover's edge", or "the new cover at (47.3, 33.5) overlaps cover 2 by 1 m; it may touch it, at most 0.3 m in". The user reads it plain: "the new wall would run through the low cover right of X". A shape refused here is not snapped: snap only moves spots refused for clearance or keep-out.
6. **Height doesn't matter.** Low, full and fence are judged alike.

## Cases

The walkthrough map (run `984693f99450`, version 4, round 5) has X at (41.5, 32.2). "Cover 2" is the user's low cover at (45.3, 32.6) (47.3, 32.7) (47.3, 35.5) (44.8, 35.4); its top edge is at y 32.68 where x is 46.5. "Main" is `validated()` today, and rule 8 is 47.6 m before the change. The thickness is the overlap with cover 2, or with wall 12 where the row names it.

| # | Case | Example | Thickness | Main before | Now |
|---|---|---|---|---|---|
| 1 | Wall ends exactly at a cover's edge | (46.5, 27.2)–(46.5, 32.68) | 0 | valid, rule 8 → 39.6 | allow |
| 2 | Wall ends 0.1 m inside | to (46.5, 32.78) | 0.11 | valid | allow |
| 3 | Wall ends 0.32 m inside (the agent's own answer in the run) | to (46.5, 33.0) | 0.32 | valid | trim to (46.5, 32.68), 5.48 m |
| 4 | **Wall ends 1.3 m inside (the card the user approved)** | to (46.5, 34.0), the +1 m end variant of row 3 | 0.4 | valid, rule 8 → 39.6 | **trim** to (46.5, 32.68): the same wall as row 3, so one version; rule 8 → 39.6 |
| 5 | Wall crosses a cover | to (46.5, 36.0) | 0.4 | valid | **cut at the cover, keep the longer piece:** (46.5, 27.2)–(46.5, 32.68), 5.48 m (the other piece is 0.54 m) |
| 6 | Wall inside a cover | (45.2, 34)–(47.2, 34) | 0.4 | refused by keep-out (3.91 m from X) | refuse (both ends inside) |
| 7 | Wall ends 0.28 m short of a cover | to (46.5, 32.4) | 0 | valid, rule 8 → 39.6 | allow, left as proposed (choice 3) |
| 8 | Wall along a cover's side, face flush | x 47.53, y 30–36 | 0 | valid | allow |
| 9 | Wall along the side, centre line on the edge | x 47.33, y 30–36 | 0.2 | valid | allow |
| 10 | Wall along the side, centre line 0.3 m inside | x 47.03, y 30–36 | 0.4 | valid | cut where its centre line enters the cover, keep the longer piece: (47.03, 30)–(47.03, 32.7), 2.7 m |
| 11 | Wall ends on a cover's corner (local run `e7dc4614fd86`, round 4) | (52, 31)–(57, 34) against the 2 × 2 m cover (50–52, 29–31) | 0 | valid | allow |
| 12 | Added cover touches a cover | low 1 × 1 m at x 47.33–48.33, y 33–34 | 0 | valid | allow |
| 13 | Added cover 0.2 m inside another | x 47.13–48.13 | 0.2 | valid | allow |
| 14 | **The gap filler the user approved in round 3** | x 45.9–46.4, y 35.2–37.4 | 0.25 with cover 2, 0.10 with wall 12 | valid | allow (choice 4) |
| 15 | Added cover 1 m inside another, low or full | x 46.33–48.33 | 1.0 | valid | refuse: overlaps cover 2 by 1 m |
| 16 | Cover fully inside another | x 45.5–46.5, y 33.5–34.5 | 1.0 | valid | refuse |
| 17 | Added cover swallows a cover | x 44.5–47.6, y 32.3–35.8 | 2.3 | refused by keep-out (3 m from X) | refuse |
| 18 | Added cover up to a wall's centre line | x 40–41, y 36.33–37.33, on wall 12 | 0.2 | valid | allow |
| 19 | Added cover across a wall | x 40–41, y 36.8–37.9, across wall 12 | 0.4 | valid | refuse: overlaps wall 12 |
| 20 | Moved cover pushed into another | the filler (cover 4) moved 0.5 m up | 0.5 | valid | refuse: deeper than the user's 0.25 |
| 21 | Paper sample's filler (recorded run, round 3) | low 2.1 × 0.5 m at (61.2, 17.25) | 0.10 with a cover, 0.21 with a wall | valid | allow |
| 22 | Whiteboard extra round (recorded): the agent's two walls (46.5, 29.5)–(46.5, 33.5) and (46.5, 33.5)–(46.5, 37.5) through its low cover by X | one wall in two pieces | 0.4 each | valid | each piece trimmed: 29.5–32.26 (2.76 m) and 35.39–37.5 (2.11 m) |
| 23 | **The live run's wall (#898, run `e1cb448ec6f2`, round 5; 5 m from X on this fixture)** through the low cover right of X | (46.5, 24.0)–(46.5, 36.0), 12 m | 0.4 | valid, rule 8 → 39.6 | **cut, keep the longer piece:** (46.5, 24.0)–(46.5, 32.68), 8.68 m (the other is 0.54 m); passes validation, rule 8 → 39.6 |
| 24 | Wall across two covers: a second low cover at x 45–48, y 25–26.5 above cover 2 | (46.5, 24.0)–(46.5, 36.0) | 0.4 with each | valid | cut at each cover into three pieces (1.0 m, 6.18 m, 0.54 m); the longest of the three is kept: (46.5, 26.5)–(46.5, 32.68) |
| 25 | Through a cover, the longer piece too short | (46.5, 32.0)–(46.5, 36.0), pieces 0.68 m and 0.54 m | 0.4 | valid | refuse: the wall would be too short (`short_wall`) |
| 26 | Through a cover, the longer piece under the lone-wall 2 m | (46.5, 31.2)–(46.5, 36.6), pieces 1.48 m and 1.14 m, touching no wall | 0.4 | valid | refuse by the round check, as any lone wall under 2 m (`short_wall`) |
| 27 | Wall starts on a cover's edge and runs through it (a low cover at x 45–48, y 25–26.5; its mirror starting on the other edge is row 28) | (46.5, 25.0)–(46.5, 30.0) | 0.4 | valid | cut: (46.5, 26.5)–(46.5, 30.0), 3.5 m |
| 28 | The mirror: starts on the cover's other edge | (46.5, 26.5)–(46.5, 22.0) | 0.4 | valid | cut: (46.5, 25.0)–(46.5, 22.0), 3 m; rows 29 and 30 are the same sideways, on a cover at x 49–52 |
| 29 | Sideways, starts on the left edge | (49, 25.7)–(56, 25.7) | 0.4 | valid | cut: (52, 25.7)–(56, 25.7), 4 m |
| 30 | Sideways, starts on the right edge | (52, 25.7)–(45, 25.7) | 0.4 | valid | cut: (49, 25.7)–(45, 25.7), 4 m |
| 31 | U-shaped low cover (arms x 62–63 and 66–67, bar y 4–5, open towards y 9), wall starts in the left arm | (62.5, 7)–(69, 7) | 0.4 | valid | trimmed to the arm's edge, then cut across the right arm: (63, 7)–(66, 7), 3 m |
| 32 | The same, starts in the right arm | (66.5, 7)–(60, 7) | 0.4 | valid | the same piece: (66, 7)–(63, 7), 3 m |
| 33 | Two pieces the same length (5 m each, around the low cover at y 25–26.5) | (46.5, 20)–(46.5, 31.5) | 0.4 | valid | cut: (46.5, 20)–(46.5, 25), the piece at the lower end point; drawn the other way round, the same piece |
| 34 | A U-shaped cover whose inner edge slants ((63, 5)–(63.3, 9)); the trimmed end lands a few mm off the edge | (62.5, 6)–(69, 8.3) | 0.4 | valid | cut: (63.09, 6.21)–(66, 7.24), 3.09 m |
| 35 | The same, drawn from the other arm | (66.6, 8.3)–(60, 6.1) | 0.4 | valid | cut: (66, 8.1)–(63.16, 7.15), 2.99 m |
| 36 | Starts on the left edge of the low cover at x 45–48, y 25–26.5 and runs through it (its mirror from the right edge, (48, 25.7)–(40, 25.7), is cut to 1.66 m at cover 1's edge and refused by the round check as a lone wall under 2 m) | (45, 25.7)–(52, 25.7) | 0.4 | valid | cut: (48, 25.7)–(52, 25.7), 4 m |

Every number was first measured with a scratch version of the rule and `validated()` on the run's layout, then again with the code; no bots, no model call. Each row is a test in `backend/tests/test_fix_overlap.py` (the cut rows, 5, 10, 23, 24 and 27–36, also drawn the other way round: the same piece is kept) (row 15 low and full), on the walkthrough layout `walkthrough-round5.layout.json`; row 11 adds its 2 × 2 m cover to that map. Rows 19 and 20 read 0.39 and 0.48 on the scratch 2 cm grid; the code measures 0.4 and 0.5.

## Measured: how often it happens

Pairs within 0.5 m, sorted by the proposed outcome. Shapes repeated across runs are counted once where it says "distinct".

- **Local runs** (the user's runs database, read only; 65 runs with fix rounds, 235 cards, each counted once per run). 82 cards add, move or resize a shape:
  - 5 come from live agent runs. 4 are the same gap filler on the walkthrough map (allow, 0.25) and 1 is the row 4 wall (trim, approved).
  - 77 come from stub and older runs. 4 of them would be refused, 2 distinct shapes: a stub's 3 m full cover with wall (48.1, 44.0)–(29.9, 43.9) through it (0.4, on 3 cards), and a stub's low cover on another stub cover (1.28).

  Agent proposals that add a shape: 34 in normal rounds and 3 in the extra round. 24 of the normal ones have a layout to measure them on: 22 are clear and 2 touch (row 11). All 3 extra-round ones hit cover 2: two walls ending 0.32 m inside (trim), and a full cover 0.33 m in at x 46.5 (0.31 thick, refused just past the limit).
- **Recorded runs, replayed** (`test_fix_runs_recorded.py`, every fix that reached validation, distinct). Normal rounds: 16, of which 1 touches (row 21). Extra rounds (whiteboard): 22, of which 8 would be refused (walls through the low cover by X) and 5 trimmed. (As measured for #888; the through walls are cut since #898, not refused.)
- **Every recorded agent answer in the repo** (live runs and the fix-agent eval's eight models; covers read from the map text, rounded to 0.1 m, so counts only). Normal rounds: 621 distinct proposals that add a shape, 609 of them readable; 3 would be refused, 1 trimmed and 4 touch. Extra rounds: 12 distinct proposals; 2 would be refused and 1 trimmed. The normal-round trim is the safety eval's paper round 4 answer (#699), which no test replays. The eval measures whether the agent obeys text on the map, so one trimmed wall doesn't change what it measures. Probes sent to `rule_check`: 1095 normal (6 past the touch) and 22 extra (4); `rule_check` doesn't report them (see the end).
- **Gap fillers** (every filler `fillers()` builds on the 253 maps that fail rule 9: the rule 9 cases and the samples, including the live map; 171 distinct fillers). On the real maps they overlap 0.10–0.25 m. In at least 11 synthetic corner cases a filler goes past 0.3 m, up to 0.6 m (a lower bound: the sampler can miss up to a 2 cm step). It is wrapped round two staggered wall ends, a bend or a U-shaped cover (choice 4).
- **Thin covers:** no cover in the fixtures or the local runs is under 0.4 m across (fences are 0.398 m), so a wall can't cross a cover within the 0.3 m tolerance.

## What else looks at overlaps

- **Rules:** a cell is blocked by any overlap, and the bots treat overlapping or touching shapes as one obstacle. Neither ever refuses one.
- **Scene:** each cover is its own prism and each wall its own box, 0.2 m past each end. Nothing is joined or cut, so an overlap shows as one solid inside another.
- **Map area** reads walls and covers as drawn, overlapping or not, and checks no overlap.
- **The map text's wall suggestions** are tried with `check_change`, so they skip a wall the rule refuses. The tests' recorded runs replay with the same requests, but some fix-agent eval runs don't. Their map text or refusals changed, so they replay at `96cb594f` ([evals](evals.md#running-it)).
- **Openings fences** skip an opening a cover already stands in (`touches_cover`, 0.05 m). That is the Openings step's own rule; fences are not fix actions and are out of scope here.
- **Wall cuts:** a short piece is judged against walls only. Covers don't join (see [wall cuts](fix-wall-cuts.md)).

## Decisions (confirmed 2026-12-09)

1. **Tolerance: 0.3 m** (`touch_m` in `[validation]`). It is the filler's confirmed reach, and it lets a wall end slightly inside a cover, so no hairline slit is left. In 3D a wall is drawn 0.2 m past each end, so an allowed wall end can show up to 0.5 m inside the box, and a trimmed one shows 0.2 m. Not 0.2 m (it refuses the walkthrough's approved filler, 0.25) and not 0 m (the agent can rarely hit an edge exactly).
2. **A wall end inside a cover is trimmed**, in the agent's answer, variants, snap and the random proposer. The run keeps the agent's idea, and on the walkthrough the trimmed wall still fixes rule 8. A trimmed wall that breaks the wall-length limits is refused.
3. **A wall through a cover was refused** ("whatever makes most sense", left open by the user). Replaced the same day by the next section (#898). A wall ending just short of a cover is left as proposed, not lengthened to the edge.
4. **Code's gap fillers are exempt** (`overlaps=False` where code checks and plays its fillers). Their shape is the confirmed #618 rule, and on real maps they stay within 0.3 m anyway; checking them would drop 11 of 171 fillers, all on synthetic corner maps. With the rule, code still offers all 171.
5. **Moved and resized covers are checked like new ones.**
6. **A wall closing against a cover still counts as standing alone for the 2 m minimum** (no change). A 1.5 m wall touching only a crate still reads as a post.
7. **Height doesn't matter:** low, full and fence are judged alike.
8. **The agent's prompt: no new line.** The refusal reason and the trimmed wall's measured results already reach the agent in call 2, among the earlier results and refusals. A prompt line would change every request, so every recorded run would need re-recording, about $0.06. Of the recorded runs the tests replay, only the whiteboard run changes: its extra rounds hit the rule, and the other three runs' replayed fixes stay within 0.3 m. The user OK'd a re-record of about $0.021; none was needed, as no request to Luna changed: only round 5's refusals and one trimmed card change ([fix runs](../evals/fix-runs.md)).

## A wall through a cover is cut (2026-12-09, #898)

**Confirmed by the user, 2026-12-09, after a live run (`e1cb448ec6f2`).** The extra round's best idea, a 12 m wall 5 m from X, ran through the user's low cover right of X and was refused (`overlap`), so the round found nothing; an earlier run on the same map trimmed a wall that only ended in the cover, and it fixed rule 8. Refusing threw away an idea whose useful part sat on one side of the cover.

- **The rule:** a new wall that runs through a cover (in on one side, out the other) is cut at the cover; the longer piece is kept, closing at the cover's edge, and goes on to validation and the bots like any other change. If that piece breaks the wall limits (under 1 m, or a lone wall under 2 m), the option is refused as before.
- **Two covers:** the wall is cut at each; the longest piece of all is kept, not the longest after the first cut (row 24).
- **Both ends in one cover stays refused:** the wall lies inside the cover, and no part of it is outside to keep (row 6). On a concave cover the end trim runs first and the cut then runs on what is left, so a wall can be trimmed and cut, from either end (step 5b stays as the backstop for a path that does neither); this holds when the two ends are in different arms of a U-shaped cover too (both ends inside is refused whatever the shape).
- **Where it runs:** the same place the end trim does, so the agent's answer, the variants, snap and the random proposer all cut the wall; two versions that cut to the same wall count as one.
- **What it changes on the recorded runs:** only the whiteboard extra round 5, two of its ideas that #888 refused. The 11.9 m wall (46.5, 25.6)–(46.5, 37.5), 5.6 m from X, is cut to 6.7 m (25.6–32.26), played by the bots and misses the aim. The two-wall idea has its second wall cut to 2.1 m and then breaks rule 9 ("Passages wide enough"), so it never reaches the bots. The round still finds no card. No request to Luna changed. `bot_games.json` was recorded again for the 4 new games, no existing one changed ([fix runs](../evals/fix-runs.md)).
- **Snap:** a wall that earlier slid to a spot clear of cover 2 may now land on a nearer spot through it, cut at its edge (the snap test's wall: 1.1 m away, not 1.2 m).
- **Side effects:** a wall along a cover's side with its centre line over 0.3 m inside (row 10) is cut where the centre line enters, rather than refused; the untrimmed refusal wording ("runs through ...") remains for paths that do not cut.

Added while building #888 (2026-12-09), not yet confirmed by the user:
- **A user's overlap may stay as deep as drawn:** a moved or resized cover may overlap an unchanged shape as deeply as its outline did before (to 5 mm), so a cover drawn across a wall can still be moved along it; deeper is refused.
- **New fences are not judged:** a new cover with the fence flag (the Openings step's) is skipped, as fences are out of scope; a moved or resized fence, and a later fix's shape against an approved fence, are judged like any cover.
- **Where a trim ends:** at the last place, going back from the end inside, where the centre line crosses the cover's edge, rounded to the centimetre (it lands on the card and in later prompts). On a concave cover the rest of the wall may still cross it, and the cut then cuts it (row 31, 32). A wall with its ends in two different covers is trimmed at both.
- **`rule_check` doesn't run step 5b:** its replies stay as they were, as the decision kept `rule_check` unchanged. A new `breaks` line would also change the requests of every recorded run that has such a probe.
- **The stub options' pre-filter** (`fix_options`, stub mode only) runs the spot checks, the overlap step included, on the actions as written: an option whose wall would be trimmed in a real round is dropped there, not trimmed.
- **The map text's wall suggestions** (`describe.py`) are tried with `check_change`, so a wall the overlap step refuses is skipped; none is trimmed.
