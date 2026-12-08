# One more round for an open suggestion (#839)

**Proposed 2026-12-08, not built.** The user has decided two parts (2026-12-08): the extra round is **optional**, a question with Yes and No, and **Yes jumps to the first unused round kind that can fix the open suggestion**, not to the next kind in order. The rest waits for the user's OK, case table first. No model was called to measure it.

## Short version

- **When:** the goal is met (every must rule passes, bots say fair), rule 8 (No extreme sightlines) still fails, and round 3 (Obstacles) or round 4 (Structure) hasn't run yet. The app then asks, before the Openings step, whether to try one more round. No builds the scene as today.
- **Which round:** the first unused of round 3 and round 4. Only a full cover or a wall cuts a line of sight. Moving a spawn or X almost never does.
- **A kept card**, on its re-test: every must rule still passes, the bots still say fair (clearly, not borderline), and rule 8 is fixed or clearly better (the line at least 5 m shorter; the duel's view at most half and 7 m or less). No suggestion that passes now may fail.
- **No card:** the map stays, one plain line says so, and the run goes on to Openings and the scene. If the other kind is still unused, the question comes again.
- **Cost:** a round takes about 100 s and $0.002–0.007, capped at $0.02 like every round. Only rule 8 starts the round, for now.

## Why

The walkthrough of 2026-12-08 on the whiteboard sample (run 976590041466, live):

1. Round 1 (spawns) found no safe change.
2. Round 2 moved X 2.6 m.
3. Round 3 played code's own gap cover (low, 0.5 × 2.2 m, 5.6 m from X), with no model request.

The bots then said fair (50.0% as laid out, 51.9% swapped, 49.0% pooled) and every must rule passed, so the run stopped. Round 4 (walls) never ran. Rule 8 kept two problems:

- **The long line:** 47.6 m, from spawn A's walk at (23.2, 33.2) to (69.6, 22.3).
- **The duel:** both teams' ways see each other across X, for 14 m of A's walk and 13 m of B's. The longest duel line is 39.5 m. The duel's **view** is the smaller of the two (13 m here), the number rule 8 judges (pass at 2 m or less).

This is the normal case, not a corner case. Rule 8 fails on every map measured here, including the final map of all three recorded fix runs (below). Today a suggestion never starts or ranks a round ([F7](fix-rounds.md#fairness-counts-as-one-failing-rule-decided-2026-11-27-309)), so once the goal is met nothing can fix it.

## The rule

1. **When the question comes:** after a playtest that meets the goal ([`goal_is_met`](fix-rounds.md#round-outcome-and-escalation-message-2026-11-27)), when all three hold:
   - rule 8 fails, on either of its checks (the long line, or the duel across X);
   - round 3 or round 4 hasn't run in this pass. A round has run once its cards or "no safe change" were shown. A round that was jumped over has not run;
   - the user hasn't said No to this question in this pass.

   The question comes before the Openings step, because after Openings no fix round starts again. If the goal is met and no line-cutting round is left, nothing is asked: Openings and the scene come as today. A saved edit starts a new pass, so the question can come again.
2. **The question** is a new question kind, like `openings`. Code writes every word; no model is called.
   - **Title:** "Every must rule passes and the bots say fair"
   - **Body:** "A suggestion is still open. It isn't needed to finish, but one more round may fix it:" (with more than one: "Some suggestions are still open. They aren't needed to finish, but one more round may fix rule 8:") Then one line per failing suggestion, rule 8 first, each with its short name from the Rules list and the first sentence of its own explanation. Rule 8 gets one line for each failing check. A failing suggestion the round doesn't aim at ends with "(this round doesn't aim at it)".
   - **The round:** "Round 4, Structure, may add, shorten or remove walls or open a gap to cut the line." For round 3: "Round 3, Obstacles, may add, move, resize or raise cover to cut the line."
   - **Cost and time:** "About 2 minutes, usually under 1 cent (at most 2 cents). A change must keep every must rule and a fair play, so the round may find nothing. Nothing changes until you approve a card."
   - **Buttons:** "Try round 4" (primary) and "No, build the scene". Nothing is answered on the user's behalf; the question waits like any other.
3. **On No:** Openings, then the scene, exactly as today. The scene has no note, because the goal is met. The round history gets the line "Suggestions left open: rule 8".
4. **On Yes, which round runs:** the first unused of round 3 (Obstacles) and round 4 (Structure), in that order (the user's choice b). Rounds 1 and 2 never start for rule 8. On whiteboard-round-3, 0 of 112 X moves within 6 m fixed the duel, and only 1 of 83 spawn moves did ([duel-across-x](duel-across-x.md#what-a-fix-may-do)). Moving a spawn or X puts nothing in a line's way. A jumped-over round (round 2, when the goal was met after round 1) never runs in this pass and is left out of the round history.
5. **How the round works:** like every round: 2 calls, the bots, the re-test, then 1–3 cards. Five things change:
   - **The agent is told the aim.** Luna's round section says that every must rule passes, the play is fair, this round aims at suggestion 8, and a fix must keep both. Normal rounds leave that slot empty, so their prompt text stays the same.
   - **First-play ranking:** options that meet point 6 on their first play come first. Within those, the ones that fix rule 8 go before the ones that make it clearly better, and the usual order (fewest misses, then gap and cost) decides the rest. So the 3 re-test places go to options that touch rule 8. Today's ranking would give them to the cheapest fair options, because every option misses nothing.
   - **Keeping a card:** the test in point 6 replaces "improves" (fewer misses, or 3 points fairer). Measured against a map that already meets the goal, "improves" would keep nothing.
   - **The round's goal:** this decides when call 2 is skipped. It becomes point 6 on the first play, instead of `goal_is_met`.
   - **On the first play** (1000 rounds a side) point 6's fairness is the point estimate only (`is_fair`): the borderline label exists only at 4000 rounds a side ([#587](fix-rounds.md#a-share-near-the-fair-line-says-borderline-587)). "Clearly fair" is checked on the re-test.
   - Code's own gap fillers (round 3) don't apply: rule 9 passes, so there are none.
6. **A kept card** must, on its re-test (4000 rounds a side, as every card):
   - **Keep every must rule passing.** Validation already refuses a change that breaks one.
   - **Stay clearly fair:** `is_fair` on the point estimate (all three shares in 45–55%) and not borderline ([#647](fix-rounds.md#x-and-the-spawns-spread-05-m-a-play-on-the-edge-says-borderline-647)). This is stricter than the goal, because the map already meets the goal and the round must not put that at risk (point 9).
   - **Fix rule 8 or make it clearly better.** Each failing check must be fixed or clearly better, and a passing check must still pass:
     - **Long line:** fixed at 40 m or less. Clearly better at 5 m or more shorter. Rule 8 samples the walk every 2 m, so 5 m is more than two steps of noise; it is also an eighth of the limit.
     - **Duel across X:** fixed at 2 m of view or less. Clearly better at no more than half the view before, and 7 m or less. On whiteboard-round-3, screens that left 3–7 m of view cut the kills shot far across X from 74% to 8–9%. A wall change that left 9 m kept 70% ([duel-across-x](duel-across-x.md#bot-evidence)).
   - **Break no suggestion:** every suggestion that passes now must still pass. Whether to refuse such a card or show it with #619's "Breaks" chip is open question 3.
7. **The card text** is #640's, written by code:
   - Fixed: "Fixes suggestion 8 (No extreme sightlines): longest sight line 47.6 m → 39.6 m, limit 40 m."
   - Clearly better: "Improves rule 8 (No extreme sightlines, suggestion): longest sight line 47.6 m → 42.4 m, limit 40 m."
   - **New, the duel clause:** rule 8's number is the long line only, so the duel gets a clause of its own: "far duel across X: 13 m → 3 m of walk in view, limit 2 m". #640's text counts any shown change as an improvement. The text doesn't change, but the round keeps a card only when point 6 holds.

   The round's escalation line: "The goal is met. This round aims at suggestion 8 (No extreme sightlines): a 47.6 m clear line of sight, keep it under 40 m." The rule's full explanation is folded under it, as today.
8. **When no card is found:** "No change cut the long sight line and kept every must rule and a clearly fair play. The map stays as it is." The only button is "Continue" (the Skip answer). Then, if the other line-cutting kind is unused, the question comes again (point 1); otherwise Openings and the scene. Skip on a round with cards does the same, Stop builds the scene, and Try again works as today (a fresh budget, only on a click).
9. **After an approval,** check and playtest run as after any card. If the goal is still met and rule 8 still fails, the question may come again. If the goal is still met and rule 8 passes, Openings come next. **If the fresh playtest says unfair** although the card's re-test said fair (the dice differ between runs), the goal is missed. The run then goes on as today: the next round in order with today's escalation, or the scene with its note when round 4 was the last. So an optional round can turn a finished map into one that misses the goal. The strict fairness in point 6 makes that rarer, but it can still happen. Open question 4 asks where the run goes after a jump.
10. **History:** the round's entry reads "Round 4: Structure (for suggestion 8)", then the chosen card and its cost, "Skipped" or "No safe change", as today.
11. **Cost and time,** from the run's logs and the recorded runs: in the walkthrough, one round's `propose_fixes` took 100.9 s and $0.0049, another 103.8 s and $0.0037. Recorded rounds cost $0.0019–0.0069. The round budget stays $0.02 per try, hence the hint "about 2 minutes, usually under 1 cent (at most 2 cents)". A pass gets at most two extra rounds (3 and 4).
12. **Rule 8 only.** The question lists every failing suggestion, but only rule 8 starts the round, and only rule 8 is its aim. Rules 4 and 7 (cover, round 3) and rule 11 (spawns and X, rounds 1 and 2) also fail on the final maps below. Each would need its own "clearly better" and its own round kinds, so they are follow-ups, once rule 8's round has been tried live.

## Measured

Everything here is free: the rules engine and the bots, no model call. The final maps are the walkthrough's version 3, read from the run's checkpoint, and the three recorded fix runs, replayed offline with a fake key and the recorded answers.

**Every map fails rule 8:**

| Map | Failing must | Failing suggestions | Rule 8: longest line | Duel view A / B (longest duel line) |
|---|---|---|---|---|
| Walkthrough final (v3), goal met after round 3 | none | 8 | 47.6 m, A's walk | 14 / 13 m (39.5 m) |
| Recorded paper, goal met after round 3 | none | 4, 8, 11 | 50.3 m, B's walk | 17 / 8 m (37.2 m) |
| Recorded no cover on A, goal met after round 3 | none | 4, 7, 8 | 56.6 m, A's walk | 16 / 16 m (41.4 m) |
| Recorded X near B, goal met after round 2 | none | 8, 11 | 57.3 m, B's walk | passes (19 / 1 m) |
| Paper sample as drawn | 1, 2, 3, 5, 9 | 4, 8, 11 | 49.1 m | passes |
| Digital sample | 3 | 8 | 47.0 m | 11 / 8 m (30.3 m) |
| Whiteboard sample | none | 8, 11 | 46.1 m | 11 / 17 m (38.8 m) |
| whiteboard-round-3 | 9 | 8 | 47.6 m | 14 / 14 m (39.5 m) |
| Arena | none | 8 | 52.3 m | 12 / 20 m (43.0 m) |
| Planted no cover on A / X near B, as drawn | none | 4, 7, 8 / 8, 11 | 56.6 / 64.5 m | 16 / 16 m / passes |

So with this rule, every recorded run would get the question: paper and no cover on A for round 4, X near B for round 3.

**One wall across the lines, on the walkthrough's final map** (round 4, the issue's case):

- **Tried:** walls 4, 6, 8 and 11.9 m long, across rule 8's long line and its duel line every 1 m, square to the line and turned ±35°. About 900 walls, run in time-capped parts of 18 s, so a few metres of a line may have been cut short at a cap. The rules engine checked each one with validation.
- **Refused:** about half, mostly by rule 9, because a wall left a new narrow passage.
- **Rule 8 fixed:** only 4 walls, all 8 m long at about (48–50, 27), east of X, two found from each line. All four also break rule 11 (Similar timing to X), which passed before.
- **Clearly better:** about 20 walls of 6–8 m at about (35, 30), west of X. The line goes 47.6 → 42.4 m and the duel view 13 → 3–6 m, and no suggestion breaks.
- **The bots** (re-test settings: 4000 rounds a side, seed 1450): the map as it is plays 49.7 / 50.8 / 49.5%. The wall that fixes rule 8 plays 73.6 / 25.6 / 74.0%. Two clearly better walls, neighbours at about (35, 30), play 9.6 / 90.2 / 9.7% and 16.0 / 83.5 / 16.2%. **None of the three played stays fair:** each wall that cuts the line also cuts into a team's way to X. Only these three were played.

**One full cover** (round 3), from [duel-across-x](duel-across-x.md#what-a-fix-may-do), on whiteboard-round-3 (an earlier whiteboard run's map with the same 47.6 m line):

- 74 of 2138 full covers pass the duel check; almost all are screens of 1 × 8 or 2 × 6 m, 4–14 m east of X. Round 3 can add the 2 × 6 m ones but not the 1 × 8 m ones: a new cover's sides are at most 6 m.
- The three screens that were played also pass the long line. Spawn A's side wins 52.7%, 53.7% and 66.7% of them (pooled share only, 5 seeds, 1000 rounds a side, on a map that still fails rule 9), so two of them have a pooled share inside 45–55%.

**What it means:** a screen of full cover is where a fair card most likely comes from. In the issue's own case only round 4 is left, and there the walls measured either break rule 11 or, in the three played, swing the play far off, so that round may well show "No change cut the long sight line". That is why the question says the round may find nothing. Nothing here measures what Luna would propose; this sweep only shows that single walls are a hard case.

## Cases

"Unused" means the round hasn't run in this pass. Numbers are the walkthrough's unless a row says otherwise. Rows marked *given* use made-up numbers.

| # | Situation | What happens | Why |
|---|---|---|---|
| 1 | Walkthrough: goal met after round 3; rule 8 fails (47.6 m, duel 14 / 13 m); round 4 unused | Question: "Try round 4" / "No, build the scene"; the body lists rule 8's line and its duel | The issue's case |
| 2 | Same; the user clicks No | Openings, then the scene, no note; history: "Suggestions left open: rule 8" | The round is optional, as the user asked |
| 3 | Recorded X near B: goal met after round 2; rule 8 fails on the long line only (57.3 m), the duel passes; rule 11 fails too | The question offers round 3; rule 11's line ends "(this round doesn't aim at it)". A kept card brings the line to 52.3 m or less, and the duel still passes | Round 3 is the first unused kind that can cut a line |
| 4 | Goal met after round 1, or right after the first playtest (*given*) | The question offers round 3. Round 2 (X) is jumped over and doesn't run in this pass | The user's choice b: moving X cut no line (0 of 112) |
| 5 | Goal met after round 4, rule 8 fails; or goal met, rule 8 passes, rules 4 and 11 fail (*given*) | No question: Openings and the scene, as today | No line-cutting round is left / only rule 8 starts the round |
| 6 | Duel only: long line 38 m (passes), duel 12 / 12 m (*given*) | The question comes (the duel is part of rule 8). A kept card brings the view to 6 m or less and keeps the line at 40 m or less; its text has only the duel clause | Rule 8's number passes, so the duel clause carries the card |
| 7 | Round 4 card: a wall; re-test 49.5 / 50.6 / 49.8%, clearly fair; line 47.6 → 39.6 m, duel 13 → 0 m (*given*) | Kept, shown first: "Fixes suggestion 8 (No extreme sightlines): longest sight line 47.6 m → 39.6 m ... far duel across X: 13 m → 0 m ..." | Fixed, musts pass, fair |
| 8 | Card: line 47.6 → 42.4 m, duel 13 → 3 m, fair (*given* shares; the walls measured above were far off) | Kept, after any card that fixes rule 8: "Improves rule 8 (No extreme sightlines, suggestion): ..." | 5.2 m shorter; the duel view is under half and 7 m or less |
| 9 | Cards that fail point 6: line 47.6 → 44.0 m with the duel unchanged; or rule 8 fixed but the re-test reads 74.0% (measured, the east wall); or fair but borderline; or rule 11 fails after | Not kept | Not clearly better / not fair / not clearly fair / a new failing suggestion |
| 10 | No card in an extra round 3 (goal met after round 2); round 4 unused | "No change cut the long sight line ... The map stays as it is." Continue brings the question again, now for round 4 | Each kind runs once; the user decides each extra round |
| 11 | Extra round 4 card approved, but the fresh playtest reads 44.7% swapped (*given*) | The goal is missed and no round is left: the scene, with today's note "rule 12 still fails ..." | The goal comes first, as it does today; point 6's clear fairness makes this rarer |
| 12 | Goal met after round 1; extra round 3 approved; the fresh playtest is unfair (*given*) | Round 4 next, in order, with today's escalation; round 2 stays jumped over (open question 4) | Rounds only go forward |

## Open questions (recommended answer first)

1. **After an extra round 3 that leaves rule 8 failing, ask again for round 4?** Recommended: yes. Each ask is the user's choice and costs at most $0.02. Each kind still runs once, so a pass gets at most two asks. *Not chosen:* one extra round only (the issue says "one more round"); then a clearly better round 3 card would end the run with round 4 never tried.
2. **Default button.** Recommended: "Try round N" is the primary (highlighted) button, but nothing happens until a click. The user asked for this round, and it costs under a cent. *Not chosen:* "No, build the scene" as the primary button, the safer default for a paid step.
3. **A card that fixes rule 8 but breaks another suggestion: refuse it, or show it with #619's "Breaks" chip?** Recommended: refuse it, because the round exists for the suggestions. On the walkthrough map the only four walls that fix rule 8 all break rule 11, so with this answer they get no card. (The one played reads 74%, so the fairness check would drop it anyway.) *Not chosen:* show them with the chip and let the user weigh it.
4. **The goal is lost after a jump (case 12): forward to the next round in order, or back to the cheapest unused kind (round 2)?** Recommended: forward only. Rounds keep one direction, and the history reads in order. *Not chosen:* back to round 2. That keeps "cheapest first", but the rounds would then run out of order.
5. **Clear fairness for a kept card (point 6) instead of the goal's test, which lets a borderline fair play through.** Recommended: clear. The map already meets the goal, and a borderline card is the one most likely to read unfair at the next playtest (case 11). The walkthrough map itself is clearly fair (its playtest's likely range is 45.1–53.0%; 45.8–53.1% in the replay here), so this refuses nothing that is as fair as the map. *Not chosen:* the goal's test, which would be the same test everywhere.
6. **"Clearly better" for rule 8:** recommended as point 6 has it: the long line at least 5 m shorter; the duel view at most half and 7 m or less; every failing check fixed or clearly better. *Not chosen:* fixed only. On the walkthrough map only 4 of about 900 walls fix it, and all four break rule 11. Also not chosen: any improvement at all, since a 1 m shorter line is within the grid's noise.
7. **Should code place its own screen before the agent?** Recommended: not now. Code could search full covers and walls itself, like the rule-9 gap cover; the sweep above checked about 900 walls in about a minute and a half. First see what the agent finds once its prompt names the aim. If it misses, a code screen becomes a follow-up issue.

## When it is built

- **Recordings:** the recorded-run harness answers the new question "No", so the three recorded runs replay unchanged at $0. A test of the Yes path needs one newly recorded round, about $0.005, asked first. The prompt's round section gains one slot that is empty in normal rounds (as `{past_fixes}` is), so their recorded requests stay the same.
- **Eval log:** fix rounds are not the reader, the rules, the map area or the bots, so no row goes in `docs/evals/changes.md`.
- **Docs, in the same PR:** [fix-rounds.md](fix-rounds.md) round flow point 1, [design.md](../design.md)'s fix-round lines and [ui.md](../ui.md) for the question.
