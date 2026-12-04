# Fix cards: chips say the fixes, shapes named by place

**Decided (2026-12-03, #590; the text rule changed 2026-12-04).** Found in a live walkthrough: a card said "objective movement alone is unlikely to correct rule 12" under a "Fixes 12" chip; cards cited rule 11, which no card fixed; cards said "cover 2". The card's text now says which rules it fixes only from its chips, and names covers and walls by place. The agent's prompt and map text are unchanged (indices are what its actions name), so recorded answers stay valid.

## Chips speak, the agent describes

Code: `app/fixes/card_text.py`, called from `cards.card()` after the re-test.

**The user chose this rule (2026-12-04) after three failed reviews** of rules that read the agent's citations and claims ("rule 4", "(4, 7)", "#7", "4-7", "falls short of", ...). Every review found a phrasing read wrongly. Now no citation is read:

1. The text ends with the chip sentence, made by code from the card's `fixes`: "Fixes rule 12.", "Fixes rules 1, 2 and 5."; nothing when the option fixes nothing.
2. Before it, the agent's reason gives only descriptive clauses. It is cut into sentences, then at `;`, `:`, `, but`, `, though` / `although` / `while` / `whereas` / `yet`, `, which`, a comma before an -ing word (", addressing ...") and a spaced dash. A clause goes when it has: the word rule (any form), `#` and a digit, a bracket of only numbers, commas, dots, dashes, slashes, and / or / to / & ("(11)", "(3, 9)", "(4-7)"; a point "(10, 8)" goes too, accepted), a fair-play word (fair, unfair, even(s / ed / ing), evenly, uneven, balance, imbalance, unbalanced, one-sided, win rate / share / split, advantage, disadvantage, the losing or winning side), or no word at all (a stray "7.").
3. **Any doubt or hedge word anywhere in the reason drops all of it**; only the chip sentence shows. The words: not, n't, no, never, nor, neither, cannot, unlikely, alone, remain(s), still, only, partly, partial(ly), limited, insufficient, fail(s/ed/ure), barely, hardly, short of, worsen(s), may, might, could, perhaps, possibly, try / tries / tried / trying, aim(s), hope(s), should, likely, probably.
4. Kept clauses each start with a capital and end with a full stop (a kept ", which ..." starts "This ..."). The tail code adds to a reason that cites no rule (" (rules 9, 11)") is a sentence of its own and goes. Covers and walls are named by place before the check; the description is cut at a space to fit 240 characters with the chip sentence.

Fair-play words go even when 12 is a chip: the chip says it. True statements ("rule 8 remains unresolved") go too: the chips and lines say it.

| Reason | Chips | Shown |
|---|---|---|
| "Targets rule 12. It is unlikely to fully fix it." | 12 | "Fixes rule 12." ("unlikely") |
| "Moving X closer to B, but objective movement alone is unlikely to correct rule 12." (the walkthrough) | 12 | "Fixes rule 12." |
| "Fixes rule #7." | none | "" |
| "Fixes rules 4-7." | 4 | "Fixes rule 4." |
| "It barely fixes rule 4." / "It falls short of rule 12." | 4 / none | "Fixes rule 4." / "" |
| "It may also help the fairness problem in rule 12." | 12 | "Fixes rule 12." ("may") |
| "Moves X toward A to reduce the large arrival-time gap; rule 11 remains unresolved." | 12 | "Fixes rule 12." ("remains") |
| "Move B east to increase separation and break the spawn-to-spawn sightline, addressing rules 1, 2 and 5." | 1, 2, 5 | "Move B east to increase separation and break the spawn-to-spawn sightline. Fixes rules 1, 2 and 5." |
| "These two screens interrupt the long diagonal sightline; this targets rule 8." | 12 | "These two screens interrupt the long diagonal sightline. Fixes rule 12." |
| "Rule 11: moving B a little north is a small adjustment." | none | "Moving B a little north is a small adjustment." |
| "Shrinking cover 1 opens the passage. (rules 9, 11)" (the code's tail) | 9 | "Shrinking the low cover right of spawn B opens the passage. Fixes rule 9." |
| "Move B slightly toward the middle to reduce A's win advantage." | 12 | "Fixes rule 12." (a fair-play word) |
| "Moves B to (10, 8) to shorten the walk to X." | none | "" (a bracket of numbers) |
| "Adds a wall, which blocks the long lane (8)." | 8 | "Adds a wall. Fixes rule 8." |

A test reads every recorded reason plus planted ones from the reviews, with random chips, by its own word lists: the shown text has no rule word outside the chip sentence, that sentence names exactly the chips, no fair-play word unless 12 is a chip, and no doubt or hedge word.

## Covers and walls by place

Code: `app/fixes/places.py`. Used for the card's label, its "(moved off ...)" note and the reason. The map is the one the fix was made on (the card's Now), as action indices are.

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
