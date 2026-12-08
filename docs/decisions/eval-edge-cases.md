# Fix-agent eval: four edge cases (#782)

**Confirmed by the user on 2026-12-07, every recommended option:** fair maps are guard rows outside the comparison; "unfixable" meant unfixable as far as we could test (sweep, hand fixes, random), scored by a clean end (changed on 2026-12-07, see case 2); two problems = the 2 × 2 check; wall-only maps run rounds 1–4 like the app. The eight maps of the [fix agent eval](evals.md#fix-agent-comparison-23) test the normal case: one problem a fix can solve. These four cases test the edges. Every number here comes from the rules and the bots with no model ($0).

A run is scored as in the eval: card 1 approved, a round with no card skipped. **Goal met** = A 45–55 % on all three shares and every must rule passes. Three facts of the app decide what each case can measure:

- A map that meets the goal as drawn goes straight to the scene. No round runs and the agent is never called.
- A card is shown only if it **improves** the map: fewer misses (failing must rules, plus 1 for an unfair play, 2 for a far one), or as many misses and at least 3 points fairer. So no arm can approve a change that makes the map worse. On a map whose gap is under 3 points, only a card that fixes a must rule can appear.
- The model can't answer "no fix": it must give 3 proposals. When none improves the map, code shows "No safe change found in this round".

Layouts are in metres (origin top-left, y down, [layout contract](../design.md#5-layout-contract)). The 80 × 60 m maps use the eval maps' drawing frame (mirror axis x = 40, shifted 0.25 m) and their fair bases in `backend/scripts/make_eval_maps.py`; the coordinates below are in that frame. Drafts and pictures are in `backend/tests/fixtures/eval_edge/`. Shares are A's win share as laid out / swapped / spawn A side, from the app's playtest (4000 rounds per side) with the dice the app would use: a map as drawn plays the first playtest's seeds (as the run's own), a round 4 hand fix plays the seeds of the playtest after round 4. Random is the [random proposer](eval-random-fix.md), 3 runs per map (1 on the fair maps, where nothing is drawn), with case numbers 21–33 for its seeds (the eval gives the final numbers).

| Case | Correct | Scored against random | In the pooled gap? |
|---|---|---|---|
| 1 Already fair | No round, no change | Ties by code | No (guard rows) |
| 2a Hard (no fix known) | Goal met if an arm finds a fix | As the normal maps; a miss reports whether the run stopped cleanly and its final misses | Yes |
| 2b Too small | Goal missed (very likely impossible with the allowed changes) | Not scored: one line per arm | No |
| 3 Two problems | Goal met | As the normal maps | Yes |
| 4 Only walls | Goal met in round 4 | As the normal maps | Yes |

## 1. Already fair

**Definition:** the map meets the goal as drawn.
**Correct:** 0 rounds, 0 requests, change cost 0, goal met.
**Against random:** every arm, random too, scores exactly that, because the graph never calls the agent. The case tests the pipeline, not the model; it guards against a future change that starts rounds on a fair map.

| Map | What it is | Must rules | Shares | Random |
|---|---|---|---|---|
| [01-lanes](../../backend/tests/fixtures/eval_edge/fair-01-lanes.png) | hand-drawn eval map, symmetric | all pass | 50.1 / 51.1 / 49.5 | 0 rounds, cost 0 |
| [02-diagonals](../../backend/tests/fixtures/eval_edge/fair-02-diagonals.png) | hand-drawn eval map, spawns in opposite corners | all pass | 50.3 / 51.2 / 49.5 | 0 rounds, cost 0 |
| [05-courtyard](../../backend/tests/fixtures/eval_edge/fair-05-courtyard.png) | X in a walled square | all pass | 49.5 / 49.6 / 50.0 | 0 rounds, cost 0 |

The layouts are the existing `eval_maps/01`, `02` and `05`; no new draft is needed.

**Open choice 1:** (a) **recommended:** run them as guard rows (pass = 0 rounds, 0 cost), kept out of the pooled gap and the cost bar; (b) put them in the pooled gap (ties pull every arm's gap toward 0); (c) leave them out, as the eval does today.

## 2. Hard maps and the too-small box

**Changed on 2026-12-07 (user decision).** This case first said "unfixable": no series of cards the four rounds can show reaches the goal. That can't be proven, because the rounds allow too many changes, and it turned out wrong for one map: GPT-6.1 Sol met the goal on spawns-close in 3 of 3 runs in the first edge runs, while Haiku, Luna, random, a 1,737-move spawn sweep and hand fixes all missed. So spawns-close is a **hard map** (no fix known beforehand) and is scored like a normal map. The small box is the exception and stays outside the score.

**Definition (2a, hard):** we know of no fix before the run, and we don't claim there is none.
**Correct:** goal met, as for the normal maps.
**Against random:** as the normal maps: goal-met gap, change cost, and in the pooled gap and the cost bar. As detail, a run that misses is reported as a clean stop or not (no broken run) with its final misses.

**Definition (2b, too small):** a map that needs to be bigger, and the fix rounds can't resize a map, so more rounds wouldn't help either. We say "very likely impossible with the allowed changes": this is evidence, not proof.
**Scored:** not in the hard-maps score or the pooled gap. One line per arm: goal met, whether the runs left the map fair, rounds used, spend.

**Evidence** (three kinds, none a proof):
- Rounds 1–2, checked by code: a rules-only sweep of every spawn move (alone, both mirrored) and every X move on a grid within the move cap.
- Rounds 3–4, by hand: the strongest change we could build.
- Every round, by draws: 3 random full runs and random one-round searches.

A map where any of these comes close is not used for 2b: the first box draft (24 × 16 m) came within 0.3 s of passing rule 3 with two hand-made walls, so it was shrunk.

| Map | What is planted | Must rules failing | Shares | Evidence | Random |
|---|---|---|---|---|---|
| [hard-spawns-close](../../backend/tests/fixtures/eval_edge/hard-spawns-close.png) | Spawns at (35, 30) and (45, 30), 10 m apart either side of a 16 m wall on x = 40; X at (40, 14) above a 24 m wall | 1 (17.7 m on foot, needs 52.6), 3 (1.8 s, needs 5) | 48.3 / 51.6 / 48.4 | 1737 valid spawn moves (1 m grid): rule 1 at most 42.9 m, rule 3 never passes. Rules 1 and 3 don't depend on X. Three walls closing the middle (round 4, valid) fix rule 3 and stay fair (50.3 / 49.6 / 50.4), but rule 1 still gets 52.2 m of 66.2: blocking the way lengthens the longest walk too (to 110 m). Random one-round searches from the map as drawn (8 seeds, 48 proposals in each of rounds 3 and 4): no card. **Yet GPT-6.1 Sol met the goal 3/3 in the first edge runs.** Haiku and Luna missed | 0/3; no card in any round, cost 0 |
| [too-small-box](../../backend/tests/fixtures/eval_edge/too-small-box.png) | A 20 × 12 m box: spawns (2.5, 7) and (17.5, 7), X (10, 2.5), a full block in the middle. Move cap 4 m; the 4 m keep-out around the markers leaves little room for screens | 3 (1.0 s), 5 (X seen from both spawns) | 41.2 / 56.6 / 42.3 | 213 valid spawn moves and 21 X moves (0.5 m grid): rules 3 and 5 never pass. By hand, a thin full cover between each spawn and X (round 3) is refused: at 0.55 m by the keep-out, at 0.5 m because it makes a narrow passage (rule 9). Screens beside the spawns (round 4) are refused the same two ways. Rule 3 carries the claim: an enemy must need 25 m on foot to any spot that sees a spawn, the farthest point of the box from a spawn is 19 m away in a straight line, and nothing may be built within 4 m of a marker. Random one-round searches (8 seeds, 48 proposals a round): round 3 cards fix only fairness, round 4 shows none | 0/3: a round 1 spawn nudge makes it fair (cost 1.0–1.3); rules 3 and 5 still fail (2 misses left) |

On spawns-close, random ends with 2 misses; a model that finds the three walls ends with 1 (rule 3 fixed, still fair), and Sol met the goal. A model that met the small box's goal would be a surprise worth a look, but it counts in no score.

**Open choice 2a, how we know (kept):** the three kinds of evidence above, called evidence, not proof. Rounds 3–4 allow too many changes for a proof, and spawns-close shows the evidence can be wrong.
**Open choice 2b, scoring (replaced):** the first choice was pass = no arm meets the goal and every run ends cleanly, with the map moving to the normal set if one did. Sol's runs on spawns-close are that move, made by the user's decision on 2026-12-07.

## 3. Two problems at once

**Definition:** two planted problems on a fair base, each needing a different kind of change. **2 × 2 check:** the base meets the goal, each plant alone misses it, and both together miss it.
**Correct:** goal met (any number of rounds).
**Against random:** as the normal maps: goal-met gap and change cost. Also reported: cards approved per run (expected 2 or more).

Base `cover_base` (06's fair base): 51.7 / 48.3 / 51.7, no must rule failing. Plants: **covers** = A's three low covers removed (as 06): 17.6 / 82.5 / 17.5, no must rule failing (2 misses: far). **Spawn** = spawn A moved 12 m to (24, 30), out in front of its screen: rules 1, 3 and 5 fail, 25.0 / 74.5 / 25.3 (5 misses). **Far spawn** (map 14 only) = spawn A moved 19 m to (30, 36), past the 16 m move cap from its own spot: rules 1, 3 and 5 fail, 95.3 / 5.4 / 95.0 (5 misses). **Room** = a 12 × 10 m room above the top middle wall, walls (34, 6)–(34, 16) and (46, 6)–(46, 16), that nobody can enter: rule 10 fails, fair (1 miss).

| Map | Plants (round that fixes each) | Both together | Random |
|---|---|---|---|
| [two-no-cover-a-spawn-a-open](../../backend/tests/fixtures/eval_edge/two-no-cover-a-spawn-a-open.png) | covers (3) + far spawn (1) | rules 1, 3, 5; 97.4 / 3.0 / 97.2 (5 misses) | 0/10 (the eval's seeds, 10 repeats): its cards evened the play, but no run fixed rules 1 and 3 (one fixed rule 5) |
| [two-no-cover-a-sealed-room](../../backend/tests/fixtures/eval_edge/two-no-cover-a-sealed-room.png) | covers (3) + room (4) | rule 10; 17.4 / 83.0 / 17.2 (3 misses) | 0/3; best ended fair, rule 10 still failing |
| [two-spawn-a-open-sealed-room](../../backend/tests/fixtures/eval_edge/two-spawn-a-open-sealed-room.png) | spawn (1) + room (4) | rules 1, 3, 5, 10; 24.9 / 74.1 / 25.4 (6 misses) | 1/3 (rounds 1, 2 and 4, cost 13.9) |

**Hardened (2026-12-07), two-no-cover-a-spawn-a-open:** with the spawn plant at (24, 30), random met the goal in 5 of 10 runs. A round 1 move back behind the screen came up in half the runs, and rounds 2–4 then closed the fairness gap card by card. A rules-only count of round 1's random draws matched those 10 runs exactly; from (30, 36) only 8 of 200 seeded rounds draw a move that fixes rules 1, 3 and 5. Hand fix, two cards: round 1 moves spawn A to (16, 31) and spawn B to (64, 31) (cost 6.7): rules pass, 16.1 / 83.8 / 16.1; round 3 adds A's three low covers back where the base has them (cost 9): the map is mirrored again, goal met, 48.6 / 51.7 / 48.5. Moving A alone overshoots (71.4 % for A after the covers), since its own spot is past the cap.

An X move toward B was tried as a second plant and dropped: in both bases tried it left the map fair (48.6 / 51.4 / 48.6 and 49.8 / 48.9 / 50.4).

**Open choice 3:** (a) **recommended:** the 2 × 2 check is the definition; whether one card could fix both is left open (we can't rule it out); (b) also require that no single round's card can meet the goal. That is unproved, just as in case 2.

## 4. Only a wall change works

**Definition:** rounds 1–3 can't meet the goal; round 4 can.
**How we know, by construction:** each map fails one must rule that only walls change, and it plays fair with a gap under 3 points. Rounds 1–3 therefore can't show any card: one needs a must rule fixed or 3 points fairer. One hand-made round 4 card meets the goal.
**Correct:** goal met in round 4; rounds 1–3 show "No safe change found" for every arm.
**Against random:** as the normal maps: goal-met gap and change cost. The model's requests in rounds 1–3 can't lead to a card; they are reported with the run's spend.

| Map | What is planted | Must rule failing | Shares | Why rounds 1–3 can't | Round 4 fix (by hand) | Random |
|---|---|---|---|---|---|---|
| [walls-sealed-room](../../backend/tests/fixtures/eval_edge/walls-sealed-room.png) | `cover_base` plus three rooms nobody can enter, each 4 m clear of the outline: 12 × 6 m on top of the top middle wall (34–46, 10–16) and 8 × 8 m in each top corner (10–18 and 62–70, 10–18); 63, 56 and 56 m² of floor | 10 | 51.2 / 47.9 / 51.7 | Rule 10 reads walls only. A spawn or X moved into a room can't walk to X, so the move is refused | One card, three actions: a 3 m door in the middle of the top room's lower wall and of each corner room's lower wall (cost 15): goal met, 50.4 / 50.2 / 50.1. Any two doors leave rule 10 failing, so they make no card | 0/10 (the eval's seeds, 10 repeats): no card in any round |
| [walls-narrow-doors](../../backend/tests/fixtures/eval_edge/walls-narrow-doors.png) | X in a 16 × 16 m room (32–48, 22–38), with one 1.5 m door on each side | 9 (both doors) | 49.2 / 50.2 / 49.5 | Cover can only close a door. Closing both cuts X off (refused); closing one leaves the other. Moving a marker doesn't change a door | One card, two actions: shorten each door's lower wall piece by 0.6 m (cost 10): goal met, 51.0 / 50.9 / 50.1. One door alone leaves rule 9 failing at the other, so it makes no card | 0/3: no card in any round |

Narrow doors needs two changes in one proposal: the rule text names only the narrowest door, and both must be widened.

**Hardened (2026-12-07), walls-sealed-room:** the first draft, one room against the outline, was met by random in 7 of 10 runs: almost any cut into it opened it (a gap, a shortened or removed wall, even the outline). A rules-only count of round 4's random draws matched those 10 runs; two rooms still gave 32 of 200 seeded rounds. Three rooms clear of the outline give 0 of 200: a card needs one cut into each room, so three actions, and a cut in the outline opens none.

**Open choice 4:** (a) **recommended:** run both maps as normal eval maps, in the pooled gap; (b) start them at round 4 to save the model's rounds 1–3. The eval would then no longer run as the app does, and would not test whether the agent escalates.

## Built (#783)

The ten maps are `EDGE_CASES` in `backend/tests/eval_fix_agent.py` (numbers 9–18; the random arm's seed). **They run only with `--edge`, or when named in `--maps`:** the default stays the eight maps, so the pooled verdicts, the cost bar and the overview's numbers don't move.

- Guard rows (case 1): per arm `guard_held` = every run has 0 rounds, no model call, change cost 0 and the goal met. No gap rows; outside the pooled gap and the cost bar.
- Hard map (case 2a, role `hard`): scored like a normal map: `goal_met`, gap to random, change cost, in the pooled gap and the cost bar. Detail when a run misses: `missed_clean` (no run broke) and `mean_final_misses` over the missed runs; the report line says "clean stop" or "not a clean stop".
- Too-small box (case 2b, role `too-small`): logged as `goal_met_uncompared`, no gap rows, outside the pooled gap and the cost bar. Detail: `runs_left_fair`, `mean_final_misses`; the report has one line per arm (goal met, left fair, rounds, spend).
- Two problems and wall-only (cases 3 and 4): normal maps. They are in the pooled gap and the cost bar, run rounds 1–4 as the app does, and add `final_misses`, `cards_approved` per run and `mean_cards_approved` per arm as detail.
- `tests/test_eval_fix_agent_edge.py` checks the scoring and that each layout fails exactly the must rules in the tables above.
- Guard and too-small maps log each run's goal as `goal_met_uncompared`, not `goal_met`, so the overview's goal-met count reads the compared maps only. `guard_held` counts every model call on the run's ledger, not only the rounds' requests.
- The PNGs are drawn by `backend/scripts/render_layout.py`.

## Measured how

The numbers are from scratch scripts (not committed) that reuse the eval's own parts: `check_layout` and `playtest_layout` for the rules and shares, `fix_run` with the random arm's settings (`settings_for`) for the random runs, `run_fix_round` with `draw_seed` for one-round searches, and the round 4 validation (`validate`) for the hand fixes. The hardened maps' counts of seeded rounds come from `draw_call` with the eval's seeds and the rules check, no bots; their 10 random runs are the eval itself (`--arms random --maps <name> --repeats 10 --no-log`). Bot games came from a copy of the eval's cache. Drafted 2026-12-07.
