# Fix cards: the reason agrees with the card, shapes named by place

**Decided (2026-12-03, #590).** Found in a live walkthrough: a card said "objective movement alone is unlikely to correct rule 12" under a "Fixes 12" chip; cards cited rule 11, which no card fixed; cards said "cover 2". Code now checks the agent's reason against the option's measured results, and names covers and walls by place. The agent's prompt and map text are unchanged (indices are what its actions name), so recorded answers stay valid.

## The reason is checked against the card: the blunt rule

Code: `app/fixes/card_text.py`, called from `cards.card()` after the re-test, on the card's own numbers.

**The user chose a blunt rule (2026-12-03), after two failed reviews.** The first version read word order: a claim part and a denial part, result words against keep words, citations taken out of a clause. Every review found phrasings it read wrongly ("This does not break rule 3 and fixes rule 4.", "It cannot hurt rule 3 and should produce a fair playtest."). The card's chips already show what the option fixed and what still fails, so the reason doesn't need to say it: a clause about a rule may stay only when it can't be wrong.

- **Fixed.** A rule fails now and holds on the option (12: the re-test is fair): the card's chips (must rules and 12) and the suggest rules it clears (they have no chip, but their lines show; see [fix-card-lines](fix-card-lines.md)).
- **Clauses.** The reason is cut into sentences, then clauses at `;`, `, but`, `, though`, `, while`, `, yet`, and a dash. A bare tail ("; rules 11 and 12") stays with the clause before it.
- **A clause touches rule N** when it cites it: "rule 4", "rules 4, 7 and 12", "Rule 11:", or a bracket of rule ids only ("(4, 7)"). A number followed by a unit is not an id ("rule 2, 16 m further"), "(48, 16.8)" is not a bracket of ids, and a pair after a place word ("to (10, 8)", at, toward, near, from, by, of, between, in, on) is a point. It **touches rule 12** too when it uses fairness words: fair, unfair, even(s), balance(d), imbalance, one-sided, win rate/share/split/skew, advantage, disadvantage, the losing or winning side.
- **Denial and hedge words:** not and every "n't", no, never, nor, neither, cannot, unlikely, alone, remain(s), still, only, partly, partial(ly), limited, insufficient, fail(s) to.
- **The rule.** A clause that touches no rule stays, unless it has a doubt word and another clause of its sentence touches a rule ("... reduce A's win advantage, but does not fully fix them": "them" are rules). A clause that touches rules stays only when every rule it touches is fixed and it has no denial or hedge word; otherwise it goes whole. Nothing is cut out of a clause. True denials ("rule 8 remains unresolved") and keeps ("it preserves rule 3") go too: that is accepted, the chips say it.

| Clause | Fixed | Result |
|---|---|---|
| "Add low cover near X to address its lack of cover (rule 4)." | 4 | stays |
| the same | nothing | goes |
| "Add cover at X and mirror cover on B's side to address rules 4, 7 and 12." | 4 and 12 | goes (7 isn't fixed) |
| "objective movement alone is unlikely to correct rule 12" (the walkthrough) | 12 | goes |
| the same | nothing | goes |
| "should reduce the travel-time gap (rule 11)" (the walkthrough's rule 11) | nothing | goes |
| "This fixes rule 3." | nothing (3 never failed) | goes |
| "it preserves rules 3, 5, and 11" | nothing | goes |
| "This does not break rule 3 and fixes rule 4." | 4 | goes (3 isn't fixed, and "not") |
| "It doesn't move the spawns and fixes rule 4." | 4 | goes ("doesn't") |
| "It remains a small change that fixes rule 7." | 7 | goes ("remains") |
| "It cannot hurt rule 3 and should produce a fair playtest." | 3 and 12 | goes ("cannot") |
| "This move produced a fair playtest." | nothing | goes (fair touches 12) |
| the same | 12 | stays |
| "to reduce A's win advantage" | 12 / nothing | stays / goes |
| "A wall alone should fix rule 8." | 8 | goes ("alone") |
| "rule 8 remains unresolved" | 4 and 7 | goes |
| "A small move toward X helps B; it cannot replace the missing mirrored cover." | any | stays (no clause touches a rule) |
| "reduces A's win advantage but does not fully fix them" | 12 | the first clause stays; "does not fully fix them" goes (a doubt next to a clause about a rule) |
| "Moves B to (10, 8) to shorten the walk to X." | nothing | stays: (10, 8) is a point |
| "Aims at rule 2 (Spawns can't see each other)", code's reason for an answer without one | 2 | goes ("can't" in the rule's name) |

After the cut, a sentence that lost its first clause starts with a capital ("It " is added before "will", "cannot", "does" and the like), and one that lost its last clause ends with a full stop. When nothing is left, the reason is made from the chips ("Fixes rules 4 and 12."), or is empty when the card fixes nothing; the card then shows no reason line (its "Fixes no rule" line says it).

Over the 188 recorded reasons, three random outcomes each (each failing rule fixed with chance 0.4), 328 of 564 end empty: most of the agent's reasons cite a rule the option did not fix, or hedge. The card then shows its chips, or "Fixes rule N.". A test runs the same sweep over every recorded reason plus the reviews' planted ones, and reads what is shown with its own plain rules, not the code's: a rule number that is not fixed, fairness words while 12 is not fixed, or a doubt word next to a rule is a failure.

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
| an index not on the map | a cover / a wall |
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
