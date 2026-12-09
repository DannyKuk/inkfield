# Staged fix rounds with a change cost

**Decision (2026-11-25, the user's design):** fixes come in rounds, cheapest kind of change first: spawns → objective → obstacles (including shrinking or moving existing cover) → structure. The agent only escalates when the goal is still missed and says why. Every round ends with 1–3 bot-checked options the user approves or skips.

**Why**
- The drawing is the user's idea; the tool should change as little as possible. Spawn and objective positions are the usual tuning knobs of level designers; walls carry the idea.
- Spike: with the priority and a change cost, Luna fixed the user's paper map in 3 rounds by moving spawn B and X only. ([spike](../spikes/README.md#4-gpt-6-luna-as-the-designer))
- Rules alone are not enough: spawns in opposite corners with *exactly* equal walks still gave one team 82% of the wins (cover and sightlines decide), so the bots judge every option. ([spike](../spikes/README.md#6-spawns-in-opposite-corners))

## The rules (2026-11-26, confirmed by the user)

A **round** is a kind of change, not a model call. Numbers marked *config* live in a config file and may be tuned.

**Goal met** = the playtest is fair (team A wins 45–55% as laid out, with sides swapped and pooled) **and** every must rule passes.

### Round flow

1. After the playtest: goal met → scene. Otherwise the next round starts: 1 Spawns, 2 Objective, 3 Obstacles, 4 Structure. Each kind runs once; after round 4 the scene is built with a note on what still fails. When the goal is met but rule 8 still fails, the user is asked whether to run an extra round for it, at most two ([suggestion round](suggestion-round.md), #839).
2. In a round, Luna is called **up to 2 times**. Call 1: 3 proposals → validate → variants → bots → rank. If no option meets the goal, call 2 sees call 1's measured results and proposes 3 more. Options of both calls are ranked together.
3. The best 3 (best variant of each proposal, skipping a near-duplicate of a better one, [#589](#options-that-make-the-same-change-by-a-close-amount-are-one-card-589)) are re-tested on fresh seeds with sides swapped; the cards show the re-test numbers and are ranked again.
4. A card is shown only if it **improves** on the current map: fewer misses (failing must rules, plus one when the play is unfair and two when it is far from fair, see "Best option"), or as many and at least 3 points fairer. 1–3 cards, even one (decided 2026-11-27, #294); none → "No safe change found in this round" (skip only).
5. **Approve:** the layout changes, rules and playtest run again, next round if the goal is still missed. **Skip:** no change, next round. **Stop:** no more rounds, the scene is built from the current map.
6. Moving to the next round shows an escalation message: the failing rule ids and numbers, and what the next round may change.

Limits (*config*): budget $0.02 per round, 5 tool calls per Luna call, bots 1000 rounds per side per option. Bots take about 0.9 s per option on the paper sample (measured), so a round's bot work stays under 40 s (2 calls × 3 proposals × up to 5 versions, plus 3 re-tests).

Check tools (`backend/app/fixes/tools.py`, cap `[tools] max_calls` in `config/fix_rounds.toml`): one `FixTools` per Luna call, bound to the current layout and the round. Every call counts, errors too; past the cap a tool answers "no more tool calls for this answer". Bad input comes back as a short `error:` or `refused:` string. Rule check takes the actions as one JSON string, applies them to a copy and lists failing, fixed and broken rule ids with numbers and each failing rule's shortened explanation, so a broken proposal reads as broken; every error and explanation is cut to 300 characters (200 until rule 8 got its duel sentence, which is 219 on its own); its validation is the round check and `Layout` validation only, until the full validation replaces it. Walking distance uses the walk grid cut to the map area, like the rules.

### Actions

A proposal is 1–3 actions, all of the round's own kind. Points in metres; covers and walls are named by their index in the layout.

| Round | Action | Parameters | Change cost |
|---|---|---|---|
| 1 | `move_spawn` | `spawn` (a/b), `to` | 1 + d/4 |
| 2 | `move_objective` | `to` | 2 + d/4 |
| 3 | `add_cover` | `points` (or centre and size), `height` | 3 low, 4 full |
| 3 | `move_cover` | `index`, `by` | 3 + d/4 |
| 3 | `resize_cover` | `index`, `factor` 0.5–1.5 around its centre (shrink < 1) | 3 |
| 3 | `set_cover_height` | `index`, `height` | 3 |
| 4 | `add_wall` | `a`, `b` | 5 |
| 4 | `shorten_wall` | `index`, `end` (a/b), `by_m` | 5 |
| 4 | `open_gap` | `index`, `at_m` along the wall, `width_m` | 5 |
| 4 | `remove_cover` | `index` | 5 |
| 4 | `remove_wall` | `index` | 6 |

`d` is the straight-line distance moved, in metres (*config*: 1 point per 4 m). A proposal's cost is the sum of its actions. Moves of a spawn, X or cover are capped at **20% of the map's longest side** (16 m on an 80 m map, *config*). New cover sides 0.5–6 m, new walls 1–12 m (*config*).

Details of the typed actions (`backend/app/fixes/actions.py`, numbers in `config/fix_rounds.toml`): each action is an object with an `action` key (the name above); `to` and `by` are `[x, y]`; `add_cover` gives either `points` or `centre` and `size`, and its sides (the bounding box) and the resize `factor` are checked when the action is read. `resize_cover` scales around the centre of the cover's bounding box. Actions apply in order, and every `index` names a cover of the layout the proposal was made on (a cover added in the same proposal can't be named). Applying returns a new layout and refuses a result that fails `Layout` validation.

Wall actions (round 4; walls are straight segments from `a` to `b`): `open_gap`'s `at_m` is the centre of the gap, measured along the wall from its end `a`; the wall becomes two pieces in its place in the list. `shorten_wall` pulls the named end towards the other by `by_m`. A piece a shorten or gap leaves must be at least 0.5 m if it touches another wall, 2 m if it stands alone (*config*); a gap leaving one shorter piece becomes the shortening that takes it along, anything else is refused ([rule](fix-wall-cuts.md)). Indices always mean the layout the proposal was made on: a wall (`shorten_wall`, `open_gap`, `remove_wall`) or a cover removed with `remove_cover` can be named by only one action of a proposal (a second is refused), so removals and splits never shift the index of another action; round 3's actions on one cover can still be combined. New walls go at the end of the list and can't be named.

A new cover given as `points` has at most 8 corners (`max_points`, *config*): refused when the action is read, stated in Luna's prompt, and the map description shows every point of a proposal's cover up to the same limit. The layout itself has no upper limit; 8 was the describe cap before.

Added while building round 4 (2026-11-27), not yet confirmed by the user; tune in `config/fix_rounds.toml`: a gap is 1–6 m wide, and the one-action-per-wall-or-removed-cover rule above.

### Validation

Every proposal and variant, in this order; the first failure is the one-line reason shown to Luna and in logs:

1. **Round:** only the round's actions; every index exists.
2. **Bounds:** every point inside `size_m` (edges allowed); a moved spawn or X stands on the map: inside the drawn outline and not on ground the user called outside (decided 2026-11-27, below; the outline part is checked right after step 3); and no change makes an `outside` answer name ground its question didn't show ([#455, below](#outside-answers-stay-as-asked-455); checked after step 5).
3. **Move cap** as above. A moved or resized cover is measured from its own outline before the change, also when the card removes another cover; a removed or added cover has no move (#844).
4. **Marker clearance:** a moved spawn or X is at least 2 m from every wall face and cover edge. Only moved markers are checked; the user's own placement stays as drawn.
5. **Keep-out:** added, moved or resized cover and walls stay at least 4 m from every spawn and X (only the changed shapes are checked).
5b. **Touch, not overlap** (#888): a new wall or a new, moved or resized cover overlaps no cover, and a cover no wall, by more than 0.3 m of thickness ([rule](fix-overlap.md)).
6. **No regression,** using the rules engine: both spawns still walk to X, no must rule that passed before fails after, and no must rule that failed before gets worse ([below](#a-failing-rule-that-gets-worse)).

Added while building validation (2026-11-27), not yet confirmed by the user: how the steps read in code (`backend/app/fixes/validate.py`, numbers in `[validation]` of `config/fix_rounds.toml`). Steps 2–6 compare the layout before and after, so they work the same for every round's actions:
- **On the map** is decided by the map area, as in the "On the map" rule below.
- **Distances** go to a wall's face (centre line less half the 0.4 m thickness) and to a cover's edge; a point inside a wall or cover is 0 m and reads "stands on".
- **Moves** are the straight-line distance from the place before to the place after, so two moves of one marker are capped together, not one by one. A cover's move is the shift of its bounding-box centre (0 for a resize), also when it is moved and resized at once.
- **Changed covers** are those with a new outline: added, moved or resized, also shrunk. A new height alone is not checked.
- **Changed walls** are every wall that isn't one of the layout before unchanged: a new wall, the piece left by `shorten_wall` and both pieces left by `open_gap`, like a shrunk cover. A new wall's length (1–12 m) is checked when the action is read.
- **Names** in a reason are those of the layout the fix was made on: a piece is named by the wall it came from ("changed wall 9"), a new wall or cover by its place ("the new wall (44.3, 31)–(44.3, 34)", "the new cover at (44.3, 32.6)").
- **Walk to X** is required after the change, whatever before.
- **Snap** (#505): a proposal refused at step 4 or 5 may still be played at the nearest valid spot, within 3 m ([below](#a-refused-spot-snaps-to-the-nearest-valid-one-505)). Validation itself is unchanged.
- **Shapes against shapes** (#888, confirmed 2026-12-09): a new wall or cover may touch a cover, overlapping by up to 0.3 m (`touch_m`). A new wall's end further inside a cover is trimmed back to the cover's edge, and a wall through a cover is cut there keeping the longer piece (#898, confirmed 2026-12-09), before validation; any other overlap is refused at step 5b ([rule](fix-overlap.md)).

#### On the map

Decided 2026-11-27 by the main session for the user (who delegated it): a moved spawn or X must stand on ground the map area counts as the map, inside the drawn outline and not on ground answered "outside". Ground beyond the outline that nobody was asked about is not the user's map.

Added while building, decided by the main session for the user: how it reads in code. The test is the map area (`map_area`, [map-area.md](map-area.md)) of the layout before the move, at the cell under the new place. The map after the move can't be used: it always takes in a marker's own cell. Two checks, in this order:
- **Called outside**, before the move cap: a moved marker that joins an answered `outside` point to the map stands on that ground ("spawn A at (5.5, 30.0) stands on ground called outside the map").
- **Outside the drawn map**, right after the move cap, so a long move still gets the move-cap reason (case 2): the cell is not on the map before ("spawn B at (46.7, 8.0) is outside the drawn map").

| Case | Expected |
|---|---|
| Paper sample: B 10.7 m up to (46.7, 8.0), beyond the top wall | Refused: outside the drawn map (main: valid) |
| Paper sample: cases 1 and 7, inside the outline | Valid |
| Paper sample: spawn A onto the ground called outside, e.g. (5.5, 30) | Refused: called outside |
| Paper sample: B 18 m beyond the right wall (case 2) | Refused: move cap, which comes first |
| Slanted outline with a 3.2 m gap, closed by the map area: A to (5.5, 34), just past the closing line on ground a marker walks to through the gap | Called "outside": refused. Called "part of the map", or not answered: valid. The map area keeps unanswered ground, and the read stage asks before any fix round |
| The same outline with a 5 m gap, too wide to close: A to (5.5, 34) or (8, 35.5), under the slant | Valid: the map area doesn't close the gap, so that ground is the map and nobody is asked. Past the box round walls and markers, (4, 32): refused |
| One wall, no closed outline: X 2 m up to (30, 8), past the box round walls and markers | Refused: outside the drawn map. Without an outline the map is that box plus 0.2 m, as for the rules and bots, so the outermost spawn or X can't move outward |
| Limit: the same, spawn B (55, 20) moved along the box's right edge to (55, 25) | Refused, though B never left the box: the box takes a cell by its centre, and B's new cell is centred at 55.25, past 55.2. Only a marker's own cell is always on the map |
| No walls at all | Valid anywhere in `size_m`: nothing is drawn to be outside of, and nothing can be called outside |
| B on wall 0's centre line, (46.7, 12.6) | A wall's cells are on the map, so clearance refuses it: "spawn B stands on wall 0". A point in a wall's outer half may read as outside the drawn map instead (0.5 m cells); refused either way |

#### Outside answers stay as asked (#455)

**The table's cases were confirmed by the user (2026-12-02, the recommended options; [#455](https://github.com/DannyKuk/inkfield/issues/455#issuecomment-7339357470)); measuring against the map as read (A15) was decided while building, as the editor does ([#455](https://github.com/DannyKuk/inkfield/issues/455#issuecomment-7340081493)).** A fix version kept its `outside` points whatever the walls did, and an editor save measures them against the map as read ([editor runs](editor-runs.md#every-cover-and-outside-answers-431)). So a fix that grew an answered region (O6: the slant shortened 1 m at the gap) took 5 cells the question never showed, and the next save, even with nothing changed, dropped the answer and handed all 226 cells back to the map; that save wasn't `no_change` either.

**The rule.** A fix is refused when an editor save would drop an answer because of it: an answer that, with every cover taken out, takes ground beyond what it took on the map as read; or answers that together take anything they didn't take there, as they are or with every cover taken out (`kept_outside`'s own measures). Reason: "the change would take ground off the map beyond what was called outside". So an approved fix survives an unchanged save as `no_change`, and the card's map is the map the user gets.

- **Refused, not handled as the editor does:** dropping the answer when the fix is applied would make the applied map differ from the card (O6: 3266 cells off on the card, 3040 after the drop).
- **Measured against the map as read** (version 1), as the editor does (decided while building, not in the confirmed table): the fix round gets it from the graph. Against the version before, removing an approved fence would be refused (the fenced map takes no walked ground). The Openings step and the map text's wall suggestions compare with the version before: a fence only adds a cover, and every version lies within the map as read, so that is only ever stricter. Ground the version before already took beyond the map as read (a fix approved before this check) is allowed too, so an unrelated fix isn't refused for it, but nothing more.
- **Ground called outside coming back** (confirmed): a fix is refused when ground an answer names (on the map as read, covers out) is off the map before it and on the map after it: the outline opened past the 4 m closing, an outline wall removed, or a wall or cover drawn into that ground, which the map area then reads as drawn in. Reason: "the change would bring ground called outside back onto the map". This widens the Openings border fence's refusal (and a marker's, above) to every fix; on main such a fix put that ground back on the map at the fix itself.
- **An answer closed off** (confirmed): a fix after which an answer that named ground on the map as read names none at all, with every cover taken out, is refused: "the change would close off ground called outside the map". A wall across the answered gap leaves the map as it was (nobody walks there), but the next save drops the answer, so it isn't `no_change`, and a later edit reopening the gap would bring the ground back unasked. A fence across the gap is a cover, so it keeps the answer.

The order is: grows, back onto the map, closed off; all after keep-out and before the rules, so a fix the rules refused on main may now give one of these reasons first.

Measured on the slanted outline (3.2 m gap answered: 221 cells; 3261 off the map, 3040 once that ground joins it) and `THREE_QUESTIONS`; `tests/test_fix_outside.py`:

| # | Fix | The answer's ground | Main | After |
|---|---|---|---|---|
| A1 | O6: shorten the slant 1 m (or 0.5 m) at the gap | 221 → 226 (224) | valid; the next save hands it back, 3040 | refused |
| A2 | shorten the left wall 0.5 m at the gap | 221 → 223 | valid; the same | refused |
| A3, A9 | a 2 m gap in the slant (still closed), a wall far away, the top wall removed | 221 | valid, kept | the same |
| A12, A13 | the Openings fence across the gap; that fence removed in a later round | 221 | valid, kept | the same |
| A14 | fenced map: shorten the slant 1 m at the gap | 221 → 226 | valid | refused |
| A15 | after an edit shrank it to 209: shorten the slant 1 m / shorten the left wall 1 m (decided while building) | 215, within 221 / 211, partly beside the left wall | valid, kept / valid, dropped at the next save | valid / refused |
| A16 | the version before is O6 approved on main (the slant 0.5 m shorter, 224): a wall far away / the slant 0.5 m shorter again | 224 / 226 | valid / valid | valid / refused |
| T1–T4 | `THREE_QUESTIONS`: shorten wall 5, remove wall 4, 9 or 11 | one answer alone takes another's ground | valid; the save keeps 1 or 2 of 3 | refused |
| A4 | a 5 m gap in the slant; the slant removed (also behind the fence) | joins the map | valid, 3040 at the fix | refused: back onto the map |
| A7, A8 | a wall from the slant's free end into that ground (to y 36–39), a wall inside it; round 3: a crate in it | drawn in | valid, 3040 down to 2560 | refused: back onto the map |
| A6 | a new wall across the gap | closed: names nothing | valid, 3261; the next save drops the answer, not `no_change` | refused: closed off |
| A11 | no answer at all | – | valid | the same: the check returns at once |

Sweep: every shorten (0.5, 1, 2 m), gap (1, 3, 5 m at ¼, ½, ¾) and removal of every wall, on the answered slanted outline / `THREE_QUESTIONS` / the paper sample. Valid on main: 57 / 56 / 154, of which an unchanged save then changed 5 / 10 / 11 (answer dropped, ground back on the map). After: 52 / 46 / 143 valid, exactly those taken out, and no save changes any of them. Rounds 1–3 on the slanted outline and the paper sample (every spawn and X move on a 2 m grid inside the move cap, each cover moved 1–3 m or resized ×0.8 / ×1.2, a 1 m crate on a 4 m grid): 46 / 80 / 101 and 50 / 71 / 285 valid, unchanged; a crate in the answered ground was already refused by rule 1 there, and now gets the back-onto-the-map reason first. (An editor save keeps the answer under such a crate, C7; a fix doesn't place one.)

#### A failing rule that gets worse

Decided with the user 2026-11-27 (#325): a fix is refused when a must rule fails before and after and its number moves further from passing by more than a small tolerance. Refused, not ranked down; must rules only. Before #325 only a rule that passed before counted, so paper round 3's cover went through with a new 1.3 m passage.

Per rule (tolerances confirmed by the user 2026-11-27; `[validation.worse_by]` in `config/fix_rounds.toml`, about one grid step of each number):

| Rule | Its number | Worse when | Tolerance |
|---|---|---|---|
| 1 Spawns far apart | spawn-to-spawn walk as a share of the longest walk, before the rule rounds them | the share drops | 1 point (0.7 m on the paper sample) |
| 3 No spawn camping | seconds to the first spot that sees a spawn | fewer seconds | 0.2 s (1 m of walk) |
| 9 Passages wide enough | narrow passages | more of them | 0: one more is refused |
| 10 No sealed areas | the biggest sealed area | bigger | 1 m² |
| 5 X not visible from a spawn | spawns that see X (0–2) | more of them | 0: one more is refused |
| 2 Spawns can't see each other | yes/no | never compared | - |

A rule with no number before (a spawn buried in a wall, or for rule 10 no spawn standing anywhere) has nothing to compare against, so it isn't refused. A number before and none after means a spawn is buried after the change; the walk-to-X step refuses that first, and this check would too ("1.9 s → not measured"). The reason reads "rule 9 (Passages wide enough) fails before and gets worse after: 1 → 2 narrow gaps. " followed by the rule's explanation.

Paper round 3 is measured; the other numbers are given, not measured.

| # | Rule | Before | After | Refused? | Why |
|---|---|---|---|---|---|
| W1 | 9 | Paper after round 2: fails, 1 passage (1.7 m near (61.2, 17.4)) | Round 3's full cover 0.5 × 5.8 m at (22.5, 25.9): 2 passages (new 1.3 m near (22.1, 29.4), beside wall 17) | Yes | One more narrow passage. Refused although the same cover fixes rule 3 (1.9 → 5.6 s) |
| W2 | 9 | 1 passage | the same 1 passage | No | Not worse |
| W3 | 3 | 1.9 s | 3.0 s, still failing | No | Closer to passing |
| W4 | 3 | 1.9 s | 1.7 s | No | 0.2 s worse, within the tolerance |
| W5 | 3 | 1.9 s | 1.5 s | Yes | 0.4 s worse |
| W6 | 1 | 33.9 m of a 69.0 m longest walk (49.1%) | 33.5 m of 69.0 m (48.6%) | No | 0.5 points lower, within the tolerance |
| W7 | 1 | 33.9 m of 69.0 m (49.1%) | 33.9 m of 75.0 m (45.2%) | Yes | Same walk, but the map's longest walk grew: 3.9 points lower |
| W8 | 10 | biggest sealed area 60 m² | 60.5 m² | No | Within 1 m² |
| W9 | 10 | 60 m² | 75 m² | Yes | 15 m² bigger |
| W10 | 9 | 1 passage, 1.7 m wide | 1 passage, 1.3 m wide | No | Known limit: the number is the count, not the width |
| W11 | 9 | 1 passage | that one fixed, a new one elsewhere: 1 | No | Known limit: same count |
| W12 | 10 | 60 m² | 60 m², plus a new sealed area of 55 m² | No | Known limit: the number is the biggest area only |
| W13 | 3 | no number: spawn A buried in a wall | 1.0 s | No | Nothing to compare against |
| W14 | 3 | 1.9 s | no number: spawn A buried | Yes | By the walk-to-X step first ("spawn A can't walk to X after the change") |
| W15 | 3 | 1.9 s | passes: no enemy can reach a spot that sees a spawn (no number) | No | Passes after |
| W16 | 2 | fails: the spawns see each other | still see each other | No | Yes/no: can't get worse |
| W17 | 5 | fails: 1 spawn sees X | fails: both spawns see X | Yes | One more spawn sees X |
| W18 | 9 | passes: 0 passages | fails: 1 | Yes | Passed before, fails after (unchanged, case 13 above) |
| W19 | 3 | fails: 1.9 s | passes: 5.6 s | No | Fixed |
| W20 | 7 (suggest) | 16 m open crossing | 20 m | No | Suggest rules are not checked |

### Best option

1. Fewest **misses**: the failing must rules, plus one (rule 12) when the play is unfair, outside 45–55% (decided 2026-11-27, #309, below), or two when it is far from fair, more than 15 points from 50% (decided 2026-12-01, #402, below).
2. Then fairness: the gap is the worst of the three win shares' distance from 50%.
3. Options within **3 points** of the best gap in the same group count as equally fair; among those the lower change cost wins, then the smaller gap. The rest follow by gap.

### Variants

Per proposal up to 4 versions besides the original, the same for the same input: a moved point ±1 m in x, then in y; a cover size ×0.8 and ×1.2; a wall end ±1 m. Only versions that pass validation are played.

The first action that has versions is the one varied; the others stay as proposed. Order: a moved point or `move_cover` by `+x, -x, +y, -y`; `resize_cover` factor ×0.8, ×1.2; `add_cover` scaled ×0.8, ×1.2 around its centre, then moved like a point; `add_wall` end b ±1 m along the wall, then end a; `shorten_wall` by_m ±1 m; `open_gap` at_m ±1 m. Versions equal to the original or each other, outside an action's own limits, or refused by validation are dropped; the first 4 that remain (`[variants] max_variants`) are played.

### Example cases

Paper sample (80 × 60 m), as drawn: must rules 1, 2, 3, 5, 9 fail; bots fair (A 52% / 51% swapped). Computed with the rules engine and bots on 2026-11-26.

| # | Round | Fix | Expected |
|---|---|---|---|
| 1 | 1 | Move B 6 m right to (52.7, 18.7) | Valid, cost 2.5. Fixes rules 2 and 5; bots: spawn A's team wins 77%, so round 2 is needed |
| 2 | 1 | Move B 18 m right to (64.7, 18.7) (the spike's move) | Refused: move cap (16 m) |
| 3 | 1 | Move B 8 m right to (54.7, 18.7) | Refused: B 0.95 m from cover 1 (needs 2 m) |
| 4 | 1 | Move B 4 m up to (46.7, 14.7) | Refused: B 1.9 m from a wall |
| 5 | 1 | Move X 3 m right | Refused: X moves only in round 2 |
| 6 | 1 | Move B to (81, 18.7) | Refused: outside the map |
| 7 | 2 | Move X 3 m right to (47.3, 29.6) | Valid, cost 2.75, fixes nothing (not shown as a card) |
| 8 | 2 | Move X onto wall 11 at (39.0, 26.1) | Refused: X on a wall |
| 9 | 3 | Move cover 1 by (−0.6, 0) | Valid, cost 3.15. Fixes rule 9 (the 1.7 m passage) |
| 10 | 3 | Resize cover 1 by 0.8 | Valid, cost 3. Fixes rule 9 |
| 11 | 3 | Add full cover 1 × 3 m centred (32, 22) | Valid, cost 4. Fixes rule 2 |
| 12 | 3 | Add low cover 2 × 2 m centred 3 m below X | Refused: keep-out (4 m around X) |
| 13 | 4 | After case 9 was approved: add wall (50.1, 12.8)–(50.1, 15.5), 4.5 m from B | Refused: leaves a 1.7 m gap (1.3 m between the wall faces), so rule 9 passed before and fails after |
| 14 | 3 | Remove wall 9 | Refused: walls change only in round 4 |

Ranking cases (numbers given, not measured):

| # | Options (failing must rules, gap, cost) | Order |
|---|---|---|
| R1 | B 6 m: (2, 4 pts, 2.5); B 15 m: (2, 2 pts, 4.75) | B 6 m first: within 3 points, cheaper (the spike's long move loses) |
| R2 | P: (1, 20 pts, 3); Q: (2, 1 pt, 1.5) | Q first: both miss 2 (P's unfair play counts as one) and Q is fairer. P was first before #309 |
| R3 | P: (2, 2 pts, 3); Q: (2, 9 pts, 1.5) | P first: Q is more than 3 points less fair |
| R4 | Current map (2, 5 pts); option (2, 3 pts) | Not shown: not 3 points fairer, no rule fixed |

#### Fairness counts as one failing rule (decided 2026-11-27, #309)

**Rule (confirmed by the user):** rank, and decide "improves", by the misses: the failing must rules plus rule 12 when the play is outside 45–55%. Ties go as before (within 3 points of the best gap by change cost, then gap). In code: `goal_misses` in `app/fixes/outcome.py` (the count `goal_is_met` is built on), used by `rank` and `improves` in `app/fixes/rank.py`. The cases below are tests in `test_fix_rank.py`.

Why: the goal is every must rule *and* a fair play, and the round outcome and the cards already list unfairness as rule 12. Before, fairness only broke ties, so a card that fixed a must rule but made a fair map unfair ranked first and was shown as an improvement.

What happened in paper round 3: all three cards failed only rule 3 and were fair on the re-test, so the order was not a rules-over-fairness case. The first card (gap 3.5) beat a fairer one (1.6) on cost. The 44.1% came from the playtest after approval: the same layout (checked) played 52.1% / 53.5% on the re-test and 44.1% / 52.1% in the playtest, 8 points apart as laid out. Over 40 seeds it plays 47.6% as laid out at 1000 rounds per side, spreading as the round count says (±1.6 points is one sd, the 95% interval ±3.1), so this card sat near the band's edge and either number could come up; the playtest and re-test now play 4000 per side ([round counts](bots.md#round-counts-4000-per-side-for-a-verdict-2026-11-27-323)).

Columns: failing must rules, gap in points (fair = 5 or less), cost. "Not shown" means the option doesn't improve on the current map.

| # | Current map | Options | Order before | Decided (12 counts) | Fair first (not chosen) |
|---|---|---|---|---|---|
| F1 | Paper round 3: [3, 9], 1.7 | P low cover + shrink ([3], 3.5, 6); Q full cover + shrink ([3], 1.6, 7); R both covers ([3], 3.9, 10) (recorded re-test) | P, Q, R | P, Q, R | P, Q, R |
| F2 | Paper round 3: [3, 9], 1.7 | P ([3], 5.9, 6), the playtest's numbers; Q ([3], 1.6, 7) | Q, P | Q; P not shown (it trades rule 9 for fairness) | Q, P |
| F3 | [], 12 | P ([], 4, 5) meets the goal; Q ([], 6.5, 3) | Q, P (within 3 points, cheaper) | P, Q | P, Q |
| F4 | [3, 9], 1 | P ([], 7, 3); Q ([9], 1, 3) | P, Q | Q, P (both count 1, Q fairer) | Q, P |
| F5 | [3, 9], 12 | P ([3], 9, 3); Q ([3, 9], 2, 3) | P, Q | Q, P (both count 2, Q fairer) | Q, P |
| F6 | [3, 9], 12 | P ([], 6.5, 3); Q ([3, 9], 2, 3) | P, Q | P, Q (1 against 2) | Q, P |
| F7 | [], 8 | P ([], 2, 4) fails suggest rule 7; Q ([], 2.5, 5) | P, Q | P, Q | P, Q |

"Fair first" (fair options before unfair ones, then the order before; "improves" as before) differs from the decided rule in F2, where it still shows P, and in F6. There, fixing two must rules at the price of a 6.5-point gap is worth more than a fair play with both still failing. Suggest rules never rank (F7).

#### A play far from fair counts as two misses (decided 2026-12-01, #402)

**Rule (confirmed by the user, zone reading, N = 15):** a play more than **15 points** from 50% (outside 35–65%) counts as **two** misses, one more than an unfair play (#309). Gap = the worst of the three shares' distance from 50% (as in "Best option"), and exactly 15 is not far. Misses = failing must rules + play (0 fair, 1 unfair, 2 far). Ranking and "improves" are unchanged; they read the new count. Suggest rules never count. The number is `[fairness] far_points` in `config/fix_rounds.toml`; the code is `goal_misses` in `app/fixes/outcome.py`, which the ranking, the cards, the fence and border steps and the round outcome all read. The cases are tests in `test_fix_rank.py` (rows 1–7, 9), `test_fix_outcome.py` (rows 8, 10) and `test_fences.py` (the fence step).

Why: a fix that cures one or two must rules but sends the bots far off no longer beats the current map, or a fix that stays nearer to fair. A fix that cures three or more still can. Far on one side counts the same as far on the other (row 3): a limit of this rule, accepted because the second mechanism the swing reading needs (a share moving more than 20 points) would have its own number and run before the 3 options to re-test are chosen. Both readings picked the same cards on the recorded runs.

Row 8: the point estimate decides (14.6 is not far, 15.4 is); one share's sd is about 0.8 points at 4000 rounds per side, and the 45–55 band has no third verdict either ([round counts](bots.md#round-counts-4000-per-side-for-a-verdict-2026-11-27-323)). Row 10: an option with no decided round has gap 50, so it counts as far; an option that was capped but has decided rounds ranks by the shares of those rounds, as before.

Columns: failing must rules + play misses (gap in points).

| # | Current map | Option(s) | Before | Decided | Why |
|---|---|---|---|---|---|
| 1 | Paper round 1 (recorded): rules 1, 2, 3, 5, 9 fail, gap 0.6: 5 + 0 | Move spawn A 5.1 m left and 8.1 m down: fixes 1 and 2; 25.1 / 77.3 / 23.9%, gap 27.3: 3 + 2 | Card 1, approved | **No card**: 5 misses, not fewer; round 1 ends with "No safe change found" | Two rules for a far-off play is no gain. All 11 options played that round were 27+ points off |
| 2 | Paper round 2 as recorded (never reached now): rules 3, 5, 9, gap 27.4: 3 + 2 | P: move X 11.3 m left and 5.4 m down, fixes 5, gap 32.5: 2 + 2. Q: move X 14.3 m left and 0.6 m up, rule 5 still fails, gap 9.3: 3 + 1 | P first (3 misses against 4) | **Q first**, P second (both 4, Q is fairer) | Q brings the bots from far to near fair; P fixes rule 5 but stays far, on the other side |
| 3 | Row 2's map, Luna proposed only P | P as in row 2 | Shown, first | **Still shown, first** (4 < 5) | A limit of this rule: far on one side to far on the other counts the same |
| 4 | Fair, rule 3 fails: 1 + 0 | Fixes rule 3, gap 8: 0 + 1 | Not shown | Same | Unfair but not far still counts one |
| 5 | Fair, 4 must rules fail: 4 + 0 | Fixes 3, gap 25: 1 + 2 | Shown | Shown, after any option with fewer misses | Three rules are worth a far play that round 3 or 4 can fix |
| 6 | Already far, no cover on A's side, round 1, gap 36.4: 0 + 2 | Move spawn B 2 m right and 1 m down, gap 31.4: 0 + 2 | Shown | Same | Both are far, and it is at least 3 points fairer |
| 7 | Far, X closer to B, round 1, gap 22.8: 0 + 2 | Move spawn B 2 m up, gap 6.0: 0 + 1 | Shown | Same | Moving from far toward fair always improves |
| 8 | An option re-tests at gap 14.6; playing it again might give 15.4 | | | The point estimate decides (not far) | As the 45–55 band |
| 9 | Fair; only suggest rule 7 fails | Fixes rule 7, gap 18 | Not shown | Not shown | Suggest rules never count |
| 10 | Any | An option with no decided round (every round timed out, `capped`) | Gap 50, unfair: 1 | Far: 2 | A test with no result can't win on fairness |

**Recorded runs (re-checked offline, then re-recorded 2026-12-01):** the planted maps (no cover on A, X closer to B) pick the same cards in every round with the rule. Paper round 1 shows no card (`no_safe_change`); round 2 on the old round 1 map would rank Move X 14.3 m left and 0.6 m up first, and rounds 3 and 4 on the old history pick the same cards. Without a round 1 card the paper run's rounds 2 to 4 start from a different map, so it was re-recorded (26 live requests, $0.026737; [fix runs](../evals/fix-runs.md)).

**The paper sample no longer meets the goal under this rule** (the outcome at #402's time; since #334's re-record round 1 moves spawn B far off, fixing rules 1, 2 and 5 as case 5 allows, and the run ends with only rule 3 failing, [fix runs](../evals/fix-runs.md)). Rounds 1 and 2 have no card (every spawn or X move that fixes rules 1, 2 and 5 plays 27 or more points from fair), round 3 shrinks cover 1 (rule 9 fixed, fair at gap 1.3), round 4 has no card, and the scene is built with rules 1, 2, 3 and 5 still failing; before, the run met the goal in round 4. This is the trade-off the draft named (open choice 3): rule 1 compares the spawn-to-spawn walk with the longest walk and most likely needs walls, which round 4 did not find.

**Consequences**
- On the paper sample the rules, not the bots, start the rounds. Before #402 fixing the rules first could make the map far less fair for a round (case 1), which round 2 (X) then moved the other way; now a fix that swings the bots far off is no gain, so the spawns and X stay and the paper sample ends with rules 1, 2, 3 and 5 failing (at #402's time; superseded by #334's re-record, where a far move that fixes three rules is a gain). The spike's 18 m move would give spawn A's team 100%.
- Rule 9 there can be fixed only by changing cover (round 3), so the run reaches round 3 even when spawns and X are fixed.
- Model calls take 12–70 s; the UI shows live progress per round.

## Round outcome and escalation message (2026-11-27)

- `app/fixes/outcome.py` decides after each check and playtest: goal met (`goal_is_met`, shared with the ranking: fair per `is_fair`, every *must* rule passes; failing *suggest* rules don't count), else the failing must rules, the win shares outside the 45–55% band, and the next round (rounds done + 1, none after round 4).
- The one-line message is built by code from rule ids and names plus the one worst win share. Round 0 (before any round) says "The map misses the goal"; after a round "Moving spawns and X wasn't enough"; after round 4 "No more rounds ... The scene is built from this map." Wording and the per-round cost hint live in `ROUNDS` in that file.
- Message format: the first 2 failing must rules read "rule 3 still fails (An enemy sees spawn A right from spawn B (needs 5.0 s))" (at 0 s the rule says "right from spawn B"; later "reaches a spot that sees spawn A in only 3.8 s"): the first sentence of the rule's own explanation, which carries the numbers and their direction. Further failing rules give only "rule 9 still fails (Passages wide enough)". The bots part is "rule 12 still fails (the bots find it unfair: team A wins 62% as laid out, fair is 45-55%)" (rule 12 is the fairness goal, listed in `failing_ids`, once even when the play counts two misses); a worst share more than 15 points from 50%, or with no decided round, reads "find it far from fair". A share outside the band is rounded away from it (55.3%, never "55%"); a share with no decided round reads "no round was decided with sides swapped".

## Proposer prompt, answer schema and proposal check (2026-11-27)

- **Prompt:** `prompts/fix_round.md`, sections `## system`, `## request` and (since version 7) `## round`, filled by `fix_round_prompt()` in `app/fixes/answer.py`. The system section and the request (limits, instructions and the map text from `describe_map`) stay the same from round to round; the `round` section holds what changes (the round, its actions with parameters and change cost, the memory's `{past_fixes}` and the refusals of earlier calls in the round) and is sent as a second user message, so the provider's cache covers the first two. Code fills the rule list (ids and names from the rule modules, plus 12 "Fair playtest"), the size limits (from `config/fix_rounds.toml`), the move cap in metres, clearances and the tool-call budget. Since version 4 (#509) the `{past_fixes}` slot holds approved fixes of other runs from the fix memory, empty by default, so with no past fixes the slot adds nothing to the text ([fix memory](fix-memory.md#settled-while-building-the-lookup-509)). Move cap, clearances and the tool budget come in as `RoundLimits`, which defaults to `[validation]` and `[tools].max_calls`, the numbers validation and the check tools use. The prompt says indices mean the lists as the map text shows them (before the fix's changes) and that a wall, or a cover removed with `remove_cover`, may be named by only one action per fix, as `check_round` enforces.
- **Changes from the spike prompts:** one round at a time with only its actions (the spike merged rounds 1 and 2); costs and "prefer the smallest change" from the staged spike that fixed the paper map; the move cap and the 4 m keep-out stated (the spike moved B 18 m); 1–3 actions (was 1–2); all 12 rule ids instead of 4 hard-coded ones, with fairness citable as rule 12 (an only-unfair map had no id to cite); the title field is gone (the card shows the reason); rule results and playtest are part of `{map}` now; refusals are passed back so call 2 doesn't repeat them.
- **Version 2 (2026-11-27, #309),** for what the recorded runs show Luna missing ([fix runs](../evals/fix-runs.md)): the marker clearance is to a wall's face, and the prompt says walls are 0.4 m thick and listed by centre line, so 2.2 m from the line (Luna put spawns exactly 2 m from the line). Two short paragraphs say how to fix spawn camping (hide the spawn from every camping spot at once, with a screen near the spawn along the line the map text gives, not a blocker in mid-map) and an unfair map whose rules pass (compare the cover by side and mirror the winner's cover for the loser). The map text gives the numbers both need ([map description](fix-map-description.md)). All fix-round recordings were re-recorded with version 2 ($0.070216) and the version 1 ones deleted; results before and after in [fix runs](../evals/fix-runs.md).
- **Schema:** `answer_schema(round)` per round: `diagnosis`, exactly 3 `proposals`, each `reason`, `rule_ids` (an enum of the known ids, at least 1) and 1–3 `actions`. An action is one flat object, like the spike's: `action` is an enum of the round's kinds and every parameter of the round is required and nullable. Points are `{x, y}`, a size `{width, depth}`. Only the JSON-schema keywords the spike's recorded strict request used (a test checks), so no `oneOf`, `const` or tuple items.
- **Check:** `check_answer(round, layout, answer)` takes the parsed model, a dict or JSON text (other providers don't enforce the schema) and never raises. It keeps the proposals that pass and records one line per drop. `refusals` (a dropped proposal or rule id, with the proposal's actions as code-made text) go back to the next call as "do not repeat"; `notes` (replaced reasons, the proposal count, duplicates, unreadable entries) are for the logs only:
  - a bad action (unknown kind, wrong round, bad or stray field, missing index, more than 3) drops the **whole proposal**: a proposal is one designed change, and half of it is not what the model proposed;
  - an unknown rule id is dropped **from the proposal**, which stays if at least one known id is left (the action may still be good, and the bots judge it);
  - more than 3 proposals: the first 3 are checked; fewer are kept and noted;
  - a proposal with the same typed actions as an earlier one is dropped, the first is kept;
  - model text (diagnosis, reason, and model text echoed in a note) is made one line without control characters and capped (reason 160, note 240 characters). A reason that names an unknown rule, or is empty, is replaced by "Aims at rule 2 (Spawns can't see each other)", built from the checked ids; a reason that names no rule gets the ids appended ("Moves B. (rule 2)"). A number after "rule(s)" counts as an id unless a unit follows it ("rule 2, 16 m further" cites only 2). The reason's ids are not otherwise matched against `rule_ids`.
- Validation (bounds, clearances, no regression) stays in its own step; the check only reads the answer.
- The `rule_check` tool takes actions in the answer's shape too (`{x, y}` points, null fields), so the model uses one shape for both.

## Bot ranking and re-test (2026-11-27)

- `app/fixes/rank.py`, numbers in `[bots]` of `config/fix_rounds.toml`. One `BotRound` per fix round: `test(proposals)` once per Luna call validates each proposal, adds its variants and plays every distinct layout at 1000 rounds per side (as laid out and swapped); a refused proposal is dropped whole, with its variants, and its reason is returned. `retest()` plays the best 3 (the best version of each proposal, skipping near-duplicates of a better one; options of both calls ranked together) again at 4000 rounds per side (`retest_factor` 4, see [bots](bots.md#round-counts-4000-per-side-for-a-verdict-2026-11-27-323)) and keeps those that improve on the current map. On a map of 100,000 cells or more the rules check of each option runs in the bots' pool and its results are reused for the measured results and the cards ([bots](bots.md#a-whole-fix-round-at-the-size-caps-validation-in-the-pool-2026-12-01-432)).
- **Gap and rank:** gap is the worst of the three win shares' distance from 50% in points (a share with no decided round counts as 50). Ranking follows "Best option": fewest misses (failing must rules, one more for an unfair play, two for a far one), then options within 3 points of the group's best gap by change cost and gap, the rest by gap. "Within 3 points" includes exactly 3; the same 3 points decide "at least 3 points fairer" for a card. The current map's numbers are the playtest the run already has (1000 rounds in each of 4 batches, so 4000 per side), not played again.
- **Fresh seeds:** testing uses seed `seed + 100 × round` and the re-test `seed + 100 × round + 50` (`seed` = 1000, away from the playtest stage's seeds), the same for every option, so options are compared on the same dice and the re-test is different dice. Each play already runs both arrangements of the sides (separate seeds), so the re-test's swapped numbers are fresh too. A re-test number is what a card shows, and the cards are ranked again by it.
- **Speed:** an option takes about 1.1 s alone (0.55 s building the bots' arena, 0.5 s playing 2000 rounds) and a re-test 2.6 to 6 s depending on the map (8000 rounds), so options run in parallel, one per process of a pool, and the numbers never depend on the worker count. Measured on the paper sample on a 14-core Mac, 2 calls × 3 proposals with their variants (29 options) plus 3 re-tests: 7 s with 8 workers, 33 s with 1 (measured with re-tests at 1000 per side; 4000 adds about 1.5 to 3 s with workers).
- **Progress:** a callback gets `phase` (`testing` or `retest`), `option` (the one being played), `options` and `bot_rounds_done` / `bot_rounds_total`, after each finished option. Options run side by side, so the rounds are the phase's, not one option's. The callback runs in the calling thread; stopping mid-round is for the wiring (`close()` drops queued options). `current` (the map's playtest) is a result or the playtest stage's report dict. A phase with nothing to play sends no event.

## The proposer call (2026-11-27)

- **One call** is `propose()` in `app/fixes/propose.py`: the prompt and the round's answer schema, with the three check tools bound. Every request sends the tools and the strict schema together (`bind_tools(..., response_format=schema)`, the spike's recorded shape; OpenAI-compatible providers only). A reply with tool calls gets one tool message per call id (an unknown tool gets a short `error:`), and the next request follows. Tool arguments that are not JSON never reach the loop: the OpenAI SDK raises on them for strict tools, so they end the call like a failed request. A reply without tool calls is the answer; its text goes to `check_answer`, so a malformed answer becomes notes, never an exception. The schema goes as a JSON-schema dict (the strict form the schema tests check), not the pydantic class: with the class, the OpenAI SDK parses the answer inside the request and raises on a malformed one. A failed request ends the call with a one-line reason ("the model call failed (ValueError)"); a missing recording, an unpriced model and the recorder's own errors (`RecordingError`, `RecordingLeak`, raised after a billed answer in record mode) still raise, as those are setup faults.
- **Billed failures:** a request the SDK refuses after the provider answered (cut at the length limit, content filter, tool arguments that are not JSON) was billed, so the ledger keeps the answer's reported cost, else its tokens at the price file's price, else the request's worst case (its output bound at the model's price, at least the $0.005 reserve); never $0. A request with no answer (5xx, timeout) stays at $0. This is in `Ticket.fail` (`app/llm/cost.py`), so every ledger user gets it.
- **Output bound:** every request sends `max_completion_tokens` = `[budget] max_output_tokens` (12000; OpenRouter counts reasoning in it). The spike's largest answer was 6522 completion tokens (6153 of them reasoning), so 12000 is about 1.8× that; at Luna's $0.50 per million output tokens one request costs at most about $0.006 plus its prompt (about $0.0003 for 3000 tokens).
- **Tool cap:** `[tools] max_calls` (5). Once the tools are used up, or after 5 tool turns, the next request carries `tool_choice="none"` and must answer; a reply that still asks for tools reads as "not a JSON object". So a call is at most 6 requests. The forced last request was seen live in the first recording (below).
- **Round budget:** `[budget] round_usd` ($0.02) in `config/fix_rounds.toml`. Every request goes on the run's ledger with the tag "fix round N" (a retry: "fix round N try T", with a budget of its own, below) (a new `tag` column on the calls table; older tables get it when opened). Before each request the round's tagged total is read: at or past the cap, no request is sent and the reason comes back with the cost so far (like the run budget, which refuses once spent, not ahead). If the round's spend plus the next request's worst case (the largest of the $0.005 reserve, the output bound at the model's price, and the round's dearest request so far) would reach the cap, that request must answer instead of calling tools, so spend on tools is not thrown away. A request can still overshoot by its own cost, which the output bound keeps to about $0.006.
- **First recording:** `MODEL_MODE=record uv run python -m tests.record_fix_round 1` (in `backend/`) runs one call on the paper sample in round 1 with one tool call allowed, so a tool turn is followed by the forced answer; `... record_fix_round 0` makes the first request the forced answer. The run's own cap (`RUN_BUDGET_USD`) still applies; its refusal is returned as the reason too. **Result (2026-11-27):** the provider accepted the forced request (`tool_choice="none"` with the tools and the strict schema), the integer rule-id enum and the output bound: 2 requests, 1 tool call, $0.0027, 3 valid proposals, no refusals. Re-recorded with prompt v2 (#309): the same shape, $0.0031. Both answers are recorded under `tests/fixtures/recorded/openai__gpt-6-luna/`; `test_fix_propose_recorded.py` replays them.
- **Whole runs recorded (2026-11-27):** through the graph, on the paper sample and two planted unfair maps, every round's best card approved and a round without one skipped. The paper sample hides its spawns in round 1 with a fair play and no wall change; round 3 fixes rule 9 but leaves team A at 44.1%; round 4 adds a wall, fair again, rule 3 still failing. X closer to B is fair after round 2. No cover on A's side goes from a 34.7 to a 10.1 point gap in rounds 3 and 4 (a full cover, then a wall). $0.089 for all recordings. Results and what Luna did: [fix runs](../evals/fix-runs.md).

## One round end to end (2026-11-27)

- `run_fix_round()` in `app/fixes/round.py` runs a round from the graph's own shapes (layout dict, check and playtest reports) and returns `FixRound`; `found()` is exactly what `propose_fixes` leaves for the question (`options`, `problem`, `escalation`, `failing`). It is synchronous (the bots' pool and the model calls block): `propose_fixes` stays a sync node, which LangGraph runs off the event loop, and passes `get_stream_writer()` as `on_event`, which gets each progress event ready to write.
- **Flow:** call 1, its proposals tested by the bots; unless an option met the goal on that play, call 2 gets call 1's results (each played proposal as made, else its best version, with its rule results and playtest) and every refusal so far (the answer check's and validation's, each with its actions as text). The options of both calls are ranked together, the best 3 re-tested, and the improving ones become cards.
- **Cards:** `app/fixes/cards.py`. The label is made by code from the actions ("Move spawn B 6 m right", y down is "down"); a new cover or wall says where it goes, its centre (a cover's bounding box, a wall's middle) and the nearest spawn or X ("Add a low cover 2 x 2 m at (51, 30), 6.7 m from X"), so two new covers of one size never share a label; new covers or walls of one kind and size share one clause ("Add 3 low covers 2 x 2 m: at (14, 5), 17.5 m from spawn A; at ..."), and a cover move reads "move the low cover right of spawn B left by 3 m" so no two numbers touch (covers and walls are named by place, never by index: [fix-card-text](fix-card-text.md)); `reason` is written by code from the chips only, "Fixes rules 4 (X has cover) and 12 (Bots say fair)." and empty when the option fixes nothing; the agent's own reason is recorded but never shown ([fix-card-text](fix-card-text.md)); numbers are the re-test's; `id` is `option_1`, `option_2` ... best first; `fixes` are the ids of `failing` (must rules, and 12 when the current playtest is unfair) that hold after the change, 12 when the re-test is fair.
- **Progress:** `ideas` at the start of each call, then `testing` per option, then `retest`, rising 0 to 1 over the round (call 1 to 0.45, call 2 to 0.85, re-test to 1). A skipped call 2 jumps ahead. When nothing was played, `ideas` at 1.0 ends the round.
- **Code's gap fillers (#618):** in round 3 a low cover that fills each narrow passage rule 9 reports is played before the agent's first call, like a proposal with no variants ([fix-gap-cover](fix-gap-cover.md)).

Added while building the round, not yet confirmed by the user:

| Case | Result |
|---|---|
| 1, 2 or 3 options improve on the map | The cards, `problem` null; one card is shown alone, no padding |
| None improves | `no_safe_change` |
| An option met the goal on its first play | No call 2; the re-test's cards are shown (even one); none improves → `no_safe_change` |
| Call 1 stops (budget, failed request) | `failed`, nothing played |
| Call 2 stops | Call 1's options are re-tested as usual: 1–3 cards are shown. Otherwise: the try's budget is spent and call 1 played something → `no_safe_change` (decided 2026-11-27: the round did its work, and a retry would pay a fresh budget for the same again); a failed request, or a spent budget before anything was played → `failed` with retry |
| No answer of the round gave a readable proposal (not JSON, no proposals) | `failed`: nothing was tried. Proposals all refused on their merits stay `no_safe_change` |

**Retry budget (decided 2026-11-27, #291):** a retry gets a fresh round budget ($0.02 per try), and it happens only when the user clicks "Try again", never by itself. Each try's calls carry their own ledger tag: "fix round N" for the first try, "fix round N try T" for the T-th retry, and the budget counts the current try's tag only. The run's own cap (`RUN_BUDGET_USD`) counts every call and still stops a retry. A round's total spend over its tries is the sum of its tries: the run's `cost_usd` and the state's `cost_usd` (each try's node adds its own spend) already add up, and a stage row (`propose_fixes`) shows one try's spend, so the round's total is its rows added up; no separate per-round field. In the graph (#236, [agent runtime](agent-runtime.md)): the round's cards are kept in the state before the question, so a resume never pays for them again; a round cut short by a cancel or a crash runs again from its start as the same try (same tag and kept calls), reusing every proposer call that had answered (kept per run, round, try and call), so only the bots play again.

## A low fence across an opening (#260)

**Decision (user, 2026-11-30):** after the fix rounds, code offers a low fence across each open gap in the outline, as a card the user approves or skips. Luna isn't involved: no prompt change, no re-recording. Code: `app/fixes/fences.py`, the `openings`, `approve_fence` and `apply_fence` nodes in `app/agent/graph.py`, the `openings` question in `app/agent/fix_contract.py`; tests in `test_fences.py` and `test_pipeline_routing.py`.

### The rule

1. **Which gaps.** A gap gets a card exactly when `open_gaps` lists it (a closing from a free wall end to the nearest wall, ground called outside behind it: where the scene's invisible barrier stands, [map-area.md](map-area.md#an-open-gap-stays-open-in-the-scene-259)) and no cover touches its closing (a fence from an earlier pass, or something the user drew there). A gap with no "outside" answer, or answered "part of the map", isn't closed and gets none. Neither does a gap the walk grid already shuts: it isn't listed (seen up to 1.0 m on the slanted outline). An opening that both its free ends close comes once.
2. **When.** Its own step, **Openings**, after the fix rounds and before the scene: the goal met (also when no round ran), or round 4 done. Never after Stop ("keep the map as it is now"). Not inside round 3 or 4: a card there has to improve the map, which a fence seldom does, and later rounds could move or remove it like any cover. No open gap: the step asks nothing.
3. **Cards.** With two or more fences that pass their checks, first one card that fences every opening at once ([below](#one-card-fences-every-opening-530)). Then one card per gap, widest first, at most 3, on the fix-round cards; a gap whose fence is refused or hidden (rule 6) leaves its place to the next narrower one: Approve one, or "Keep the openings open" (skip). After an approval the step comes back for the gaps left; skip ends it. Label by code: "Add a low fence across the 2.9 m opening at (11.2, 44.7), 20 m from spawn A". Change cost 3, as for a low cover. No "improves" filter: a fence is not a fix.
4. **Shape.** A low cover: a 4-corner rectangle along the closing from the free wall end to the point on the other wall, no overhang, 0.398 m thick (just under a wall, so the rounded corners stay inside the closing line the map area draws). It overlaps the wall ends, so no slit stays open. The map area doesn't change (a test pins it on 7 layouts). A 0.5 m fence would spill into the ground behind and bring it back onto the map.
5. **Action.** `add_fence` (`a`, `b`: the closing) is code-only and not in `ROUND_KINDS`, from which the answer schema, the prompt and the check tools are built; Luna can't name it. `add_cover` couldn't carry it: its 0.5 m minimum side refuses the fence along a straight gap. The new cover carries `"fence": true` (#407), which only the scene and the edit check read ([editor-runs.md](editor-runs.md#approved-fences-and-outside-answers-413)).
6. **Checks.** Steps 2–6 of the fix validation (`check_change`: bounds, keep-out 4 m from spawns and X, no regression; the rules engine before against after). Then the bots play it once at re-test size (4000 rounds a side, sides swapped, the step's own seeds), no variants. A refused fence gets no card. A fence whose play counts more misses than the current map (a fair map made unfair, or an unfair one made far) is hidden. Either way the question's `escalation` names the gap and why, in one line; when no gap has a card the step asks nothing, and the reasons are only logged (and kept in the run's state). In the stub mode (`FIX_ROUNDS=stub`) no bots play: a card shows the current playtest.
7. **Question.** Kind `openings` (`fix_round` is tied to rounds 1–4): header "Openings: show the map's edge with a low fence?", no Stop and no retry. The options have the fix card's fields, so the same cards show them. Round history: "Openings" with the fence's label, "Openings: all fenced" (#530), or "Kept open"; the timeline counts the step under Fix rounds.
8. **After approval.** A new layout version (stage `apply_fence`, its note the label); rules and playtest run again, then the step looks again (after the all-openings card it ends: the scene). No fix round starts again; if the new playtest misses the goal, the scene's note says so, as after round 4. Rules and bots read the fence as any low cover: it blocks walking, not sight, and bots take cover at it. Rule 9 never flags an open gap, whatever its width (the ground behind is off the map, so it is no way through), before or after. Skip leaves the map as it was.
9. **Scene.** The map area is unchanged, so `open_gaps` still lists the closing and the scene keeps its invisible barrier inside the fence: a 1 m fence alone can be jumped in a game engine. Scene dressing keeps `near_gap` and `tall_near_opening`, so the view over the fence stays open; `near_cover` adds 0.3 m from the fence's outline. The fence is built as a railing over a hidden 1 m block of its footprint ([scene.md](scene.md#a-fence-looks-like-a-railing-407)).

**Edits (#346).** An edit starts a new pass: its rounds run first, then its own Openings step, which offers a gap again if the edited map has no fence there. An edit that keeps the fence offers nothing more. A fence moved or reshaped in the editor (or by a later round's `move_cover`, `resize_cover`, `set_cover_height`) keeps its `fence` flag; the scene draws a railing only while it is still a narrow rectangle ([scene.md](scene.md#a-fence-looks-like-a-railing-407)). Taking an approved fence out in the editor keeps that gap's "outside" answer, so the ground behind stays off the map behind its barrier ([editor-runs.md](editor-runs.md#approved-fences-and-outside-answers-413)).

**Not in the eval log:** the step adds a change the user approves; it changes nothing the reader, rules, map area or bots do.

### Cases

Measured on 2026-11-30 with the rules engine, `validate`/`check_change`, the bots (4000 rounds a side, seeds 1050/2050/3050) and `Placement`. Rows 13–16 are given, not measured. The tests cover every row but the bots' and the scene's numbers.

| # | Map | Card | Result |
|---|---|---|---|
| 1 | Paper sample, 2.9 m slanted gap at the bottom left, called outside | 1 card | Valid. Rules and map area unchanged; bots the same to 3 decimals on 3 seeds (A 49.5% / 50.6% swapped on seed 1050). The fence blocks 9 walk cells and puts 55 next to cover, all where nobody walks |
| 2 | Slanted test outline, 3.2 m gap, called outside | 1 card | Valid, rules and bots unchanged. Scene: a barrel 1.6 m outside the line, `walk_ground` before, allowed after (the fence pushes walk ground back); a lamp 2.5 m out, `tall_near_opening` before and after; a lamp 4.5 m out, refused before (bare edge on the line), allowed after |
| 3 | Straight gap: the L outline's 3 m gap at x 25 | 1 card | Valid, rules unchanged. As `add_cover` it would be refused (0.4 m side, minimum 0.5) |
| 4 | Near the 4 m limit: slanted outline closed at the corner with a 3.9 m gap in the slant | 1 card | Valid, rules unchanged |
| 5 | Two gaps, two regions (two corners cut diagonally, 3.9 and 3.6 m), both called outside | 2 cards, 3.9 m first | Each valid, rules and bots unchanged. After approving one, the step comes back with the other |
| 6 | Two gaps into one region (slanted outline, second 3 m gap in the slant) | 2 cards | Each valid, rules unchanged. With a 0.5 m fence: the region joins the map and is walked into through the other gap; rule 1 fails (longest walk to 78.8 m), refused |
| 7 | Slanted outline, gap not answered (or "part of the map") | none | Not an open gap: nothing is closed there, no barrier either |
| 8 | Narrow gaps in the slant: 0.8 or 1.0 m; 1.2, 1.6, 2.0, 2.3 m | none; 1 card each | 0.8 and 1.0 m: the walk grid shuts them, so they are not listed. 1.2 to 2.3 m: valid (1.2 m through `check_change`, as `add_cover` would refuse its 0.4 m side), rules unchanged; rule 9 passes before and after |
| 9 | No outline: digital sample, both planted maps, a map with no walls | none | No open gap; the step doesn't show |
| 10 | Fence near X: slanted outline, X 3 m inside the gap | none | Refused by keep-out: "the new cover at (7, 31.75) is 2.8 m from X; changed cover and walls stay 4 m from each spawn and X" |
| 11 | Fence shifts a must rule: corner door at 110° (3.2 m gap) | none | Refused: the map's longest walk grows 37.4 → 39.1 m (likely because the fence blocks walk cells on the closing line), so rule 1 (failing before) falls 38.6% → 36.9%, more than its 1 point |
| 12 | Fence shifts a suggest rule: X 5 or 7 m inside the slanted gap | 1 card | Valid. Rule 4 (X has cover) fails → passes: the fence is X's cover. Bots: at 5 m unchanged; at 7 m A 50.1% → 49.5% (gap 0.5 → 0.6) on seed 1050 |
| 13 | A gap fenced in an earlier pass, or a user's cover touching the closing | none | Already shown by something drawn |
| 14 | Paper-like map whose goal is met at the first playtest, with an open gap | 1 card | The Openings step comes before the scene even though no round ran |
| 15 | The user pressed Stop in round 2 | none | No Openings step after Stop |
| 16 | Fair map (A 52%); the fence's play gives A 56% | none | Hidden: one more miss |

### One card fences every opening (#530)

**Decision (user, 2026-12-03; the open questions below confirmed by the user the same day):** designers usually close every opening, so that takes one click. Code: `fence_cards(..., with_all=True)` in `app/fixes/fences.py`, `after_playtest` in `app/agent/graph.py`; tests in `test_fences.py` and `test_pipeline_routing.py`.

1. **When.** Two or more fences of the step pass their checks alone (`check_change`, and for an open edge the map-area and cut-fence checks): gap fences and open-edge fences alike, also those past the 3 card slots. One fence: no such card, its own card does it. A fence refused alone is left out and its note says why.
2. **Card.** First, before the single cards (which stay exactly as without it), so the step shows up to 4. Id `fence_all`, label "Fence all openings", or "Fence 2 of the 3 openings" when one was refused alone. Every fence as one action each, in the single cards' order; Now and After maps with every fence outlined. Change cost 3 per fence.
3. **Checks and bots.** The map with every fence is checked as one change (`check_change`, and the map area if an open edge is in it), then the bots play it once at re-test size on the step's seeds, in the same bot batch as the first single cards, so the bots start once (stub mode: the current playtest). Refused together, or more misses than the map now: no such card, and a note ("No fence for all openings at once: ...").
4. **After approval.** One layout version (stage `apply_fence`, option `fence_all`, note the label, cost 3 per fence); rules and playtest run again, then the scene: the step does not look again. Round history: "Openings: all fenced" ("2 of 3 fenced" when one was left out). An edit's pass offers the step again as before.

| # | Map | Cards | Result |
|---|-----|-------|--------|
| 1 | One gap (slanted) | 1 | No all-card |
| 2 | Two gaps (two-regions) | all-card, then 2 | Both fences, cost 6, played once; approving gives the covers the single cards give one by one, and the step asks nothing after |
| 3 | Paper sample: a gap and an open edge | all-card, then 2 | Both fences, cost 6; approved: one version, then the scene |
| 4 | Two gaps, X 3.7 m from the wider one | 1 | That fence is refused alone: no all-card, the note names it |
| 5 | Three openings, one refused alone | all-card, then 2 | "Fence 2 of the 3 openings", cost 6 |
| 6 | Each fence passes alone, refused together | 2 | Note "No fence for all openings at once: ..." |
| 7 | Together the map misses the goal more | 2 | Hidden, with a note |

## A border round every map (#414)

**Decision (user, 2026-11-30):** every map has a border; a map is never open into nothing. After #260's gap cards, code offers a low fence along every other open edge (no Luna, no prompt change, no recordings). Where no fence fits, the invisible barrier alone holds the edge. It sits here, not in [map-area.md](map-area.md), because it is the Openings step's cards and checks; the map area doesn't change. Code: `open_edges` in `app/rules/border.py`, `add_border` and `fence_cards` in `app/fixes/fences.py`, the barrier in `app/scene/build.py`, tall props in `app/scene/placement.py`; tests in `test_border.py`.

### The rule

1. **Open edge.** Where ground the markers walk to meets ground off the map with no wall between: the scene's bare edge ([scene-dressing.md](scene-dressing.md)), found with the walls alone (covers left out of the map area and the outside question too), so an approved fence changes nothing it finds. #260's open gaps keep their own cards, and a hole a gap's closing already shuts is the gap's: one hole, one card, one barrier (the scene also builds one barrier per gap, not one per closing end; two closings are one gap only when both their ends match, so two holes meeting at a wall's tip stay two). Everything else lies on the map area's box (the box round walls and markers; the sheet when there are no walls): a gap over 4 m, a missing side, no outline. Each connected stretch is one open edge.
2. **Where the fence goes.** On the map's edge as it is now: along the box, half a fence inside it (its centre line through the outermost wall end or marker; 0.2 m inside the sheet's edge when there are no walls), turning at the box's corners, on to the wall at each end of the stretch. With no wall on the edge it is one ring.
3. **The outline's free end.** A free wall end within 4 m of the fence's line (the map area's closing limit) is closed to it, square from the nearest side of the line, when the ground beyond is reached only round that end (a strip behind a slanted outline wall). The fence stops there and leaves the strip off; that ground stays on the map, but nobody walks there. A closing that alone shuts its strip, with no other open ground beside it, is an open edge of its own (wall end to line), so it gets its card and barrier too. Never into ground the user is asked about (`cut_off_ground`): their answer, or no answer yet, keeps it.
4. **Shape.** #260's fence: low cover, 0.398 m thick, 4 corners, one piece per straight run, any length. At a corner each piece runs on half a fence, so the corner is closed; the ends overlap the walls. 60 fences at 10 offsets within a cell and 6 slopes: none leaks on the walk grid.
5. **The map area doesn't change.** The fence stands on the edge the map area already draws. Rules and bots lose the fence's own cells and any strip left off. Taking the fence out in the editor gives the map back exactly. `add_border` (the line's points, and `ring`) is code-only, like `add_fence`; each piece carries `"fence": true`, like #260's.
6. **Checks.** A border fence that would change the map area (a piece standing in ground off the map draws it back in) is refused. Then as #260: `check_change` steps 2–6 (keep-out 4 m from spawns and X, no regression), then the bots once at 4000 rounds a side. A refused fence gets no card, and a fence that adds a miss is hidden; the note says why.
7. **Every open edge holds anyway.** The scene puts #259's invisible barrier on the fence's line on every open edge: fenced, kept open, refused, or after Stop. Tall props keep 3 m from that line, fenced or not, as from #260's gaps.
8. **Cards.** The same Openings step and question. The card that fences every opening comes first when there are two or more ([#530](#one-card-fences-every-opening-530); open edges count), then #260's gap cards. The open edges follow, longest first, each checked, filling the slots left up to 3; a refused one takes no slot. One card per open edge; a ring is one card. Label: "Add a 15.1 m low fence along the open edge at (15.4, 11.7), 14.4 m from spawn A", or "Add a 248.4 m low fence round the whole map". Change cost 3. "Keep the openings open" ends the step; the barriers hold. An edge gets no card only when it is sealed: no cell the markers walk to (walls and covers) reaches the box through it, as after an approved fence. A crate the user drew on the line leaves it its card while players still walk out past it.
9. **Edits and the outside question.** As #260: an edit's pass offers an open edge again if it has no fence. Answering "part of the map" behind a gap moves the open edge out to the box round that ground (case 11).

**Not in the eval log:** the reader, rules, map area and bots are unchanged. The tall-prop check gains the open edges' lines, but on the four samples none of 107 468 prop verdicts changes (a lamp and a crate every 0.5 m over each sheet): where the paper sample's edge is, its bare edge already kept tall props back. The scene adds barriers on the paper sample's top-left edge.

**Speed:** the closing search is the plain one: nearest wall end first, one walk per end with that closing shut. Two changes can't alter its answer, and a test runs it against the plain search on 300 random loose outlines (closings, walk and grid the same): a walk is a 4-connected labelling, the same areas as the move graph because a walk never cuts a corner; and a closing over ground nobody reaches isn't walked, since shutting cells off the walked ground can't cut any of it off. At the caps (250 × 250 m, 150 walls, 147 ends near the line) `open_edges` takes 0.4 s, against 6.3 s on the move graph and 2.0 s for the map's rules check; a timing test guards it. It is cached per layout, as the Openings step, the scene and the props each ask. (A first speed-up that labelled once with every closing shut differed on 49 of 300 random maps and was dropped.)

**Follow-ups:** fence the parts of an edge that fit (#418, built: [below](#the-parts-of-an-open-edge-that-fit-418)); rule 9 against an open edge (#419, built: [rules.md](rules.md#rule-9-against-an-open-map-edge-419)); grow the map round the markers when there is no outline (#416, done: at fully open sides only, [map-area.md](map-area.md#the-map-grows-at-fully-open-sides-416)); the box can shut a spawn into a corner (#417).

### Cases

Measured on 2026-11-30 on the samples and variants with walls removed (wall numbers as in the fixtures), with the rules engine, `check_change` and, for the bots, 4000 rounds a side on seeds 1550 and 2550. Bots were played on cases 1, 2, 3, 4 and 6 (with the definition's hand-drawn lines, within 0.2 m of the built ones): unchanged to 0.1 point. The paper markers see each other from the spawns, so there only case 4 says much. "Walk" is the ground the markers walk to. Rows 12 and 15 are given (15 by #260's routing test); the tests pin the rest but the bots.

| # | Map | Open edge | Card | Result |
|---|---|---|---|---|
| 1 | Paper sample: the 14.8 m top-left gap between wall 7's end (8.4, 12.4) and wall 0 (23.2, 11.7) | along the box top | (8.4, 12.2)–(8.4, 11.7)–(23, 11.7), after #260's 2.9 m gap card | Valid. Walk 1561 → 1554 m², rule 1's limit 41.4 → 40.5 m (fails as before), no rule flips |
| 2 | Paper without walls 0–1: a U open at the top | along the top | (8.6, 12.4)–(62.3, 12.4)–(62.3, 13.75), 6.1 m from B | Valid, walk 1592 → 1539 m². Straight end to end: refused, a new narrow passage beside cover 0 |
| 3 | Paper without walls 5–7: the left side missing | top-left and left | (12.4, 45.35)–(12.4, 11.7)–(23, 11.7) | Valid, walk 1506 → 1467 m². Straight end to end: 0.3 m from spawn A |
| 4 | The second sample without walls 4–5: the right side missing, ground round wall 6's end under the bottom wall | the right side and the strip | down the right side to the corner, 2.7 m along the bottom, closed 2.2 m to wall 6's end (57.1, 36.5) | Valid. Walk 1541 → 1452 m² (as drawn 1448), rule 1 fails → passes (limit 65.7 → 39.8 m, as drawn). Strictly along the box: 3.8 m from A |
| 5 | Paper without walls 3–4: the bottom missing, ground round wall 5's end behind the slanted left wall | the bottom and the strip; the top-left as case 1 | 2: along the bottom, up the left side, closed 1.6 m to wall 5's end (10, 43.9); case 1's | Valid. Rule 1's limit 59.5 → 41.4 m, as the paper sample drawn. Strictly along the box: a 1.2 m slit at wall 5's end |
| 6 | No walls (the second sample's covers and markers) | the sheet's edge | 1 ring, 248.4 m | Valid. Walk 3513 → 3389 m², rule 1's limit 58.8 → 57.9 m, no rule flips |
| 7 | Paper without walls 0, 1 and 7: arms of unequal length | top and upper left; the bottom strip | 2: the whole fence on each, 66.7 m and 55 m | Since #419 valid: the top passes cover 0 at 0.6 m and the bottom leaves a slit, but rule 9 counts both before too (3 → 3). Before #419: refused (rule 9, 1 → 2) |
| 8 | The second sample without walls 4–10 (no outline) | 2 stretches, split by walls touching the box (3 before #417 let B out of its corner) | 1: the top and upper left, 51.2 m; since #418 also the other, cut | The other, round the right and bottom (89.5 m), came 0.5 m from B and runs through spawn A: refused by the keep-out. Since #418 it is cut there: 70.5 m, open within 4 m of A and B |
| 8b | Paper without walls 0–7 (no outline) | 2 stretches | 1: the bottom and right, 48.8 m; since #418 also the top and left, cut | Valid, walk 931 → 891 m². The top and left: 2.5 m from A, refused, barrier only; since #418 cut at the keep-out (row 1 below) |
| 9 | The second sample as drawn, both planted maps | none | none | Closed outlines (the planted ones on the sheet's edge) |
| 10 | Paper sample as drawn | the 2.9 m gap and the top-left | 2: the gap first | After approving the gap's fence the step comes back with the edge (routing test) |
| 11 | Paper sample with the ground behind the 2.9 m gap answered "part of the map" | round that ground; the top-left | 2: round the kept ground, 86.7 m (since #419), then the top-left (case 1) | Round the kept ground: no closing into it; along the box, 86.7 m: since #419 valid, its card first (the slits under the slanted walls count before too, rule 9 3 → 3); before #419 refused (rule 9, 1 → 3) |
| 12 | Any open edge, the user keeps it open | | | The drawing stays; the barrier holds; asked again only after an edit |
| 13 | A cover already along the whole line (an approved fence) | | none | The edge and its barrier stay; no card |
| 14 | Paper, a tall lamp 2.5 m behind the top-left edge (16, 9.5) | | | Refused (`tall_near_opening`), fenced or not |
| 15 | Stop in round 2 | | none | No Openings step; the barriers hold every open edge |

## The parts of an open edge that fit (#418)

**Decision (user, 2026-12-01):** when a border fence comes within the keep-out of a spawn or X, the parts of the edge that fit are fenced. It comes after #419, so rule 9 counts a slit at the edge before and after alike, and only the keep-out is left to cut for. Code: `keep_out_holes`, `kept_runs` and `cut_label` in `app/fixes/fences.py`; tests in `test_border_cut.py`.

### The rule

1. **Cut at the keep-out (choice 1).** The fence is cut where it comes within 4 m of a spawn or X. A hole is only as long as the keep-out needs (the fence's middle line kept 4 m plus half its thickness from the marker), not fixed pieces of about 4 m. A marker near the half fence each piece runs on past a corner opens that corner too (a 2 mm hole, so neither piece runs on): a fuzz of 12 000 random edges and markers leaves no cut fence nearer than 4.009 m to a marker. The invisible barrier holds the holes either way.
2. **Leftovers.** A leftover run of any length is kept when it closes a wall end (it reaches an end of the edge that meets a wall), so the ground behind goes off the walk as the whole fence intends. Any other leftover under 1 m is dropped (`short_run_m`).
3. **One check.** The rest is checked once as a whole, with the same checks as a whole fence (`_keeps_the_map`, `check_change`, then the bots). If it passes it gets one card; if not, no card, and the barrier alone holds the edge, as before. Rule checks never choose what to cut (choice 2).
4. **Card (choice 3).** Shown even when a rule is worse than with the whole fence: validation compares with the map now, so it is never worse than that. Label: "Add 34.5 m of low fence along the 48.1 m open edge at (25.9, 17.2), 11.7 m from spawn A; open within 4 m of spawn A and B". A card is hidden only when the bots count one more miss, as for #414.
5. **Smallest card (choice 4).** No card when less than 4 m of fence is left (`min_cut_m`); the note says so.
6. **The action.** `add_border` with `holes`: (from, to) in metres along the edge's line. Each run between holes is a fence of its own, run on half a fence past a corner as before; its ends at a hole are not. Left out of the card's JSON when there are none, so whole fences' cards are as before.
7. **Once approved.** The holes still let the markers walk out, so the edge stays open. A cut fence whose pieces are all on the map already gets no card again.

### Cases

Measured on 2026-12-01 with #419, the rules engine and `check_change` (bots not played; the tests use the stub mode). Cases 7 and 11 of #414 get their whole fence since #419.

| # | Map | Before | After | Why |
|---|---|---|---|---|
| 1 | #414 case 8b, top-left edge (48.1 m; passes spawn A at 2.5 m and B at 1.3 m) | Refused: keep-out | 1 card: 34.5 m in 2 runs, open on the left side at y 22.7–29.1 (beside A) and from x 42.8 to the end (beside B). Walk 931 → 838 m² | The 1.6 m run that closes wall 17's end is kept. The fence keeps 4.08 m from A and 4.14 m from B (the draft's 34.3 m cut a little more) |
| 2 | #414 case 7, both edges | Refused: rule 9, 1 → 2 | The whole fence, 1 card per edge, nothing cut | #419: rule 9 3 → 3 |
| 3 | #414 case 11, 86.7 m edge | Refused: rule 9, 1 → 3 | The whole fence | #419: rule 9 3 → 3 |
| 4 | #414 case 5 | Valid: the whole fence | Unchanged | Nothing to cut |
| 5 | #414 case 8 (digital without walls 4–10), the 89.5 m edge round the right and bottom | Refused: keep-out | 1 card: 70.5 m, open within 4 m of spawn A and B | The draft expected no card while spawn B couldn't walk to X; #417 fixed that, so the cut passes |
| 6 | A U open at the top, A 3.5 m and B 3.5 m below the line, 5.3 m apart | – | The 0.5 m run at the left wall's end is kept, the 0.6 m run between the two holes is dropped | Choice 1's leftovers (test) |
| 7 | A ring (no walls) with A 2.3 m from its first corner | – | The hole runs across the ring's start; 2 runs, both ways round | Test |
| 8 | Less than 4 m left (a small corner map, all three markers near the edge) | – | No card; note "less than 4 m of it stays 4 m from each spawn and X" | Choice 4 (test) |
| 9 | #260's corner door at 110° (test outline), its open edge | 1 card, the whole 78 m fence | Unchanged | Since #416 the box grows 4.2 m past B, so nothing comes within the keep-out (before #416 it was cut at B: 61.2 of 69.6 m). The gap's own fence is still refused (rule 1) |
| 10 | A spawn 4.205 m from the line: the whole fence's face 4.006 m away | Valid, whole | Valid, whole | Cut only when the whole fence breaks the keep-out, as validation measures it (test) |
| 11 | A corner the fence turns at, spawn A 4.24 m from it on the outside of the turn | – | The corner is opened; the fence keeps 4.1 m from A | Before, the half fence past the corner came 3.96 m from A and validation refused the card (test) |
| 12 | A slanted edge, A 2 m off its line | – | One hole of 2·√(4.209² − 2²) = 7.4 m | Test |
| 13 | A, B and X each within 4 m of an edge | – | Three holes; label "…; open within 4 m of spawn A, B and X" | Test |

The draft's measurements behind choices 2 and 3 (2026-11-30, before #419; not tests):

| # | Map | Result | Why it mattered |
|---|---|---|---|
| D1 | Case 7's top edge before #419, holes tried one at a time | No hole order tracks the problem: each 4 m piece passes alone. Dropping the 2 pieces beside cover 0 gives a valid 58.9 m fence; so does dropping one piece 14 m away (x 34.6–38.6): the 0.6 m slit is still there, but rule 9 stops counting it. On the bottom edge every single hole is refused | Choice 2: never cut for a rule check; build after #419 |
| D2 | One 4 m hole at every place on #414 cases 2, 3, 7, 11, 8b, against rule 1 | Never worse than no fence: past the line is off the map, so a hole only gives back what the fence takes. Lowest share with a hole against none: 46.5 vs 46.5% (case 2), 27.5 vs 27.4% (case 7), 42.9 vs 42.9% (case 8b) | Choice 3: a card with holes is never worse than the map now |
| D3 | A cut that removes a closing to a wall end (#414 case 5's strip behind the slanted wall) | The strip stays on the map, as with no fence: worse than the whole fence (rule 1 45.5% → 31.7%), the same as now | Choice 3: validation compares with the map now, so the card is allowed |

## No gap fence at a closing a border fence made (#451)

**Decided by Claude on the user's behalf (user away), 2026-12-05: the recommended rule and choice 1.**

**Cause.** The gaps were read on the walk grid of the layout *with* its approved fences. A border fence's cells can seal a pocket that only ground nobody else reaches leads into; that pocket then reads as off the map, and a closing beside it becomes an "open gap". `_keeps_the_map` doesn't catch it: it compares the map areas on the grid *before* the fence. On `loose(59)` (`test_border_reference.py`) the 3.7 m fence from wall 3's free end up to the box seals the wedge between walls 3 and 4, and the 1.6 m closing from wall 4's free end (35.13, 5.22) to wall 3 (34.02, 6.42) got its own card, a fence nobody needs. The scene put a barrier across it too, while rule 9 reads its lines without fences ([rules.md](rules.md#rule-9-against-an-open-map-edge-419)).

**Rule.** A gap gets a card only when it is an open gap both on the map as it is and on the map with every approved fence (`fence: true`) taken out, the way rule 9 reads its lines. It can only take cards away: a layout without approved fences is unchanged. It keys on the fence flag; covers the user drew are their drawing and read as they are (row 9). A gap with a cover in or on its closing still gets none, as before. The scene's barriers, the check report's `barriers` and the scene's tall-prop check (`near_gap`) drop such a closing the same way, so the scene, the preview and rule 9 agree on it.

Code: `standing` and `scene_barriers` in `app/fixes/fence_gaps.py`, used by `_openings` (the Openings step's cards), `scene_spec`, `check_layout` and `Placement`. Not `app/rules/border.py`: `barrier_lines` keeps reading the layout it is given. Tests: `test_fence_made_closing.py`.

**Alternatives rejected.**
- *The gaps read on the map without fences alone.* It catches seed 59 too, but it also offers a card main doesn't: when an approved gap fence is dragged outward into the ground behind, the map area takes that ground back onto the map ([editor-runs.md](editor-runs.md#approved-fences-and-outside-answers-413) F3b) and the fence-free reading offers a fence across the gap again (row 10). So both readings are required.
- *A gap whose end is a border fence's end.* It misses the named case (the closing's ends are 1.38 m and 2.49 m from the fence) and would drop a real gap that ends at a fence.
- *Refuse a border fence that changes the map area on its own grid.* On the sweep it refuses exactly one of 392 border fences, seed 59's 3.7 m fence: a fence the map wants, refused to avoid a card nobody needs.
- *Only a gap that the markers walk up to (covers count).* It reads the map differently from rule 9 and the scene, and would change cards on maps where the user drew the cover.

**Cases** (the stub play: no bots, no model calls; "Fence all" is the step's first card). Rows 1 to 4, 8, 9 and 10 are tests in `test_fence_made_closing.py`.

| # | Drawing | Cards on main | Proposed cards | Why |
|---|---|---|---|---|
| 1 | Seed 59 as drawn (3.9 m gap at the right, edges of 29 m and 3.7 m at the top) | Fence all, 3.9 m gap, 29 m edge, 3.7 m edge | the same | No fence yet |
| 2 | Seed 59, the 3.7 m edge fenced | Fence all (3), 3.9 m gap, **1.6 m gap**, 29 m edge | Fence all (2), 3.9 m gap, 29 m edge | The 1.6 m closing only exists because that fence sealed the wedge |
| 3 | Seed 59, the 29 m edge fenced | Fence all, 3.9 m gap, 3.7 m edge | the same | That fence makes no closing |
| 4 | Seed 59, the gap fence approved first, then the 3.7 m edge | Fence all (2), **1.6 m gap**, 29 m edge | 29 m edge | The fenced gap stays without a card; the made closing goes too, and with it the all-card (one fence left) |
| 5 | Seed 59, the 3.7 m edge, then the 3.9 m gap | Fence all (2), **1.6 m gap**, 29 m edge | 29 m edge | As row 4 |
| 6 | Paper sample, the top-left edge fenced first | 2.9 m gap | the same | A real gap beside nothing the fence made |
| 7 | Paper sample, the gap fenced, then the edge | none | none | Both fenced |
| 8 | `loose(27)`: the 3.7 m gap fenced, then the 14.3 m top edge; a real 2 m gap at (20.3, 6.5), 0.19 m from that fence | 2 m gap | the same | A real gap beside a border fence keeps its card: it is there without the fence too. The 2.1 m gap from the same wall end gets no card on either reading, because the fence's corner sits on its closing (#260's "a cover touches the closing"). The barrier still holds it. That is a question for #260's rule, not this one |
| 9 | Seed 59, a crate the user drew where the 3.7 m fence goes (no `fence` flag) | Fence all, 3.9 m gap, 1.6 m gap, 29 m edge | the same | The rule keys on approved fences only; the user's crate is their drawing |
| 10 | #260's slanted outline (3.2 m gap called outside): its approved fence dragged 1 m outward in the editor (flag kept), so 221 cells come back onto the map | none | none | The gap isn't open on the map as it is. The fence-free reading alone would offer the 3.2 m card again |

Scene barriers on row 2: main added one across (35.13, 5.22)–(34.02, 6.42); now the scene keeps the 4 lines of the map as drawn, the same as rule 9's. On row 10 the scene keeps main's lines (no barrier across the gap) while rule 9 reads one there; that mismatch was already on main and is not part of this rule. Row 8's 2.1 m gap, hidden by the fence's corner on its closing, is #671.

**What changed.** A sweep of the 4 samples, every layout fixture, #260's slanted outline and the 301 maps of `test_border_reference.py`, each as drawn, after each single card and after each second card (1631 maps, 1319 with an approved fence), main's cards against the branch's. Only seed 59 changes: 5 maps, the 3.7 m edge fenced alone, after the gap, after the 29 m edge, and the two orders of the 29 m and 3.7 m edges (rows 2, 4, 5), each losing the 1.6 m card and nothing else. The barrier lines differ on 6 maps, all seed 59, always by that one closing (the sixth is main's own state after its 1.6 m card). No layout fixture has an approved fence, so every recorded run and sample is unchanged and nothing needs re-recording. Luna isn't part of the Openings step either way.

## The camping-spot screen is checked before it is suggested (#334)

**Decision (user, 2026-12-01, the recommended option for each open choice):** the map text never suggests a screen that validation refuses. Code: `_Screens` and `_run_ons` in `app/fixes/describe.py`; tests in `test_fix_describe.py`. No prompt change.

### The rule

1. **Check.** Code draws the suggested screen straight into the layout as walls, at any length (it isn't an action, so the 1–12 m limit doesn't apply), with its points rounded to 0.1 m as printed, and runs validation's `check_change` on it (keep-out 4 m from spawns and X, no regression of a must rule, both spawns still walk to X). So a screen that adds a narrow passage (rule 9) or shuts ground in is refused, and so is one that takes the layout past its 150 walls, as the `add_wall` actions would be. Distance alone is not used: it would also change screens that add no passage.
2. **Run on.** If it is refused, each end that leaves a gap rule 9 calls narrow (0.5 to under 2.0 m, rounded to 0.1 m, from the screen's 0.2 m end cap to a wall's face, a cover's edge or an open edge's line, as rule 9 sees them) runs on to the nearest such obstacle. Straight on when the line continued meets it (to the wall's centre line, the cover's edge or the edge's line), at any distance within the 12 m cap; otherwise, or when straight on is refused, with a second piece to its nearest point. A second piece shorter than a wall may be (`add_wall.min_length_m`, 1 m) is not offered: Luna couldn't build it as a wall. The choices are checked straight on first; the first that passes is shown.
3. **Fallback.** Run on longer than a wall may be (12 m): the text says "move a spawn, or use several walls", as it does for any screen over 12 m. Still refused, or no end to run on: "a screen there would leave a narrow passage or be refused by validation: move a spawn". Shortening the screen to keep 2 m is not offered: it no longer hides the spots.
4. **Text.** A screen that passes as given reads as before. A run-on one gives its new points; with a second piece: "a screen from (a) to (b), then to (c) (L m in 2 straight pieces, 5 m from it)".

**Open edges** (#419): rule 9 counts a slit to an open edge, so validation refuses it, and the run-on looks at the same obstacles as rule 9 (the barrier lines added as walls): the screen runs on to the edge's line.

**Cost:** the rules results the caller passes in (the round's own) stand in for the check before, when they hold every rule; otherwise they are computed once per map text.

**Three-piece screens are accepted (#448, user, 2026-12-02).** A screen with a run-on piece at each end is three add_wall actions, all of a proposal's `max_actions = 3`. Measured on 1104 maps (the 4 samples as drawn, each sample with 150 random spawn placements, 500 random maps), 686 camping screens were shown: 643 (93.7 %) in one piece, 33 (4.8 %) in two, 10 (1.5 %) in three; the three-piece ones are in 0.9 % of the maps, and none is in a sample as drawn or in a recorded fix run (16 map texts, 2 different screens, both one piece). None of the 10 had a passing two-piece screen, so preferring one bend would change nothing. A three-piece screen takes one proposal's three actions, not the whole round: each round still has several proposals. The map text is unchanged.

### Cases

Measured on 2026-11-30 and 2026-12-01 with `check` and `check_change`. The tests cover rows 1–3 and 5–12.

| # | Map, screen | Rule 3 | Rule 9 | Validation | Shown |
|---|---|---|---|---|---|
| 1 | Paper after round 1 (B at (57, 24)): the old screen (23.1, 22.6)–(23.1, 29.1), 6.5 m, as a wall / as a 1 × 6 m full cover | 1.9 → 5.3 / 5.1 s, passes | 1 → 2: a 1.0 m slit at (23.0, 29.8) to wall 16 | Refused | Not as it is |
| 2 | **Run on to wall 16:** (23.1, 22.6)–(23.1, 30.5), 7.9 m, as a wall | → 5.3 s, passes | 1 → 1 | Valid | **This screen**, "longer than a cover's 6 m" |
| 3 | The same line as two 1 × 4 m full covers | → 5.4 s, passes | 1 → 1 | Valid | Works as cover too |
| 4 | Shortened to keep 2 m (ends at y 28.0: 2.1 m), or shifted 1 m up | → 4.1–4.3 s, fails | 1 → 1 at 2.1 m; 1 → 2 otherwise | Valid at 2.1 m, else refused | Not offered: it doesn't fix rule 3 |
| 5 | Paper as drawn, spawn B's 11 m screen (43.1, 25.2)–(40.6, 14.5) | 0 → 1.5 s, fails | 1 → 3: slits to wall 0 and wall 12 | Refused | Straight on to wall 0 at (40.1, 12.3), a second piece to wall 12 at (41.7, 26.0): 14.9 m, over 12 m: "move a spawn, or use several walls" |
| 6 | Paper with A at (13, 34) (the recorded runs before #334's re-record): A's 0.8 m and B's 4.8 m screens | still fail | 1 → 1 | Valid | Unchanged |
| 7 | Run-on refused: 2.3 m from X; or it shuts spawn A in (40 × 40 box) | – | – | Refused | "move a spawn" |
| 8 | A U open below (40 × 40), screen (20, 20)–(20, 28), 1.6 m from the open edge's line at y 30 | – | +1 | Refused | Runs on to the line: (20, 20)–(20, 30) |
| 9 | A slit of exactly 2.0 m / 1.9 m (40 × 40 box) | – | no change / +1 | Valid / refused | Kept / runs on to the wall |
| 10 | Box with a slanted wall (10, 25)–(30, 33), screen (20, 20)–(20, 26.5) | – | +1 | Refused | Straight on to (20, 29), 9 m (not bent to the wall's nearest point) |
| 11 | Box, wall (20.9, 27)–(34, 27) beside the screen's end (20, 27) | – | +1 | Refused | The second piece would be 0.9 m: "move a spawn" |
| 12 | Box with a full cover: ahead (x 18–22) / beside (x 21–24), y 27.5–28.8 | – | +1 | Refused | Straight on to its edge (20, 27.5) / bent to its corner (21, 27.5), both pieces valid as `add_wall`. An end inside a cover leaves no slit to it |

## A refused spot snaps to the nearest valid one (#505)

**Decision (user, 2026-12-02):** Luna kept proposing spots that validation refuses, although the prompt states the limits. Code now moves such a spot to the nearest one validation accepts, within 3 m (`snap_max_m` in `[validation]`), and the card says so. There is no prompt change. Moves over the cap are left to `rule_check` (#511). Code: `app/fixes/snap.py`, called by `BotRound.test`. Tests: `test_fix_snap.py`. Measured in phase 1 on the recorded runs: of 14 refusals, 11 broke clearance, cover, keep-out or the move cap, and for 7 of them Luna had run `rule_check` on that spot and got a clean reply.

### The rule

1. **When.** Only a refusal for a moved spawn or X that stands on a wall or cover, or is under 2 m from one, or for a new cover or wall under 4 m from a spawn or X. Never for the move cap, off the map, ground called outside, a moved or resized existing cover, a rule made worse, or anything else. An accepted proposal is never changed.
2. **Nearest valid spot.** The refused action moves as a whole: a spawn's or X's `to`, a new cover's centre or points, both ends of a new wall. Sizes and directions stay as asked. Shifts go on a 0.1 m grid, nearest first, ties by y then x, up to 3 m. The first shift wins when the whole proposal passes all of validation, rules included: the spot that only clears 4 m may make rule 9 worse. When two actions are refused (both spawns), each moves in turn. The other actions stay as asked.
3. **Not behind a wall.** The walk from the asked spot to the snapped one is at most 1.5 × the straight line + 1 m. A spot inside a cover walks from the nearest open cell.
4. **Same aim.** The snapped proposal fails exactly the same must rules as the proposal as asked (applied without validation).
5. **Variants.** The snapped proposal is version 0. Its usual variants play only if they pass guards 2–4 too, measured against the action as Luna asked it: the element at most 3 m from the spot asked, no wall between, the same failing must rules. So a spawn snapped 2.7 m off a cover doesn't also play 1 m further on (3.7 m).
6. **The card** adds what code moved: the element's whole shift from the spot asked, in the snap's words, e.g. "Move spawn B 11.3 m right and 4 m down (2.7 m off cover 1, to keep 2 m clear)". A variant's own change shows in its action, not in the note: a wall made 1 m longer still reads "0.2 m away from spawn B", because a wall's shift is the smaller of its two ends' moves. A variant that moves a spawn 1 m on reads its total, e.g. "2.9 m off cover 1". The second call's earlier results show the actions as played.
7. **Limits, counted, never timed,** so a busy machine snaps exactly as a quiet one and the recorded runs replay. Per refused action at most 50 spots are checked without the rules and 8 with them (`snap_spot_checks`, `snap_rule_runs`). A round's searches share 16 rules checks across both calls (`snap_round_rule_runs`). The recorded snaps needed at most 4 per action and 4 per round. Past a limit the proposal is refused as today, with validation's reason. The snap's own reason, for logs and tests, is "no valid spot found within the search budget".
8. **No snap on a large map** (100,000 cells or more, where validation moves to the bots' pool): a refused proposal is refused as today. One rules check there can take 12.5 s, so no search fits the 40 s a round's bot work may take. Valid proposals and their variants are validated in the pool as before.

A proposal that can't be snapped is refused with validation's reason, as before.

**Cost at the size caps (2026-12-02, load 6 to 14, not a quiet machine).** One fix round's bot work as `BotRound` plays it: 2 calls of 3 spawn B moves (in each call 1 or 2 of them 0.6 to 1.9 m from a wall, so refused for clearance), 1000 rounds per side, then the 3 re-tests at 4000. Both maps are large, so with rule 8 snap-on equals snap-off by construction. The measurements that led to the rule, with an earlier version that snapped there inside a 5 s time budget:
- *at_the_caps* (250 m, 150 crossing 80 m walls): 1.8 → 6.5 s. No move there passes validation, so nothing is played, and every search stopped at the time budget.
- *slowest_at_the_caps* (the band): 55.7 → 71.6 s. Two spots snapped, 0.1 and 0.2 m off wall 3. Their search took 13.5 s, one rules check of 12.5 s; the rest was the two snapped proposals played as options. This map is over the 40 s even without the snap.

A time budget would make the result depend on the machine, so large maps don't snap at all. Measured again with rule 8: *at_the_caps* 1.8 s, the same as snap-off.

The paper sample's recorded snaps take 0.25 s each (the cover beside X 0.7 s).


### Cases

| Case | Source | Proposed → nearest valid | Snap? | Why |
|---|---|---|---|---|
| Spawn B 1.45 m from wall 8 | paper round 1, recorded | (57.5, 29.5) → (57.5, 30.1), 0.6 m | yes | short, same room, same rules |
| Spawn B on cover 1 (alone, or with A at (13, 40)) | paper round 1, recorded | (58, 20) → (58, 22.7), 2.7 m | yes | walk 1.7 m; same rules; A stays as asked |
| X 0.33 m from wall 14 | paper round 2, recorded | (36, 32) → (36, 33.7), 1.7 m | yes | same rules |
| New full cover 2.11 m from X | paper round 3, recorded | centre (46, 26) → 2.02 m | yes | the 1.93 m spot clears X but makes rule 9 worse |
| New wall 3.82 m from spawn B | paper round 4, recorded | 0.2 m down | yes | same rules |
| Spawn A 1.2 m from wall 19, nearly at the cap | paper round 1, recorded | (17, 41.5) → (13.7, 41.2), 3.31 m | no | over 3 m; with B too, the same |
| X moved 24 m, cap 12 m | X near B round 2, recorded | – | no | move cap |
| X makes rule 5 worse | paper round 2, recorded | – | no | a rule made worse |
| Spawn A 0.57 m from a wall | constructed, paper | (19, 31) → (19, 28), 3 m | no | behind the wall: walk 10.1 m |
| Spawn B 1.5 m from a wall | constructed, paper | (57, 17) → (54.7, 15.4), 2.8 m | no | rules [3, 9] → [1, 2, 3, 9] |
| Spawn A on ground called outside | constructed, paper | – | no | ground called outside |
| Spawn B on wall 11 at (39, 26.1) | constructed, paper | – | no | nothing valid within 3 m |

**On the recordings (replay):** paper refusals 11 → 5 (spawn A over 3 m from a valid spot, alone and with B, and 3 rules made worse); X near B 3 → 3 (move cap); no cover on A 0 → 0. The 43 accepted proposals are unchanged. The paper run's second request of round 1 changes, so the run needs re-recording, about $0.033, after the user's OK. Until then its recorded-run test and the end-to-end test are marked as expected to fail.

## `rule_check` names the limit a proposal breaks (#511)

**Decision (2026-12-02; the user chose the tool reporting validation's own reason with no hint, the name `breaks` came out of review):** `rule_check` replied clean to spots that validation then refused (7 of the 11 refusals in the recorded runs had been checked first). Its reply now adds a `breaks` line, validation's own one-line reason, when the checked actions break a spot limit: on or under 2 m from a wall or cover, a new cover or wall under 4 m from a spawn or X, a move over the cap (also off the map and the `outside` answers). It reads the first reason validation gives (`check_spots` on the map the questions were asked on), so the tool and a later refusal say the same words. **Why `breaks`, not `refused`:** the round may still move a spot that is close enough ([snap](#a-refused-spot-snaps-to-the-nearest-valid-one-505)), so the proposal is not always refused; on the paper run 3 of 4 spot cases snap. The line states a fact that holds either way: this is the limit the spot breaks. A spot that is the wrong one, or too far to snap, is refused. No hint, no nearest spot and no snapping in the tool. The reply is otherwise unchanged and the tool's description text too. A rule made worse is still shown by the rules in the reply, not as `breaks`. Code: `FixTools.rule_check`. Tests: `test_fix_tools.py`, and `asked` reaching the tool in `test_fix_propose.py` and `test_fix_round.py`.

**On the recordings (replay, re-recorded 2026-12-02):** 10 of the paper run's 26 `rule_check` replies and 2 of X near B's 15 carry `breaks`, none of no cover on A's 37. Validation then refuses 0 proposals in all three runs (paper 5 → 0, X near B 3 → 0). Only 3 recordings changed ([fix runs](../evals/fix-runs.md)).

## A share near the fair line says borderline (#587)

**Decision (user, 2026-12-03; reopens #323's "no third verdict" and #402 row 8 for the label only):** the UI draws the likely range, and a live card promised "Fair" where the re-test after approval said unfair. So a share near the band says **borderline**, and nothing else changes: the goal check, misses, ranking, "improves", the fence "hidden when more misses" test and the 35/65% far line stay on the point estimate. The map text Luna reads is not changed, so recorded runs replay unchanged at $0. Code: `is_borderline` and `is_borderline_bar` next to `is_fair` in `app/agent/playtest_stage.py`; the flag goes out with the playtest, the cards and the rule 12 message; the frontend only shows it.

### The rule

- A **bar** (team A's share as laid out, or with the sides swapped) is borderline when its likely range, the 95% range the bar draws, holds 45% or 55%. A range edge exactly on 45% or 55% counts.
- A **play** is borderline when another playtest could flip its verdict. A fair play: either bar is borderline. An unfair play: every out-of-band bar is borderline, so none is clearly out. The pooled share lies between the two bars and is not drawn, so the two bars decide.
- Only plays of **4000 rounds per side** get the label (`BORDERLINE_ROUNDS`): the playtest, the re-test and the fence plays. At 1000 per side (screening) the range is about ±3.1 points, so nearly every option near the band would be borderline. A capped play that played fewer rounds gets none.
- No range, or no decided round on a side: no label.

### What it shows

| Where | Now | After |
|---|---|---|
| Bar word (Bots sheet, Playtest stage panel, cards) | Fair / Leans A / Leans B | **Borderline** on a borderline bar; number, range and dot stay |
| "Bots say" | fair / leans B | fair (borderline) / leans B (borderline) |
| Rule 12 chip on a card | Fixes 12 | Fixes 12, marked borderline; hover: "Fair on this test, but sides swapped could be 44.7%: another playtest may say unfair" |
| Rule 12 message when it fails | the bots find it unfair: team A wins 44.9% ... | the bots find it unfair, but borderline: team A wins 44.9% ... |
| Goal check, misses, ranking, "improves", fence hiding, far line | point estimate | unchanged |

### Cases

Ranges at 4000 per side; rows 4, 5, 7 and 8 use given numbers, not measured ones. These are the table of `test_borderline.py`.

| # | Play | Now | After |
|---|---|---|---|
| 1 | Live card, whiteboard round 3: sides swapped 46.2% (44.7-47.8), the other shares in band | Fair, Fixes 12 | Borderline bar, chip "12 borderline", the card stays where it was |
| 2 | Re-test after that approval: sides swapped 44.9% (43.4-46.5) | Leans B, rule 12 fails | Borderline bar, "leans B (borderline)". Still one miss, next round as before |
| 3 | Paper recorded run, round 3 approved: 53.3 / 46.2 / 53.5%, swapped range about 44.7-47.7 | Fair, goal met | Goal still met, scene built; "fair (borderline)" |
| 4 | 54.2% (52.6-55.7) | Fair | Borderline |
| 5 | Range exactly touches an edge: 46.5% (45.0-48.0) | Fair | Borderline |
| 6 | Just clear: 46.7% (45.2-48.2) | Fair | Fair. Limit: another playtest still says unfair about 1 time in 15 (row 1's 46.2%: about 1 in 7) |
| 7 | Clearly out: 43.0% (41.5-44.5) | Leans B | Leans B, not borderline |
| 8 | Near the far line: 35.3% (33.8-36.8) | Unfair, one miss | Same: the label is only about the 45-55 band |
| 9 | Screening play, 1000 per side: 47.0% (43.9-50.1) | Ranked by the point estimate | Same, no label |
| 10 | No decided round (all timed out) | "not measured", far | Same: no range, no label |

Also in the tests: one out-of-band bar clearly out and the other borderline is not borderline; both out-of-band bars borderline is.

Rejected: a clear card ranked before a borderline one (changes which card comes first, so recorded runs could approve another card), and counting a borderline fair play as one miss (reverses #323, makes the goal harder to reach and costs more Luna spend). A borderline card can still rank first by cost (row 1).

## The panel says what the agent is doing (#585)

**Decision (2026-12-03):** while a round works, the `propose_fixes` progress events carry a `line` (null when none): a plain-words line built by code, no model call and no model text. Lines come from the agent's tool calls (`Checking: shrink the cover in the top left to 60%`, `Checking: can near spawn A see the top right?`), a request starting (`Asking the agent for ideas: waiting for its answer (usually 10 to 60 s)`), each idea the agent returns (`Idea: move spawn B 4 m up`) and the bots' counts after each finished part of an option (`Bots playing 3 options · 2,000 of 6,000 rounds` when the options play side by side, as they do with more than one worker; `Bots playing option 2 of 3 · …` only when they go one after another). The panel keeps the newest four and marks the last; the line that stays shows how many seconds it has been there. The bar keeps real counts: the ideas steps now fill with the tool calls used (of the cap), the bots steps with finished options. Code: `app/fixes/steps.py`, `propose(on_step=)`, `run_fix_round`.

**Place rule:** a point is "near spawn A/B or X" within 6 m of one, else the ninth of the map it is in (3 x 3 over the map size, y down): top left, top, top right, left, the middle, right, bottom left, bottom, bottom right. Covers and walls are named by their centre's place, never by index; an index not on the map reads "a cover" or "a wall". A bad or unknown tool call gets a generic line.

| Case | Line |
|---|---|
| (5, 5) on 80 x 60 m | the top left |
| (30, 35) | the middle |
| (18, 25), spawn A at (18.1, 25.9) | near spawn A |
| shrink cover 0 (centre in the top left) to 60% | shrink the cover in the top left to 60% |
| move spawn B from (46.7, 18.7) to (46.7, 14.7) | move spawn B 4 m up |
| remove cover 9 on a map with 2 | remove a cover |
| `rule_check` with unreadable JSON | Checking one of the agent's ideas against the rules |

**Limit (accepted):** a single model request (12 to 70 s) can't be split into steps, so its line says plainly that the agent is being waited for and how long that usually takes, and the seconds beside the newest line show it is alive. This is the only gap longer than about 15 s; the bots now report after each finished part of an option (idle workers split an option's seeds into parts), so the testing and re-test counts move more often than once per option. The line and the event's `option` name no single option while they play side by side. A stop met inside a model call is held until the call's answer is kept, so no paid answer is lost. A rerun that reuses a kept answer says so.

**The seconds counter** counts from when the newest line reached this browser (the client's own clock, reset on each new line), never from an event's age: a page opened or refreshed mid-round replays the older events at once and starts at 0 s.

## Options that differ only in the amount and play the same make one card (#588)

**Why:** in a live run on the whiteboard sample, round 3 showed "Shrink cover 2 to 50%", "to 75%" and "to 80%" with the same numbers to the last digit. Each shrink is applied: the three After maps differ, and the mini map draws each one's own (cover 2 is 1.3, 1.9 and 2.0 m wide, a few pixels apart on an 80 m map). The bots play them the same because low cover 2 stands behind X, away from every lane: then no bot came within 5 m of its centre, and the map with cover 2 removed played the same rounds (since the spread, [#647](#x-and-the-spawns-spread-05-m-a-play-on-the-edge-says-borderline-647), removing it changes the rounds; the three shrinks still play the same). Every option of a round plays on the same seeds, so the three re-tests (seed 1350, 4000 rounds per side) are identical; replaying them gave the live run's numbers (52.9% / 46.2%), with the spread 52.5% / 46.9%. The shrink has no bug. Since the flankers mix two routes ([#654](bots.md#flankers-mix-two-distinct-routes-2026-12-04-648)), A's second route runs past cover 2, so its shrinks no longer play alike; the cases below use low cover 3, whose shrinks to 80%, 82% and 85% still play the same (re-test 56.2% / 42.8%).

**Rule (2026-12-03):** before the cards are made, a re-tested option is dropped when an earlier one in rank order changes the same things (the same action kinds on the same cover, wall or spawn, in the same order) by another amount, and has exactly the same bot results (every number of the play), failing must rules count, change cost to 2 decimals, as the card shows it, and fixed rules. The first in rank order stays, so the top card never changes. A new cover or wall has no target, so two of them differ only in where and how big. Code: `distinct` in `app/fixes/cards.py`, called where `run_fix_round` makes the cards.

### Cases

| # | Options | Same play, cost, fixes? | Cards |
|---|---|---|---|
| D1 | Shrink cover 3 to 80%, 82%, 85% (whiteboard round 3; the live run's cover 2 to 50%, 75%, 80% before #654) | yes | one: the first in rank order |
| D2 | Shrink cover 3 to 80% and 82% | play differs in any number | two |
| D3 | Shrink cover 3 and move cover 3 | yes | two: different actions |
| D4 | Shrink cover 3 and shrink cover 2 | yes | two: different covers |
| D5 | Shrink cover 3 to 80% and 82% | cost or failing count differs | two |
| D6 | Shrink cover 3 to 80% and 82% | the fixed rules differ | two |
| D7 | Spawn B 6 m right, and 5.9 m right and 1 m down | yes (costs 2.5 and 2.496: 2.5 to 2 decimals, as the card shows it) | one: the one ranked first |

Follow-up: [#589](#options-that-make-the-same-change-by-a-close-amount-are-one-card-589): near-duplicates merge before the re-test, so the freed place goes to the next idea. This exact-equal merge stays as the last step, on the re-tested options.

## Options that make the same change by a close amount are one card (#589)

**Why:** the live walkthrough (whiteboard sample) showed round 2 with three X moves of 1.9-2.5 m right and about 2.1 m up, and round 3 with three shrinks of one cover. Near-identical options are not a choice, and they used all three re-test places.

**Decision (2026-12-03, confirmed by the user):** merge **before the re-test**, with the thresholds below. No model call: Luna's requests do not change, because the merge runs after both calls.

**Rule.** Two options are **near-duplicates** when they make the same kinds of change to the same things and every pair of changes is close. "The same things" means the same spawn, X, cover or wall, with the same number of actions, paired in any order. Close means:
- a moved spawn, X or cover ends within **1.5 m** of the other;
- one cover is resized the same way (both shrink, or both grow);
- a cover gets the same new height;
- new covers have the same height, centres within 1.5 m and sides within **1 m**;
- new walls have both ends within 1.5 m (either way round);
- one wall is shortened at the same end, by any amount;
- gaps in one wall have centres within 1.5 m and widths within 1 m;
- the same cover or wall is removed.

Options are compared as their cards would show them: the best version of each proposal, after snap. Going down the first-play ranking, an option is kept unless it is a near-duplicate of one already **kept**; the better-ranked one stays, and the next distinct proposal takes the re-test place. Chains are not merged: with X at P, P + 1.2 m and P + 2.4 m, the middle one is dropped and the third is compared with P only (2.4 m away), so it stays. Still 1-3 cards: the best option is always kept, so a round with only near-duplicates shows one card, never none.

Numbers are in `[near]` of `config/fix_rounds.toml`, absolute metres, not a share of the map: rules and bots read metres (2 m clearance, 4 m keep-out) whether the map is 50 m or 250 m. 1.5 m comes from the variants: a version 1 m off is already "the same proposal", and 1.5 m also catches one proposal's variant landing near another's.

Code: `near_duplicate` in `app/fixes/near.py`, used by `BotRound.best`. The exact-equal merge of #588 stays and still runs on the re-tested options.

### Cases

| # | Options, best ranked first | Cards |
|---|---|---|
| 1 | Round 2: move X (1.9 right, 2.1 up), (1.9, 2.2), (2.5, 2.1); ends 0.1-0.6 m apart | one (the first); the other two places go to the next distinct X moves, if played |
| 2 | Round 3: shrink cover 1 to 50%, 75%, 80% | one, whichever ranks first |
| 3 | Shrink cover 1 to 70%; grow cover 1 to 120% | two (opposite ways) |
| 4 | X ends at P, P + 1.2 m, P + 2.4 m along a line | P and P + 2.4 m; the middle one is dropped |
| 5 | Two X moves 1.2 m apart; the first fixes rule 5, the second does not | one, the rule 5 one: ranking puts fewer misses first, so the kept one never fixes less |
| 6 | Move spawn A 3 m right; move spawn B 3 m right | two (different spawns) |
| 7 | Move B 2 m right; move B 2.4 m right and move A 1 m up | two (the extra action) |
| 8 | Low cover 2 x 2 m at (51, 30); low 2 x 2 at (52, 30.5); full 2 x 2 at (51, 30); low 2 x 5 at (51, 30) | the first two are one; the full cover (other height) and the 2 x 5 (a side 3 m longer) each get their own |
| 9 | Round 4: 2 m gap in wall 9 at 10 m along; 2.5 m gap at 11 m; a new wall | one for the two gaps; the wall its own |
| 10 | Six proposals that all shrink cover 1 (50% to 95%) | one; the round is not left empty. A shrink and a move of cover 1 are different kinds of change, so they stay two cards |

Cases 1-10 are unit tests in `tests/test_fix_near.py` and `tests/test_fix_rank.py`.

Follow-up: [#620](fix-card-dedupe.md): after the re-test, a card that only adds dearer changes to a cheaper card, and is no better (no more rules fixed, none fewer broken, less than 3 points fairer), is dropped.

- Win rate shown twice (rule 12 card 64.7%, Bots panel 64.8%): the card showed the pooled share, the panel only the "as laid out" bar, and the backend text rounded away from the band (ceil/floor) while the screen rounds to the nearest. Now the pooled share (`spawn_a_win_rate`) is the one number for rule 12 text: `pooledLean` in `frontend/src/lib/fix-round.ts` for the card and the panel verdict, `_bots_text` in `backend/app/fixes/outcome.py` for the escalation text. One rounding in both (`ratePercent`, `_percent`): one decimal, more digits only until the number shown is outside the 45-55% band. The panel says "over both arrangements" so it is not mistaken for the bars.

## A card shows now → after over both arrangements (#639)

**Decided (2026-12-04).** A card showed its after numbers per arrangement (62.9% / 37.8%) while the "Still failing" chip showed one number over both (67.2%), so the gain was nowhere to read, and the Now/After switch changed only the map.

- **One number, now → after:** each card carries `spawn_a_win_rate`, the re-test's pooled share (spawn A's side wins over the decided rounds of both arrangements, as `merge()` counts it, the same as `today.spawn_a_win_rate` the chip reads). The card shows "Over both arrangements A wins 67.2% → A wins 62.5%": the side ahead and its share, rounded by `ratePercent` as the chip. No formula in the browser: a card from before this field shows no such line.
- **Now shows now:** the switch moves the two bars and Kills near X with the map: Now shows `today` (the bots on the map as it is), After the card's re-test. A question without `today` says so under Now instead of showing After's numbers. The capped-test note shows under After only.
- **Banner:** "Cost is from 1 per change" is gone from the escalation line; the card's Change cost and its hover say what a change costs.
- **Bots panel after an approval:** the playtest after `apply` is a fresh bot run on new seeds (4000 rounds per side, as the re-test), so it differs from the card by about a point (50.9% / 48.7% against 50.4% / 49.1%). Re-using the card's numbers instead would leave the kill zones from another run. So the version an approval makes keeps the card's shares (`tested`), and the panel says "A fresh bot run on the approved map. The card you approved said 50.4% and, sides swapped, 49.1%; a new run moves the numbers a little."

## The ideas a round tried are kept and shown (#623)

**Decided (2026-12-04).** A round with no card said only "No safe change found"; the refused moves and the tested ideas that fixed nothing were thrown away.

- **Kept with the question:** `tried` (up to 8 of `[tried] max_listed`, in the order tried, repeats dropped) and `tried_more` (the count past them). Each idea has `idea` (the card's own plain label), `code` (for tests and logs) and `reason`, a plain sentence made by code, never by a model. A question from before this has neither; the screen then shows no fold. The round history shows the same fold for a round that kept any.
- **What counts:** the agent's proposals, not code's own gap fillers, each listed once (the first reason stands; a change asked again, or one that became a card, is not listed again, and repeats take no place in the 8). Listed: a proposal validation refused (move too far, too close to a spawn or X, on a shape, past the map or the sheet, ground you called outside, a rule it would break or worsen, a spawn that could no longer walk to X); a proposal the answer check dropped after it was read as actions (a wall piece left too short, the same wall or cover changed twice, a shape that doesn't exist, a kind of change another round makes, no rule named); and a played idea that made no card (worse, no better, no longer better on the re-test, not re-tested, or left out for a near copy). A snapped idea is listed as its card would be named, with the move code made, and says how the bots played it. Not listed: a proposal whose actions couldn't be read at all (no change to name). A repeat is listed (code `repeat`) only when the change was played under one of code's own gap fillers that made no card. A refusal reason is set where it is raised (`ActionRefused.code` and `.plain`, shapes named by place, rules by name), never parsed from the text the next model call reads; `refusals` is unchanged.

## X and the spawns spread ±0.5 m; a play on the edge says borderline (#647)

**Decision (user, 2026-12-04; the six open questions answered as recommended, below):** the bots' flankers switch all at once between two near-equal routes, so a 0.25 m move of X can shift the share by 11 points; round 2's card read 50% "fair" where X 0.5 m away reads 47–58.5% ([spike](../spikes/2026-12-x-jitter/README.md)). Measurements for this rule: [spread spike](../spikes/2026-12-spread-rule/README.md).

- Every bot play is played over **16 versions** of the map, X and both spawns nudged up to 0.5 m, at the same round count. The share over all of them is the number, as today.
- From how much the versions disagree, the share gets a **likely range**. A range that holds 45% or 55% makes the play **borderline**, like a [#587](#a-share-near-the-fair-line-says-borderline-587) bar.
- Measured: v2 stays unfair, v3 (today 50.5% "fair") reads **borderline** at 55.8%, the paper and digital samples stay fair.

Code: `nudged`, `arenas` and `likely_range` in `app/bots/playtest.py` (a result carries each version's wins as `versions` and the range as `spawn_a_likely`; the playtest stage adds its batches' versions), `is_borderline_range` beside `is_borderline` in `app/agent/playtest_stage.py`; cards send `spawn_a_likely`, and the frontend's `likelyTip` words the hover. The app's `run` gives the spike's numbers exactly (on paper X stays in version 10, not 9, on the placement's grid; every round plays the same). Tests: `test_bots_spread.py` (the table, the nudges, the range, v2 and v3), `test_borderline.py` (the made-up rows), `fix-round.test.ts` and `fix-round-cards.test.tsx`.

### The spread

- **What moves:** X, spawn A and spawn B, each by its own nudge from a fixed table of 16 (every coordinate takes 16 evenly spaced values from −0.5 to +0.5 m, shuffled once with a seed fixed in code). The table is relative to the markers and the same for every map, option and seed, so options still play on the same dice and a result depends only on layout, rounds and seed.
- **With the placements (#480):** version *k* plays at placement *k* mod 4, pair *i* of the rounds on version *i* mod 16. It lives in `playtest.arenas`, so every play gets it: the playtest stage, a fix round's first plays and re-tests, the fence plays, the round replay. A map past `placeable`'s lines plays as drawn: no spread, no likely range.
- **Walls and the edge:** a nudged marker stays at its drawn spot in that version when it would leave the map, or when the 7 × 7 cells the bots clear around a marker would open a wall, cover or off-map cell the drawn spot's square doesn't, both on the grid of the placement the version plays at. Paper: 6 of 48 nudges stay; the other maps none.
- **Time:** a test takes about 1.3 s more on the samples (1.1–1.5 → 1.9–2.9 s on 8 workers). A placement's 4 versions share what each openness probe sees (a probe on free ground sees the same whatever the markers; the arenas come out equal to ones built alone, checked on the samples, v2 and the busy map), so on a busy map at the 150-blocker cap one option's 16 arenas take 5.2 s instead of 11.2 s built alone (2.9 s for today's 4). A whole fix round there ([`round_time.py`](../spikes/2026-12-spread-rule/round_time.py): 2 calls of 3 spawn-B moves with their variants at 1000 per side, 3 re-tests at 4000, 8 workers, load 6–12; 18 and 26 options): bot work 20–24 s → 33–34 s, under the 40 s budget; the whole round 42–51 s → 53–63 s, where 20–30 s is validation's rules checks in the main process, the same before and after (#432).

### Fair, borderline, unfair

- **Likely range:** the share ± 1.96 standard errors of the 16 versions' shares, each version compared only with the 3 others at its placement (the placements are fixed, so their differences don't move the share). It holds the dice and the nudges; with no nudges it is the dice alone. Over 16 nudge tables it is close to the real scatter (v2 1.6 against 1.0 points, v3 2.1 against 1.7, digital 0.6 against 0.8).
- **Fair:** `is_fair` as today (the three shares in 45–55%, now over the 16 versions) and not borderline. **Borderline:** the likely range holds 45% or 55% (an edge exactly on it counts), or #587's bar rule says so; fair or unfair under it. **Unfair:** neither. Only plays of 4000 rounds per side get the label, as #587.
- **Not the versions' own range:** even the digital sample's versions run 42–55%, so the issue's first idea, "the whole band inside 45–55%", would call every map borderline.
- **Rule 12:** a borderline play that is fair under it still fixes rule 12, marked borderline; goal, misses, ranking, "improves" and the far line read the share, as #587 (answer 2).

### On the card

The #639 line and the rule 12 chip stay; a borderline play adds one word and a hover (example numbers):

| Outcome | Card |
|---|---|
| Fair | "Over both arrangements A wins 67.1% → B wins 50.4%", chip "Fixes 12" |
| Borderline, fair under it | "… → A wins 53.9% · borderline", chip "Fixes 12 · borderline"; hover "Near the fair line: another bot test could read 50.1–57.7%, so a small change may make it unfair" |
| Borderline, unfair under it | "… → A wins 55.8% · borderline", hover "… could read 52.4–59.2%, so a small change may make it fair"; no 12 chip, the text says what it improves (#640) |
| Unfair | "… → A wins 67.1%" |

### Cases

Re-test settings (seed 1250, 4000 per side), shares of the spawn_a side; runs = 16 nudge tables and 3 seed sets. "Given" rows are made-up numbers.

| # | Play | Today | With the spread: share (likely range; 16 versions) | Outcome |
|---|---|---|---|---|
| 1 | v2, round 2's map before | 61.8, unfair (one miss) | 67.1 (64.8–69.5; 52.9–71.0); bars 67.0 / 32.8 | unfair, and now **far** (two misses: swapped 32.8% is over 15 points out); 11 of 18 runs far, 7 unfair |
| 2 | v3, round 2's card (X 0.6 m) | 50.5, fair, "Fixes 12" | 55.8 (52.4–59.2; 42.9–70.3); bars 55.4 / 43.9 | **borderline**, unfair under it; 17 of 18 runs borderline (6 fair under it, 11 unfair), 1 unfair |
| 3 | Digital sample | 49.1, fair | 48.4 (47.3–49.5; 42.2–54.5) | fair, 18 of 18 |
| 4 | Paper sample | 49.4, fair | 49.4 (48.5–50.4; 44.8–53.6) | fair, 3 of 3 |
| 5 | Whiteboard sample | 75.2, far | 74.9 (73.3–76.5; 62.2–79.6) | far, 3 of 3 |
| 6 | Given: 54.0 (52.5–55.5), bars in band | | | borderline, fair under it: "Fixes 12 · borderline" |
| 7 | Given: range 53.0–55.0 | | | borderline: an edge on the range counts |
| 8 | Given: 53.0 (51.5–54.5), versions 44–62 | | | fair: the versions differ, the share over them doesn't |
| 9 | Given: a 1000-per-side first play | | | no label, ranked by the share as today |

**Limit:** the label is about the share, not every spot. Of 13 X positions swept through v3's corner, 7 read borderline, 3 unfair, 2 far and 1 fair (49.5%, range 46.0–53.1); X 0.5 m from that one read 55.3% today.

### Answers (user, 2026-12-04, each the recommended one)

1. **v3 is borderline but unfair under it in 11 of 18 runs** (about 55.5%; the spike's 53% moved X alone over a 25-point grid). Accepted: the label is what holds (17 of 18), and the v2/v3 test checks "borderline" and the order v2 worse than v3, not fair or unfair under it.
2. **Does a borderline fair play fix rule 12?** Yes, marked borderline, as #587: no extra rounds or Luna spend. Not chosen: only a clear fair play fixes 12 and meets the goal; that reverses #587, and a map on a slope like v3's may never get there.
3. **Busy maps:** 16 arenas cost 11.6 s per option at the cap. The user's rule: build a placement's 4 versions from shared ground and sight, time a whole round on the busiest test map, and if it is still over 40 s turn the spread off above a lower blocker line. Done: the versions share their openness probes, and the round was timed ("Time" above). Read as [bots](bots.md) defines the 40 s budget, the round's bot work, it holds (33–34 s), so there is no lower blocker line. The whole round on that map is over 40 s before and after (42–51 → 53–63 s): validation's rules checks there take 20–30 s, which no blocker line on the spread would bring under 40 s.
4. **Spawns too, or X only?** Both, as the issue asks: a spawn card sits on the same kind of edge, and X alone reads within 1.5 points on v2 and v3.
5. **The first plays (1000 per side) spread too?** Yes: they pick the 3 cards to re-test, and a jumpy first play picks them on a cliff. It is also the simplest code (one `arenas`).
6. **Re-recording:** the playtest numbers are in the map text Luna reads, so every recorded fix run changes (and v2-like maps count far now). Re-record after the code, cost asked first (the last full re-record of the three runs cost about $0.07–0.09); `bot_games.json` is re-recorded with them at no cost. Done 2026-12-04: the three runs for $0.051 live, the proposer call unchanged ([fix runs](../evals/fix-runs.md)).
