# Extra rounds for an open suggestion (#839)

**Confirmed by the user 2026-12-08, built.** Once the goal is met, the app may offer up to two extra fix rounds aimed at rule 8 (No extreme sightlines). Each is optional: the user says Yes or No. No model was called to measure it.

## Short version

- **When:** the goal is met (every must rule passes, bots say fair) and rule 8 still fails, on its long line or its duel across X. The app asks before the Openings step. No builds the scene exactly as today.
- **What runs:** an extra round, "Suggestions", on top of the 4 normal rounds. It may change **cover and walls together** (round 3's and round 4's actions), even if those rounds already ran. Its prompt names rule 8 as the aim.
- **A kept card**, on its re-test: every must rule still passes, the bots say **clearly fair** (45-55% on all three shares, not borderline), rule 8 is fixed or clearly better (the line at least 5 m shorter, or the duel's view at most half and 7 m or less, while the other failing part gets no worse), and no suggestion that passes now fails.
- **Twice at most:** when the extra round finds no card, or leaves rule 8 failing, the question comes once more. No always ends it.
- **Cost:** a round takes about 100 s and usually under $0.01, capped at $0.02 like every round. Only rule 8 starts it, for now.

## Why

The walkthrough of 2026-12-08 on the whiteboard sample (run 976590041466, live):

1. Round 1 (spawns) found no safe change.
2. Round 2 moved X 2.6 m.
3. Round 3 played code's own gap cover (low, 0.5 × 2.2 m, 5.6 m from X), with no model request.

The bots then said fair (50.0% as laid out, 51.9% swapped, 49.0% pooled) and every must rule passed, so the run stopped. Round 4 (walls) never ran. Rule 8 kept two problems:

- **The long line:** 47.6 m, from spawn A's walk at (23.2, 33.2) to (69.6, 22.3).
- **The duel:** both teams' ways see each other across X, for 14 m of A's walk and 13 m of B's. The longest duel line is 39.5 m. The duel's **view** is the smaller of the two (13 m here), the number rule 8 judges (pass at 2 m or less).

This is the normal case, not a corner case. Rule 8 fails on every map measured here, including the final map of all three recorded fix runs (below). Before this, a suggestion never started or ranked a round ([F7](fix-rounds.md#fairness-counts-as-one-failing-rule-decided-2026-11-27-309)), so once the goal was met nothing could fix it.

## The rule

1. **When the question comes:** after a playtest that meets the goal ([`goal_is_met`](fix-rounds.md#round-outcome-and-escalation-message-2026-11-27)), when all three hold:
   - rule 8 fails, on either of its checks (the long line, or the duel across X);
   - fewer than two extra rounds have run in this pass (a round has run once its cards or "no safe change" were answered);
   - the user hasn't said No to this question in this pass.

   It comes before the Openings step, because after Openings no fix round starts again. It may come right after the first playtest or after any normal round. A saved edit starts a new pass, so the question (and a No) start over on the edited map: "at most two per run" means per pass (confirmed by the user 2026-12-08).
2. **The question** is a new question kind, `suggestions`. Code writes every word; no model is called.
   - **Title:** "Try another fix round?"
   - **Body:** "All must rules are fixed and the bots say fair, but a suggested rule is still open:" ("some suggested rules are" with more than one), then one entry per failing suggestion, rule 8 first: its number and short name, and below it one short line per failing check (rule 8 has two checks, the long sight line and the duel across X, and shows once with both lines; #887). A suggestion the round doesn't aim at is marked "this round doesn't aim at it".
   - **Hint:** "Another round takes about 100 s and usually costs under $0.01 (at most $0.02). It may change cover and walls together, and it may find nothing: a change must keep every must rule and a clearly fair play. Nothing changes until you approve a card." The second ask adds "This is the last extra round."
   - **Buttons:** "Try another round" (primary) and "No, build the scene". Nothing is answered on the user's behalf.
3. **On No:** Openings, then the scene, exactly as today. The scene has no note (the goal is met). The round history gets the line "Suggestions left open: rule 8".
4. **On Yes:** the extra round runs like every round (2 calls, the bots, the re-test, 1-3 cards), with these differences:
   - **Actions:** round 3's and round 4's together (add, move, resize or raise cover; add, shorten or remove walls, open a gap, remove cover). Its own prompt section (`prompts/fix_suggestion.md`) says that every must rule passes, the play is fair, the round aims at rule 8, and a fix must keep both. The normal rounds' prompt is unchanged.
   - **First-play ranking:** options that meet point 5 on their first play come first; within those, the ones that fix rule 8 before the ones that make it clearly better; the usual order (fewest misses, then gap and cost) decides the rest. On the first play (1000 rounds a side) fairness is the point estimate only (`is_fair`): the borderline label needs 4000 rounds a side. An option that meets point 5 on its first play skips call 2, as one that meets the goal does in a normal round.
   - **Keeping a card:** point 5 replaces "improves" (fewer misses, or 3 points fairer), which would keep nothing on a map that already meets the goal.
   - **No memory, no gap fillers:** past fixes are kept per normal round, and rule 9 passes, so code has no gap cover to offer.
5. **A kept card** must, on its re-test (4000 rounds a side):
   - **Keep every must rule passing** (validation already refuses a change that breaks one).
   - **Stay clearly fair:** `is_fair` (all three shares in 45-55%) and not borderline. Stricter than the goal, because the map already meets it and the round must not put that at risk (point 8).
   - **Fix rule 8 or make it clearly better.** At least one failing check is fixed or clearly better, the other failing check gets no worse (the line no longer, the view no larger), and a passing check still passes. A card that fixes rule 8 fully still ranks first:
     - **Long line:** fixed at 40 m or less; clearly better at 5 m or more shorter. Rule 8 samples the walk every 2 m, so 5 m is more than two steps of noise; it is also an eighth of the limit.
     - **Duel across X:** fixed at 2 m of view or less; clearly better at no more than half the view before, and 7 m or less. On whiteboard-round-3, screens that left 3-7 m of view cut the kills shot far across X from 74% to 8-9%; a wall change that left 9 m kept 70% ([duel-across-x](duel-across-x.md#bot-evidence)).
   - **Break no suggestion:** a card that makes a suggestion fail that passes now is refused, not shown.
6. **The card text** is code's (#640's), with a duel clause, because rule 8's number is the long line only. A clause is shown for each check that failed before:
   - Fixed: "Fixes suggestion 8 (No extreme sightlines): longest sight line 47.6 m → 39.6 m, limit 40 m; far duel across X: 13 m → 0 m of walk in view, limit 2 m."
   - Clearly better: "Improves rule 8 (No extreme sightlines, suggestion): ..." with the same clauses.

   The round's escalation line: "The goal is met. This round aims at suggestion 8 (No extreme sightlines): " and the first sentence of each failing check. The rule's full explanation is folded under it, as today.
7. **No card:** the dialog says "No change fixed rule 8 and kept every must rule and a clearly fair play" and "The map stays as it is."; its button is "Continue" (the skip answer). The question then comes once more if fewer than two extra rounds have run; otherwise Openings and the scene. Skip on a round with cards does the same, Stop builds the scene, and Try again works as today (a fresh budget, only on a click).
8. **After an approval,** check and playtest run as after any card. Goal still met and rule 8 still failing: the question may come again (point 1). Goal met and rule 8 passing: Openings. **The fresh playtest says unfair** (the dice differ from the re-test's): the goal is missed and the run goes on as today, **forward only**: the next normal round that hasn't run, with today's escalation, or the scene with its note when round 4 has run. An extra round uses none of the normal rounds.
9. **History:** "Extra round 1: Suggestions" (or 2), then the chosen card and its cost, "skipped" or "stopped fixing", as for any round.
10. **Cost and time,** from the run's logs and the recorded runs: in the walkthrough one round's `propose_fixes` took 100.9 s and $0.0049, another 103.8 s and $0.0037; recorded rounds cost $0.0019-0.0069. The round budget stays $0.02 per try. A pass gets at most two extra rounds.
11. **Rule 8 only.** The question lists every failing suggestion, but only rule 8 starts the round and is its aim. Rules 4 and 7 (cover) and rule 11 (spawns and X) also fail on the final maps below; each would need its own "clearly better", so they are follow-ups once rule 8's round has been tried live.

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

So every recorded run gets the question (the recorded-run tests answer No).

**One wall across the lines, on the walkthrough's final map:**

- **Tried:** walls 4, 6, 8 and 11.9 m long, across rule 8's long line and its duel line every 1 m, square to the line and turned ±35°. About 900 walls, run in time-capped parts of 18 s, so a few metres of a line may have been cut short at a cap. The rules engine checked each one with validation.
- **Refused:** about half, mostly by rule 9, because a wall left a new narrow passage.
- **Rule 8 fixed:** only 4 walls, all 8 m long at about (48–50, 27), east of X, two found from each line. All four also break rule 11 (Similar timing to X), which passed before.
- **Clearly better:** about 20 walls of 6–8 m at about (35, 30), west of X. The line goes 47.6 → 42.4 m and the duel view 13 → 3–6 m, and no suggestion breaks.
- **The bots** (re-test settings: 4000 rounds a side, seed 1450): the map as it is plays 49.7 / 50.8 / 49.5%. The wall that fixes rule 8 plays 73.6 / 25.6 / 74.0%. Two clearly better walls, neighbours at about (35, 30), play 9.6 / 90.2 / 9.7% and 16.0 / 83.5 / 16.2%. **None of the three played stays fair:** each wall that cuts the line also cuts into a team's way to X. Only these three were played.

**One full cover**, from [duel-across-x](duel-across-x.md#what-a-fix-may-do), on whiteboard-round-3 (an earlier whiteboard run's map with the same 47.6 m line):

- 74 of 2138 full covers pass the duel check; almost all are screens of 1 × 8 or 2 × 6 m, 4–14 m east of X. A new cover's sides are at most 6 m, so only the 2 × 6 m ones can be added.
- The three screens that were played also pass the long line. Spawn A's side wins 52.7%, 53.7% and 66.7% of them (pooled share only, 5 seeds, 1000 rounds a side, on a map that still fails rule 9), so two of them have a pooled share inside 45–55%.

**What it means:** a screen of full cover is where a fair card most likely comes from; single walls either break rule 11 or, in the three played, swing the play far off. That is why the extra round may change cover and walls together, even when rounds 3 and 4 already ran, and why the question warns that it may find nothing. Nothing here measures what Luna would propose; this sweep only shows that single walls are a hard case.

## Cases

Numbers are the walkthrough's unless a row says otherwise. Rows marked *given* use made-up numbers. Rows 6-10 (the keep rule) are a table-driven test in `backend/tests/test_suggestion_round.py`.

| # | Situation | What happens | Why |
|---|---|---|---|
| 1 | Walkthrough: goal met after round 3; rule 8 fails (47.6 m, duel 14 / 13 m) | Question: "Try another round" / "No, build the scene"; the body lists rule 8's line and its duel | The issue's case |
| 2 | Same; the user clicks No | Openings, then the scene, no note; history: "Suggestions left open: rule 8" | The round is optional |
| 3 | Recorded X near B: goal met after round 2; rule 8 fails on the long line only (57.3 m); rule 11 fails too | The question; rule 11's line is marked "this round doesn't aim at it". Yes runs extra round 1 with cover and wall actions | An extra round may change cover and walls, whichever normal rounds ran |
| 4 | Goal met after round 4, rule 8 fails (*given*) | The question still comes | The extra rounds come on top of the 4 normal rounds |
| 5 | Goal met; rule 8 passes, rules 4 and 11 fail (*given*) | No question: Openings and the scene, as today | Only rule 8 starts the round |
| 6 | Card: re-test 49.5 / 50.6 / 49.8%, clearly fair; line 47.6 → 39.6 m, duel 13 → 0 m (*given*) | Kept, shown first: "Fixes suggestion 8 (No extreme sightlines): longest sight line 47.6 m → 39.6 m, limit 40 m; far duel across X: 13 m → 0 m of walk in view, limit 2 m." | Fixed, musts pass, clearly fair |
| 7 | Card: line 47.6 → 42.4 m, duel 13 → 3 m, clearly fair (*given* shares) | Kept, after any card that fixes rule 8: "Improves rule 8 (No extreme sightlines, suggestion): ..." | 5.2 m shorter; the duel view under half and 7 m or less |
| 8 | One part improves (*given*): duel only, line 38 m (passes), duel 12 → 6 m, line 39 m after; or the line 47.6 → 42.0 m with the duel unchanged at 13 m; or the duel 13 → 3 m with the line 46.0 m; or the line fixed at 39 m with the duel 7 m | Kept, as "Improves rule 8 ..."; the duel-only card's text has only the duel clause | One part clearly better (or fixed), the other no worse; a passing check still passes |
| 9 | Cards: line 47.6 → 44.0 m with the duel unchanged; or the duel 13 → 8 m; or the line 47.6 → 42.0 m but the duel 13 → 14 m; or the duel 13 → 3 m but the line 48.0 m; or a line that passed (38 m) goes to 41 m (*given*) | Not kept | Not clearly better (3.6 m shorter; 8 m is over 7 m); the other part got worse; a passing check fails |
| 10 | Cards: rule 8 fixed but the re-test reads 74.0% (measured, the east wall); or fair but borderline; or rule 11 fails after (it passed); or a must rule fails | Not kept | Not fair / not clearly fair / a new failing suggestion / a must lost |
| 11 | Extra round 1 finds no card | "No change fixed rule 8 ..."; Continue brings the question once more | At most two extra rounds |
| 12 | Extra round 2 finds no card, or its card leaves rule 8 failing | No third question: Openings and the scene | At most two |
| 13 | The user said No once (*given*) | No more questions in this pass | No always ends it |
| 14 | Goal met after round 1; extra round 1's card approved; the fresh playtest reads 44.7% swapped (*given*) | The goal is missed: round 2 next, in order, with today's escalation | Forward only; the extra round uses no normal round |
| 15 | Goal met after round 4; extra round's card approved; the fresh playtest is unfair (*given*) | No normal round is left: the scene, with today's note "rule 12 still fails ..." | The goal comes first, as today; clear fairness in point 5 makes this rarer |
| 16 | A saved edit after the extra rounds, or after a No (*given*) | A new pass: rounds 1-4 and up to two extra rounds again | Each pass starts over, like the round budget (confirmed by the user 2026-12-08) |

## Decided (2026-12-08)

1. **Optional, asked in a dialog,** "Try another round" as the primary button; No is today's flow exactly.
2. **Cover and walls together** in one extra round, even when rounds 3 and 4 ran. This replaces the earlier "first unused of rounds 3 and 4": single walls almost never cut the 47.6 m line fairly (4 of about 900 fix it, all break rule 11; 3 played: 74 / 9.7 / 16.2%), while 2 × 6 m full screens east of X played about 53%.
3. **A card that breaks a passing suggestion is refused,** not shown with a "Breaks" chip.
4. **Clearly fair** (45-55% on all three shares and not borderline) for a kept card, with every must passing and rule 8 fixed or clearly better.
5. **Ask once more** when the extra round finds no card or leaves rule 8 failing: at most two extra rounds; No always ends it.
6. **Forward only** when the goal is lost after an extra round; **"clearly better"** as point 5 defines it: either failing part improves, as long as the other gets no worse (the line no longer, the view no larger); fixing rule 8 fully still ranks first; **no code-side screen** of candidates before the agent for now (a follow-up if the agent misses).
7. **On top of the 4 normal rounds,** at most two **per pass** (confirmed by the user): a saved edit (a new map) starts over, a No included (case 16).

## Recording

- The recorded-run tests answer the new question No, so the three recorded runs replay unchanged at $0. The Yes path is tested with a stand-in proposer, no model.
- The whiteboard sample's re-record (a card that cuts or shortens rule 8's line) is a separate step, asked first. As drawn the sample misses the goal (team A wins 69%), so the normal rounds run first and are paid for too: about $0.01-0.03 for them and $0.005-0.014 for up to two extra rounds, capped at $0.10. In `backend/`: `MODEL_MODE=record BOT_GAMES=record uv run python -m tests.record_fix_runs whiteboard 0 0.10 --extra`. If the goal is not met after round 4, no extra round is asked and the recording shows none.
- Fix rounds are not the reader, the rules, the map area or the bots, so no row goes in `docs/evals/changes.md`.
