# Round 3 fills a narrow gap with cover (#618)

**Decision (user, 2026-12-04; every proposed choice below confirmed).** Cases measured on 2026-12-04 with the rules engine and round 3 validation (`validated`); no bots, no model call. Code: `app/fixes/gap_cover.py`, `fillers` called by `run_fix_round` (`app/fixes/round.py`), played with `BotRound.test(..., exact=True)`; rule 9's gaps from `passage_gaps` in `app/rules/rule_passage_width.py`; tests in `test_gap_cover.py` (the live map is `fixtures/gap-cover-live.layout.json`).

**Why.** In live run `f69bc3d03b79` (map version 3) rule 9 failed on one 1.7 m gap, between the wall end at (46.0, 37.3) and the bottom edge of the low cover right of X. Round 3 found no safe change: Luna moved that cover twice and validation refused both moves, because the cover already stands 3.17 m from X and a moved cover's new outline must keep 4 m ("changed cover 2 is 2.95 m from X", "... 3.67 m from X"; reproduced with today's validation on version 3, as the run doesn't keep validation's reasons). Luna never tried to fill the gap, and rule 9's text says "close it with a wall", which only round 4 can do. A low cover in the gap passes every check and fixes rule 9. Filling a gap is checkable geometry, so code builds it (as the Openings fences, [fix-rounds.md](fix-rounds.md#a-low-fence-across-an-opening-260)); the bots judge it like any proposal.

## The rule

1. **Which gaps.** Every passage rule 9 reports on the current map, narrowest first, at most 3: cover to wall, cover to cover, wall to wall, and a cover or wall to an open edge's barrier line. Rule 9 counts only ways through, so every filler cuts some floor off or makes a walk more than 10 m longer; the checks and the bots judge that.
2. **Shape.** A low cover, a rectangle along the gap line (square to the axes when the gap is within 5° of one, as hand-drawn lines wobble; then its corners lie on 0.1 m, outward along the gap and to the nearest across it; a turned one's on 0.01 m). Along the gap it reaches 0.2 m into each side (a wall's centre line; up to 0.3 m once rounded out), so no slit is left beside it. Across the gap, the smallest first:
   - a **plug** 0.5 m deep (the smallest cover side) with 0.1 m behind the gap line, on the side away from the nearest spawn or X, then on the other side;
   - the **whole narrow stretch**: all the floor where the two sides are less than 2 m apart, up to 6 m (the largest cover side). A lane (2 m or longer) needs this: a plug leaves a dead-end lane, which rule 9 still counts.
3. **Accepted** is the first placement that passes round 3 validation (bounds, keep-out, the outside answers, no must rule worse, both spawns still walk to X) **and** after which rule 9 no longer reports that passage. Validation alone would accept a filler that changes nothing.
4. **Low, not tall.** Rule 9 is about walking. A low cover blocks the way but not sight, so the sight rules (2, 3, 5, 8) read as before, and it costs 3 instead of 4.
5. **Keep-out, new against moved.** The filler is a new cover, so its whole outline must stay 4 m from each spawn and X, like every new cover. The cover or wall beside the gap is not changed, so its own distance to X does not count. That is the difference from the live run: a moved cover is measured at its new place, so a cover already inside 4 m can't be moved a little. When no placement clears 4 m there is no filler (no snap either: a snapped filler would leave the gap), and rule 9 waits for round 4.
6. **The only way through.** A filler that cuts a spawn off X is refused ("spawn A can't walk to X after the change"); one that seals a large area off, or makes another must rule fail or get worse, is refused by the same checks.
7. **Two or more gaps.** Each filler alone, and when 2 or 3 pass alone, one more proposal with all of them. One filler of two passages leaves rule 9 failing, so alone it gets a card only if it is 3 points fairer.
8. **With Luna's proposals.** Built, checked and played by the bots at the start of round 3, before call 1 (choice 4), as extra proposals; ranked with Luna's, the best 3 re-tested, a card only when it improves on the map (as every option). So a call that stops (budget, failed request) still leaves the fillers' cards. No variants: shrunk or moved, it opens the slit again. If a filler meets the goal on its first play, Luna is not called this round. Luna is not told: fillers stay out of call 2's earlier results and refusals, so her requests and recordings are unchanged. The card is the usual add-cover card ("Add a low cover 0.5 x 2.2 m at ..., ... m from X"; no new wording), change cost 3 per filler.
9. **Limits, counted, never timed.** At most 3 placements for each of at most 3 passages, so 9 rules checks, plus one for all together. On a map of 100,000 cells or more (where one rules check can take 12.5 s and snap is off) only the first placement of each passage is offered, without the rule 9 test of step 3: the round validates it in the bots' pool like any proposal. In stub mode (`FIX_ROUNDS=stub`) there are no fillers.

## Rule 9's text in round 3

The replay key is a hash of the whole request body (`request_key` in `app/llm/recording.py`). Rule 9's text reaches Luna in the map text and in `rule_check` replies, and "close it with a wall" sits in 19 recorded Luna requests, so changing the rule's own text breaks those recordings and needs a paid re-record.

So the rule keeps its text, and code words it for the round where it is shown: the round's message (`escalation` and its details, built in `app/fixes/outcome.py`) reads "widen it to at least 2.0 m or close it with cover or a wall" when the next round is 3 (the round fills it with cover; round 4 can add a wall), and keeps "close it with a wall" before round 4. The check panel and the chips' tooltips still show the rule's own text.

## Cases

Rows 2 to 11 are on a 50 × 30 m room (walls from (5, 5) to (55, 35)), with a wall at x 30 from y 12 to 26 and a 6.6 m way round above it; spawns at (10, 20) and (50, 20), X at (42, 10) unless named. "Fixes 9" means rule 9 reports nothing after and no must rule is worse.

| # | Gap | Placements tried | Result |
|---|---|---|---|
| 1 | **Live run, version 3:** cover right of X to the end of wall 12, 1.7 m at (46.0, 36.3); that cover 3.17 m from X | plug on the far side from X (x 45.9–46.4, y 35.2–37.4) | **Low cover 0.5 × 2.2 m at (46.15, 36.3) ("Add a low cover 0.5 x 2.2 m at (46.1, 36.3), 5.3 m from X"): valid, fixes 9**, no must rule fails. The near-side plug is valid too; the whole stretch (x 44.7–46.3) is refused, 3.48 m from X. The hand-made 1.4 × 2.0 m at (46.6, 36.4) is valid too (choice 1) |
| 2 | Cover to a wall end, 1.5 m, a door | plug 0.5 × 1.9 m | Valid, fixes 9 |
| 3 | Cover 1.5 m beside a wall, a 6 m lane | plugs at the lane's end or middle; then the whole lane, 2.1 × 6 m | Plugs: valid, but rule 9 still counts the dead-end lane. Whole lane: valid, fixes 9 |
| 4 | The same, a 9 m lane | the whole lane would be 9 m | No filler: over 6 m. Round 4 |
| 5 | Two 4 × 2 m covers, a 1.3 m slot 4 m long | plug at the end; then the whole slot, 4 × 1.9 m | Plug: rule 9 still counts the slot. Slot: valid, fixes 9 |
| 6 | A cover turned 30° to a wall end, 1.9 m, gap at 60° | turned plug along the gap | Valid, fixes 9 |
| 7 | Two walls, a 1.5 m door; the walk round is about 20 m (given) | plug in the door | Valid, fixes 9. The door is closed; the card shows it |
| 8 | Two walls, a 1.5 m door that is the only way to X | plug in the door | Refused: "spawn A can't walk to X after the change". No filler |
| 9 | Row 2 with X at (33, 25), 3 m from the gap | far plug, near plug, whole stretch | All refused: 3.07, 2.79 and 2.88 m from X. No filler; round 4 |
| 10 | Row 2 with spawn A at (25.7, 26.5) | far plug | Valid, fixes 9 (and rule 1). The near plug would be refused, 3.9 m from spawn A |
| 11 | Row 2's cover ends 1.5 m short of the outer wall: a second gap below it | each alone; both together | Each alone: valid, rule 9 2 → 1, still failing. Both: valid, fixes 9 |
| 12 | U map open at the top: a 6 m cover 1.7 m from the barrier line | the whole lane up to the barrier line (measured by hand as 6 × 2.1 m; the test checks the code's) | Valid, fixes 9 |

**Live map with real bots (2026-12-04; the map 4000 rounds a side on seeds 0 and 1, each filler 1000 then a 4000 re-test on the round's seeds):** the map now plays fair, team A 52.0% as laid out, 47.4% swapped (gap 2.6). Every filler fixes rule 9 but tips the play: the plug 43.2% / 56.2% (gap 6.8), the near-side plug 43.2% / 56.2% (6.8), the hand-made 1.4 × 2.0 m 44.3% / 54.7% (5.7). Each trades rule 9 for an unfair play, one miss for another, so **none gets a card** there and round 3 still finds no safe change; the bots, not the geometry, refuse it. The other rows' bots were not played. **Sweep:** over the 250 rule 9 case layouts that fail it (`tests/rule9_cases.py`), `fillers` never raises; 107 get a filler, each lowers rule 9's count, and 4 all-together proposals are refused because both doors closed cut a spawn off X (the round refuses them like any proposal). At most 2.4 s per map. **Paper sample, recorded run (replayed):** it enters round 3 with rules 3 and 9 failing. The filler is a low cover 2.1 × 0.5 m at (61.2, 17.6); it fixes rule 9 only and becomes card 2, behind the recorded card that fixes both, which is still approved. Luna's 23 requests and $0.014112 are unchanged, as the filler never reaches her. The run's new bot games are recorded in `bot_games.json`.

## Choices (confirmed by the user, 2026-12-04)

1. **Plug depth:** 0.5 m, the smallest change (chosen), not flush with the cover's far edge, as the hand-made 1.4 × 2.0 m filler. Both are valid on the live map.
2. **Doors between two walls:** offered in round 3 (chosen: the user approves every card, and round 4 can still widen a door that was skipped), not left to round 4 alone. Refused when the door is the only way to X (row 8).
3. **Rule 9's words:** round 3's message only (chosen, no re-record), not the rule's own text everywhere (19 recordings would break; a re-record is a paid live run). So three places in round 3 still don't name cover: the check panel and the chips' tooltips (the rule's own text), and the message when rule 9 is the third failing rule or later (it then shows only the rule's name). Those are a follow-up issue.
4. **When fillers play:** before call 1, so a filler that meets the goal saves the round's Luna calls (the live round 3 spent $0.0078) and a stopped call keeps their cards (chosen), not alongside call 1's proposals.
