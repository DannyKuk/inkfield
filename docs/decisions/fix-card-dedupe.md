# Fix cards: drop a card that only adds a costlier change to a cheaper one (#620)

**Decided (2026-12-04, confirmed by the user).** Code: `trimmed` in `app/fixes/cards.py`, called where `run_fix_round` makes the cards. Tests: `tests/test_fix_cards_trimmed.py` (the cases below) and `tests/test_fix_round.py` (a whole round).

**Why:** in the second live run (whiteboard sample, 2026-12-04), round 4 showed two cards:

| Card | Changes | Cost | Fixes | Breaks | Re-test (as laid out / swapped) | Gap |
|---|---|---|---|---|---|---|
| 1 | Remove the low cover right of X (cover 2) | 5 | 9 | none | 47.2% / 52.6% | 2.8 |
| 2 | Open a 2 m gap in the wall 4.3 m below X (wall 12, at 1.5 m), remove the low cover right of X | 10 | 9 | none | 49.2% / 50.9% | 0.9 |

Card 2 is card 1 plus a wall cut. It fixes the same rule, every other rule has the same value on both maps, and it plays 1.8 points fairer, which is within the bars' own 95% ranges (about ±1.5 points each at 4000 rounds per side). It adds cost and nothing the user can rely on.

## The rule

A card B is **dropped** when another card A that is kept passes all three tests:

1. **B contains A.** B has more changes than A, and each of A's changes pairs with a different change of B that is **the same change**: the same kind on the same thing, by a close amount. These are the closeness tests #589 uses for near-duplicates ([fix rounds](fix-rounds.md#options-that-make-the-same-change-by-a-close-amount-are-one-card-589)), on the round's map (all cards' indices name the same covers and walls):

   | Change | The same change when |
   |---|---|
   | Move a spawn or X | the same spawn (or X), ends within 1.5 m |
   | Move a cover | the same cover, the two moves within 1.5 m of each other |
   | Resize a cover | the same cover, the same way (both shrink or both grow), any amount |
   | Set a cover's height | the same cover, the same height |
   | Add a cover | the same height, centres within 1.5 m, each side within 1 m |
   | Add a wall | both ends within 1.5 m, either way round |
   | Shorten a wall | the same wall, the same end, any amount |
   | Open a gap | the same wall, gap centres within 1.5 m along it, widths within 1 m |
   | Remove a cover or wall | the same cover or wall |

   Different kinds never pair (a shortened end and a gap at that end are different changes). **Why a tolerance and not exact equality:** a proposal's variants shift its first change by 1 m (or ×0.8, ×1.2), so B can carry A's change moved by one variant step. **Why the amount-blind rows are safe:** a match only makes B a candidate; test 3 keeps B whenever its other amount made it measurably better.

2. **B costs more than A**, as the cards show it (2 decimals). With today's costs this always holds once B contains A (the extra change costs at least 1; shared moves within 1.5 m differ by at most 0.375 each, 0.75 for two), but it is the ticket's own condition and the costs may change.

3. **B is no better than A**, on the numbers the round already has (the re-test and the rules check; no new bot run):
   - **Rules:** B fixes no rule A doesn't fix, and B breaks every rule A breaks. "Fixes" means fails on the round's map and passes on the card's: must and suggest rules, and 12 when the map is unfair now and the re-test is fair. So a suggest rule only B fixes keeps B, although the chips show only must rules and 12 (the user's choice). "Breaks" means passes on the round's map and fails on the card's map. A must rule that newly fails is refused by validation before any card, so in practice breaks are suggest rules (e.g. rule 11, Similar timing to X) and rule 12 when the map is fair now and the re-test is not (the card's Breaks list, #619). Sets, not counts: B breaking rule 7 where A breaks rule 11 is a different trade, so B stays.
   - **Misses:** B has at least as many misses as A (failing must rules, plus 1 for an unfair re-test, 2 for one more than 15 points from 50%). This catches fair against unfair, and far against unfair, when no chip shows it.
   - **Not clearly fairer:** B's gap (the worst of the three win shares' distance from 50%, re-test) is less than 3 points below A's. Exactly 3 points fairer counts as clearly fairer, as in "improves". 3 points is the round's existing "clearly fairer" number (`improve_points`, which the code reads; "equally fair", `same_fairness_points`, is also 3); a single bar's 95% range is about ±1.5 points at 4000 rounds per side, so a smaller difference can be noise.

   A rule's value (how far it passes or fails) doesn't count, only whether it passes.

**Where.** On the re-tested cards, after the "improves" filter and #588's exact-equal merge, before the cards are made. A dropped card's place is not filled: that would need another bot run. Luna's requests don't change, since this runs after both calls.

**Order and chains.** The cards are walked cheapest first (ties in rank order), each compared with the cards already kept; survivors are shown in rank order. Cheapest first matters because A, the cheaper one, can rank below B: the ranking's 3-point "equally fair" band starts from the best gap of all options, so a third card can put B inside the band and A outside (case 10). In a chain C ⊇ B ⊇ A, C is compared with A when B was dropped, so C stays if it is clearly fairer than A (case 9). A card is dropped only because a kept card beats it, so the cheapest card always stays: a round never loses its last card. Two cards never contain each other (B needs more changes), so there are no cycles.

## The user's choices

1. **The top card may change.** In case 10 the dropped card was ranked first, so the round's first card becomes another. Decided: drop it anyway, as the ticket says (#588 keeps the top card; this rule doesn't).
2. **A suggest rule only B fixes counts:** B stays (case 11).
3. **After the re-test, no backfill:** the cards' own numbers, 4000 rounds per side. Not also before the re-test (as #589): that would decide on the first play's 1000 rounds per side, and if A then failed the re-test's "improves" filter, B would be lost although it might have passed.

## Cases

A is the cheaper card, B the one with more changes. Gaps in points; "fair" is a gap of 5 or less.

| # | Cards | Contains? | No better? | Shown |
|---|---|---|---|---|
| 1 | **Live round 4:** A remove cover 2 (5, fixes 9, gap 2.8); B open a 2 m gap in wall 12 at 1.5 m and remove cover 2 (10, fixes 9, gap 0.9); neither breaks a rule | yes | yes: same chips and breaks, 0 misses each, 1.8 points fairer | A only |
| 2 | As 1, but A's gap is 4.5 (B 3.6 points fairer), or B also fixes rule 3 | yes | no | both |
| 3 | A breaks rule 7 (suggest); B is A plus a gap in wall 12 that keeps rule 7 passing | yes | no: B breaks less | both |
| 4 | A breaks nothing; B is A plus a gap in wall 12, breaks rule 7, 2 points fairer | yes | yes | A only |
| 5 | Round 1: A move spawn B 6 m right (2.5); B move spawn B 5 m right and 1 m up (ends 1.4 m apart) and spawn A 2 m down (3.77); same chips, 1 point fairer | yes | yes | A only. With B's spawn B ending 2 m from A's: not contained, both |
| 6 | A remove cover 2; B remove cover 3 and open a gap in wall 12. Or A shorten wall 12 at end a by 2 m; B open a 2 m gap at that end and remove cover 2 | no: another cover; another kind | – | both |
| 7 | A shrink cover 1 to 70%; B shrink cover 1 to 50% (one change each) | no: same number of changes (#588 and #589 handle those) | – | both, unless those merged them |
| 8 | Map unfair now (gap 9). A fixes 9, re-test 57% (gap 7, unfair); B is A plus a gap in wall 12, 54% (gap 4, fair), so B also fixes 12. Or A 66% (far, 2 misses), B 64% (unfair, 1 miss), 2 points fairer | yes | no: B fixes 12; B has fewer misses | both |
| 9 | **Chain:** A remove cover 2 (5, gap 3.0); B = A plus a gap in wall 12 (10, gap 1.5); C = B plus a new wall (15, gap 0.0) | B ⊇ A, C ⊇ A | B: yes (1.5 fairer), dropped; C against A (B is gone): exactly 3.0 fairer, no | A and C. With C's gap 1.0: A only |
| 10 | **B ranked first:** all fix 9, 0 misses. C another change (20, gap 1.0); B = A plus a gap (10, gap 3.5); A (5, gap 5.0). Ranked B, C, A (the band reaches 4.0: B and C by cost, A after) | B ⊇ A | yes: 1.5 points fairer | C, A: the top card changes (choice 1) |
| 11 | As 1, but rule 11 (suggest) fails now and passes after B only | yes | no: B fixes rule 11 | both (choice 2) |

## Checked

Cases 1-11 are unit tests on `Option` objects (case 1 with the live run's actions and re-test shares). The live run's two cards also passed the rules check on its stored maps: rule 9 fixed by both, no rule broken, every rule's value the same. The three recorded fix runs replay with the same cards and approvals. Their only contained pairs are in paper round 3, where "add a full cover 0.8 x 1.9 m near spawn B" is contained twice, and both bigger cards stay: one also fixes rule 9, the other fixes suggest rules 4 and 11 (it would go if only the chips counted) ([eval log](../evals/changes.md)).
