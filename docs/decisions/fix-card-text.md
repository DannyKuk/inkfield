# Fix cards: code writes the text, shapes named by place

**Decided (2026-12-03, #590; the text rule changed 2026-12-04).** Found in a live walkthrough: a card said "objective movement alone is unlikely to correct rule 12" under a "Fixes 12" chip; cards cited rule 11, which no card fixed; cards said "cover 2". The agent's prompt and map text are unchanged (indices are what its actions name), so recorded answers stay valid.

## Code writes the text from the chips

Code: `app/fixes/card_text.py`, called from `cards.card()` after the re-test.

**The user's decision (2026-12-04): a card's text is written by code only, from its chips.** Four reviews in a row found that any free text from the agent can imply a claim ("alone is unlikely", "falls short of", a rule cited that no chip shows), and no word list closes that. So the agent's reason no longer shows on a card. It is still recorded where it was (the proposal, the model answer in the trace, the fix memory).

The text is "Fixes rule 12 (Bots say fair)." / "Fixes rules 1 (Spawns far apart), 2 (Spawns can't see each other) and 5 (X not visible from a spawn)." The names are the short names the Rules list shows. A card whose option fixes nothing has no text (the card shows no reason line).

| Chips | Shown |
|---|---|
| 12 | "Fixes rule 12 (Bots say fair)." |
| 4 | "Fixes rule 4 (X has cover)." |
| 1, 2, 5 | "Fixes rules 1 (Spawns far apart), 2 (Spawns can't see each other) and 5 (X not visible from a spawn)." |
| none | "" |

Whatever the agent said ("alone is unlikely to correct rule 12", "evens the win rates"), the card shows only the row for its chips. `card()` is not given the agent's reason at all. Checks through real output: `test_fix_round.py` runs a round whose proposals carry a recognisable reason and asserts each card's text equals the chip sentence of its `fixes`; `test_fix_runs_recorded.py` asserts the same for every card of the three recorded fix runs.

The fence cards (`fences.py`) keep their own fixed, code-written text.

## A card says what it breaks too (#619)

**Decided (2026-12-04).** Round 2's card said only "Fixes rule 12"; after approving, rule 11 (Similar timing to X, a suggestion) failed, which had passed before. The cause: `fixes()` only looks at the rules failing now, so a rule that passes now and fails after was never looked at (the `broken` list the rule-check tool gives the agent was not used for the card). Now `card()` also checks every rule on the map as it is (must and suggest) and lists each one that passes now and fails after, plus rule 12 when the play is fair now and unfair after. The sentence follows the fixes: "Fixes rule 12 (Bots say fair). Breaks rule 11 (Similar timing to X, suggestion)." Musts come first, then suggestions, each by id; a kind is "must" or "suggestion". A card that fixes nothing and breaks something shows only the "Breaks" sentence. The card also carries `breaks` (ids) and shows them as chips under "Breaks". Fence cards add the same sentence to their fixed text. The agent's prompts and tool results are unchanged. "Today's rules" come from the round's own check report, passed to `card()` and `distinct()`. Two options that differ only in the amount, with the same play, are one card; only the twins that break the fewest rules stay, one for each set of broken rules, whatever the order (ranking ignores suggestions, so the first one could otherwise hide a break-free twin). A card that fixes nothing but breaks something says "Fixes no rule.", not that it only moves the bots' numbers.

## Covers and walls by place

Code: `app/fixes/places.py`. Used for the card's label and the "(moved off ...)" note, which code writes from the snap ("off cover 1", "away from changed cover 1", "off wall 8"). The map is the one the fix was made on (the card's Now), as action indices are.

A shape's place is seen from the nearest marker (spawn A, spawn B, X; a tie goes to that order): the direction from the marker to the shape's nearest point, in 8 sectors of 45°, as on the map (y down: "above" is a smaller y).

| Shape | Name |
|---|---|
| low cover, its nearest point 3 m right of X, no other cover named so | the low cover right of X |
| two low covers right of X, at 3 m and 6 m | the low cover 3 m right of X, the low cover 6 m right of X |
| two covers with the same direction and distance | one of the low covers 3 m right of X (both get it; no coordinates) |
| a cover within 0.5 m of spawn B (or over it) | the full cover at spawn B |
| a cover with `fence` | the low fence left of spawn A |
| a wall whose nearest point to X is 4 m above it | the wall above X (a wall's tie: "one of the walls 4 m above X") |
| a diagonal: 5 m right and 5 m up from spawn A | the low cover above-right of spawn A |
| a cover 3 m below X / down-left of X / down-right of spawn B | the low cover below X / below-left of X / below-right of spawn B |
| a cover as near spawn A as X | named from spawn A (the tie goes to spawn A, then B, then X) |
| an index not on the map | "a cover" / "a wall" in a label; unchanged in a note |
| snap note "off cover 1", "away from wall 8" | "off the low cover right of X", "away from the wall above X" |
| snap note "changed cover 1" | "the changed low cover right of X" |

Labels read "Move the low cover right of X left by 2 m", "Shrink the full cover above spawn B to 50%", "Open a 3 m gap in the wall above X". The working-round lines ("Idea: ...") keep their own place words (the map's ninths), and the agent's map text keeps indices.

## No coordinates in card labels (#639)

**Decided (2026-12-04).** A label read "Add a low cover 0.5 x 2.2 m at (46.1, 36.3), 7.2 m from X": the coordinates mean nothing to the user, the distance does. Now a new cover, wall or fence is placed by its distance alone: "Add a low cover 0.5 x 2.2 m, 7.2 m from X", "Add 2 low covers 2 x 2 m: 12.5 m from spawn A; 6.2 m from spawn A", "Add a low fence across the 2.9 m opening, 20 m from spawn A". Two shapes that the place names cannot tell apart (same kind, direction and distance) are both "one of the low covers 3 m right of X"; the card's map shows which. A snap note's "the new cover at (3, 4)" (from the checks, whose text the agent also reads and which stays) loses its coordinates on the card only ("off the new cover"). The agent's map text and tool results keep indices and coordinates, so recorded answers stay valid.

