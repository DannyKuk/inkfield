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

Whatever the agent said ("alone is unlikely to correct rule 12", "evens the win rates"), the card shows only the row for its chips. A test checks every recorded reason against random chip sets: the shown text holds none of the agent's words.

The fence cards (`fences.py`) keep their own fixed, code-written text.

## Covers and walls by place

Code: `app/fixes/places.py`. Used for the card's label and its "(moved off ...)" note. The map is the one the fix was made on (the card's Now), as action indices are.

A shape's place is seen from the nearest marker (spawn A, spawn B, X; a tie goes to that order): the direction from the marker to the shape's nearest point, in 8 sectors of 45°, as on the map (y down: "above" is a smaller y).

| Shape | Name |
|---|---|
| low cover, its nearest point 3 m right of X, no other cover named so | the low cover right of X |
| two low covers right of X, at 3 m and 6 m | the low cover 3 m right of X, the low cover 6 m right of X |
| two covers with the same direction and distance | the low cover at (51, 30) (its bounding box's centre) |
| a cover within 0.5 m of spawn B (or over it) | the full cover at spawn B |
| a cover with `fence` | the low fence left of spawn A |
| a wall whose nearest point to X is 4 m above it | the wall above X (a wall's tie: its middle, "the wall at (40, 12)") |
| a diagonal: 5 m right and 5 m up from spawn A | the low cover above-right of spawn A |
| an index not on the map ("to cover 2 approaches" with no cover 2) | unchanged in text; "a cover" / "a wall" in a label |
| "cover 2 m wide", "a 2 m wall 4 m from X", "a full cover 1 x 4 m" | unchanged: a size, not an index |
| "the screen covers 3 of the spots", "walls 5 and 6 m long", "to cover 2 spots" | unchanged: a plural needs a list, and a count of spots or cells is no index |
| "cover #2" | named like "cover 2" |
| "Move the cover 0 left." | "Move the low cover right of X left.": a "the" before it is taken in, not doubled |
| "Cover 0 blocks the lane." (a sentence's start) | "The low cover right of X blocks the lane.": the capital stays |
| "cover 1x4 m", "cover 0-1 m" | unchanged: a size ("1x4", or a range followed by a unit) |
| a cover 3 m below X / down-left of X / down-right of spawn B | the low cover below X / below-left of X / below-right of spawn B |
| a cover as near spawn A as X | named from spawn A (the tie goes to spawn A, then B, then X) |
| "covers 1 and 2", "covers 5-7" | each named: "the low cover right of X and the full cover above spawn B" |
| "changed cover 1" (a snap note) | the changed low cover right of X |

Labels read "Move the low cover right of X left by 2 m", "Shrink the full cover above spawn B to 50%", "Open a 3 m gap in the wall above X". The working-round lines ("Idea: ...") keep their own place words (the map's ninths), and the agent's map text keeps indices.
