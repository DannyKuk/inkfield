# Fix cards: the reason agrees with the card, shapes named by place

**Decided (2026-12-03, #590).** Found in a live walkthrough: a card said "objective movement alone is unlikely to correct rule 12" under a "Fixes 12" chip; cards cited rule 11, which no card fixed; cards said "cover 2". Code now checks the agent's reason against the option's measured results, and names covers and walls by place. The agent's prompt and map text are unchanged (indices are what its actions name), so recorded answers stay valid.

## The reason is checked against the card

Code: `app/fixes/card_text.py`, called from `cards.card()` after the re-test, on the card's own numbers.

- **What is measured.** A rule *holds after* when it passes on the option (12: the re-test is fair). A rule is *fixed* when it fails now and holds after: the card's chips (must rules and 12) and the suggest rules it clears (they have no chip, but their lines show; see [fix-card-lines](fix-card-lines.md)).
- **Clauses.** The reason is cut into sentences, then clauses at `;`, `, but`, `, though`, `, while`, `, yet`, and a dash. A bare tail ("; rules 11 and 12") stays with the clause before it.
- **Citations.** "rule 4", "rules 4, 7 and 12", "Rule 11:", or a bracket of rule ids only ("(4, 7)"; "(48, 16.8)" is not). A number followed by a unit is not an id.
- **Denials.** A clause with "not", "no", "cannot", "won't", "unlikely", "alone", "remains", "unresolved", "still fails", "still needs", and hedges ("only a", "limited", "partial", "fails to"). "without" is not a denial ("without breaking rule 3"), and words in brackets don't count, so a rule's name ("Aims at rule 2 (Spawns can't see each other)") is no doubt.
- **Fairness words** ("fair", "imbalance" not after "timing"/"arrival", "one-sided", "balance the sides", "win rate/share/skew/split") count as rule 12 in a denial only. In a claim they are the aim, not a claim of the chip.

| Clause | Measured | Result |
|---|---|---|
| a claim citing rules that all hold after | | kept |
| a claim citing some rules that fail after: "this targets rules 4 and 12" | 4 fixed, 12 not | the failing ids go: "this targets rule 4" |
| a claim whose citation is left empty, in brackets, as a tail, a "Rule 11:" head, or an aim at its end ("to address rule 4", "for rule 8", "addressing rules 4 and 7") | the cited rules fail after | the citation goes, the rest stays: "A crossing wall targets the extreme sightline." |
| a claim whose citation is left empty elsewhere: "a low-cost rule 12 experiment while preserving rules 3, 5, and 11" | 12 unfair | the clause goes |
| a claim on rules that pass now and after: "it preserves rules 3, 5, and 11" | they still pass | kept |
| a claim left under 3 words ("this targets") | | the clause goes |
| a claim that reports a result and loses all its citations: "produced a fair playtest, addressing rules 11 and 12"; "fixes the missing X cover (rule 4)" | they fail after | the clause goes (fixes, resolves, produced, balanced, clears, meets, passes, brings ... within) |
| a claim that loses rule 12 and speaks of fair play: "balanced the timing and produced a fair playtest, addressing rules 11 and 12" | 11 cleared, 12 unfair | the clause goes |
| a hedge: "it is only a limited response to the win-rate problem (rules 11, 12)", "a partial remedy for rule 12" | 12 fixed | the clause goes |
| code's own reason for an answer without one: "Aims at rule 2 (Spawns can't see each other)" | 2 fixed / not | kept / goes |
| a denial citing a fixed rule: "objective movement alone is unlikely to correct rule 12" (the walkthrough) | 12 fixed | the clause goes |
| a denial citing a fixed rule among others: "it does not fix rules 4, 7 or 8" | 4 fixed | the clause goes (its words may name the fixed rule) |
| a denial citing rules that are not fixed: "rule 8 remains unresolved" | 8 still fails | kept |
| a denial in fairness words: "spawn movement alone is unlikely to balance the sides" | 12 fixed | the clause goes |
| a denial that cites nothing: "it cannot replace the missing mirrored cover" | the card fixes a rule | the clause goes (we can't tell which rule it means) |
| the same | the card fixes nothing | kept |
| an aim with no citation: "to reduce A's win advantage" | any | kept: an aim, not a claim of a fix |
| the walkthrough's rule 11 claim: "should reduce the travel-time gap (rule 11)" | 11 still fails | the bracket goes: "should reduce the travel-time gap." |

After the cut, a sentence that lost its first clause starts with a capital ("It " is added before "will", "cannot", "does" and the like), and one that lost its last clause ends with a full stop. When nothing is left, the reason is made from the chips ("Fixes rules 4 and 12."), or is empty when the card fixes nothing; the card then shows no reason line (its "Fixes no rule" line says it).

The rule was run over the 188 recorded reasons, three random outcomes each: 53 of 564 left nothing, mostly reasons that cite only rules the option did not fix. A test runs the same sweep and checks no clause left contradicts the outcome; two slices were read by eye (12 fixed: what still speaks of 12 or fair play; 12 not fixed: what says fair or balance), which added "still needs" and the hedges.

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
| "covers 1 and 2", "covers 5-7" | each named: "the low cover right of X and the full cover above spawn B" |
| "changed cover 1" (a snap note) | the changed low cover right of X |

Labels read "Move the low cover right of X left by 2 m", "Shrink the full cover above spawn B to 50%", "Open a 3 m gap in the wall above X". The working-round lines ("Idea: ...") keep their own place words (the map's ninths), and the agent's map text keeps indices.
