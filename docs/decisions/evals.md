# Evals (M4)

**Decision (2026-12-05):** the four evals (#21–#24) run before the remaining edge cases (#256). Every result goes into one machine log, each eval also writes a dated report, and the overview is built from the log later.

## Why

Each claim in the design needs a number that anyone can re-run. Results so far live in tables that differ from file to file (`fix-runs.md`, `fix-memory.md`), and some no longer reproduce (#667). One log fixes both.

## Results log

- `docs/evals/results.jsonl`, one line per measured result, append only: a re-run adds lines, it never rewrites old ones. Failed and partial runs are logged too.
- Fields: `date`, `commit`, `eval`, `run_id`, `arm` (model or method), `provider`, `machine`, `case` (map or sketch), `metric`, `value`, `unit`, `pass_bar`, `passed`, `cost_usd`, `cached_tokens`, `seconds`, `prompt_versions`, `command`, and `backfilled` / `stale` where they apply.
- Each eval command writes its lines through one helper; nobody types rows by hand.
- The earlier results (fix runs, fix memory) are added once, marked as backfilled.
- Each eval also writes `docs/evals/YYYY-MM-DD-<eval>.md` for people, opening with one plain line.
- The overview (a later ticket) is a script over the log, nothing more.

Approaches considered: a hand-kept Markdown log (rows drift, a script can't read it reliably), LangSmith datasets or a database (outside the repo, the reviewer can't see it). The user picked the machine log.

## Hand-drawn maps (#21, also used in #23)

- Claude designs 8 maps as exact layouts and gives the user printable sheets: grid, walls, covers (small shape = low, large = full), A, B, X, and every gap or open wall end drawn as intended.
- The user redraws each sheet by hand (paper, whiteboard, tablet), not ruler-straight, and photographs it. The layout is the answer key. Photos are stripped with `scripts/strip_metadata.py`.
- Some of the 8 are #23's planted-imbalance maps, so the same drawings serve as "the user's sketches" there.
- When a drawn wall, cover or marker matches the key (alignment, tolerance) is a rule, defined with example cases and confirmed by the user before scoring code.
- At least 30 generated sketches from known layouts (pencil noise, gaps, rotation, uneven light) next to them. Arms: code only vs code + Jev.

## Fix agent comparison (#23)

- The question (user, 2026-12-05): what is the smallest model that is good enough? Arms, small to large: a random proposer, one local model (LM Studio on the user's machine, 24 GB VRAM), Claude Haiku 5.5 (Anthropic provider, the user's key), Luna (`openai/gpt-6-luna`). Claude Sonnet 5.5 runs only if no smaller arm beats random (parked ticket). Every model gets the same prompt, tools, rounds and maps. `claude -p` is dropped here: it can't call the check tools.
- The local model is picked by a $0 check on one planted map (valid tool calls, valid answers, seconds per request, memory): gpt-oss 20B first, then Gemma 4 26B A4B QAT and Qwen 3.8 27B, and Qwen 4 35B A3B last, only after a fit test, since it may not fit in 24 GB. The best one, at most two, goes into the eval. Local times depend on the machine, so the log names it.
- The random proposer replaces only the model: each round it draws valid changes of that round's kind, as many as a model proposes, and the same bots and checks pick the best. Claude drafts the exact rule (what is random, what is the same size) with a table of example cases; the user confirms it before code.
- At least 8 maps (planted imbalances with a known cause plus the user's drawings), 3 repeats per arm.
- Metrics: goal met, change cost, rounds, requests, spend, cached tokens, time.
- The Anthropic route gets record/replay (today it is refused) and prompt caching on the part of the prompt that repeats each request. Re-runs replay for $0.
- Prompts are frozen during the eval; the log carries their versions. No prompt is tuned to the eval maps.

### The random proposer (#693)

**Draft, not yet confirmed by the user.** What each action draws and the reasons: [eval-random-fix](eval-random-fix.md).

- **Replaces `propose()` only.** Same rounds in the same order, the same changes per round (`ROUND_KINDS`), the same limits. Its proposals go through `BotRound.test` like a model's, so gap fillers, variants, bots (1000 per side), ranking, the re-test of the best 3 (4000 per side) and the cards are the same code. The harness approves card 1 and skips a round with none, as in the [recorded runs](../evals/fix-runs.md).
- **How many:** exactly 3 proposals per call, the count the schema asks of a model. Call 2 runs under the same condition (no option met the goal on call 1's play), with fresh draws. Random sees nothing: no rules, playtest, map text or earlier results.
- **Valid only:** each draw goes through the round check and all of validation. A refused draw, one that changes nothing or one whose layout the round already played is redrawn, within 50 draws per slot and 16 rules runs per call, counted, never timed. Every rules run while drawing counts, the accepted draws' too; slots fill in order from the call's shared 16, so a hard first slot can leave the others empty. A slot that runs out stays empty and is recorded as a refusal ("no valid draw"), like a refused model proposal. The snap never runs: a draw only gets in once valid.
- **Same size, held by shape, not by cost:** 1–3 actions per proposal (round 1 at most one per spawn, round 2 always one), each within its action's own limits, drawn by a fixed "small first" prior (open question 1). Change cost is not matched; it follows from the draw and is logged per option. Which cost the bar's "mean change cost no worse" averages is open question 4.
- **Seeds:** proposer seed = 10,000 × case + 1,000 × repeat + 100 × round + 10 × call (case = the case's fixed number in the eval's list, from 1, kept when a case is skipped; repeat 1–3; call 0–1), so it never meets the bots' 1000–1450, logged with the run. Bots keep the app's seeds, the same for every arm and repeat. A re-run draws the same changes, so this arm needs no recording.
- **Metrics:** 0 requests, $0, 0 cached tokens; time is the draws plus the bots. Also logged: draws refused per reason, and empty slots.

Cases on the paper sample (80 × 60 m, move cap 16 m) and the slanted outline. Validity and cost come from the measured cases cited; "given" rows are not measured.

| # | Round | Random draw | Valid? | Counts toward size | Picker |
|---|---|---|---|---|---|
| S1 | 1 | B 6 m right to (52.7, 18.7) ([fix case 1](fix-rounds.md#example-cases)) | Valid, cost 2.5 | 1 action, 6 m; fills a slot | Variants ±1 m, bots, ranked with the call's others. Fixes rules 2 and 5 but A wins 77 %: 3 + 2 = 5 misses, not fewer, so no card ([far from fair](fix-rounds.md#a-play-far-from-fair-counts-as-two-misses-decided-2026-12-01-402)) |
| S2 | 1 | B 8 m right (case 3) / 4 m up (case 4) | Refused: 0.95 m from cover 1 / 1.9 m from a wall | Not counted: redrawn; 1 of the slot's 50 draws, no rules run | – |
| S3 | 1 | B 18 m right (case 2) | Can't be drawn: distances stop at the 16 m cap | – | – |
| S4 | 1 | A to (5.5, 30), ground called outside ([on the map](fix-rounds.md#on-the-map)) | Refused | Redrawn | – |
| S5 | 1 | A 3 m and B 5 m, one proposal (given) | One proposal: refused whole if either move is | 2 actions, cost the sum | Only the first action is varied, as for a model |
| S6 | any | The same change as an earlier slot of the round | Played already | Redrawn (a model's duplicate is dropped) | – |
| X1 | 2 | X 3 m right to (47.3, 29.6) (case 7) | Valid, cost 2.75, fixes nothing | 1 action, 3 m | Played; a card only if 3 points fairer, else none |
| X2 | 2 | X onto wall 11 at (39.0, 26.1) (case 8) | Refused: on a wall | Redrawn | – |
| X3 | 2 | One wall, no outline: X 2 m up to (30, 8) (on the map) | Refused: outside the drawn map | Redrawn | – |
| X4 | 2 | One slot's 50 draws all refused (X hemmed in; given) | Slot empty, "no valid draw" | A refusal; the call plays its other slots | As usual for what was played |
| X5 | 2 | Every slot of both calls empty (given) | Nothing played | Refusals only | "No safe change", not "failed": a retry would draw the same |
| C1 | 3 | Move cover 1 by (−0.6, 0) (case 9) | Valid, cost 3.15, fixes rule 9 | 1 action, 0.6 m | Variants ±1 m in x, y |
| C2 | 3 | Resize cover 1 ×0.8 (case 10) / add full cover 1 × 3 m at (32, 22) (case 11) | Valid, cost 3 / 4; fix rules 9 / 2 | 1 action each | Variants ×0.8, ×1.2 (the new cover also moved ±1 m) |
| C3 | 3 | Add low cover 2 × 2 m 3 m below X (case 12) | Refused: keep-out | Redrawn, no snap | – |
| C4 | 3 | Full cover 0.5 × 5.8 m at (22.5, 25.9), paper after round 2 ([W1](fix-rounds.md#a-failing-rule-that-gets-worse)) | Refused by the rules: one more narrow passage | Redrawn; 1 of the call's 16 rules runs | – |
| C5 | 3 | Move cover 1 by (−0.6, 0) and resize it ×0.8 (given) | Allowed: round 3 actions on one cover combine | 2 actions, cost 6.15 | The move is varied |
| C6 | 3 | Set cover 1 to the other height (given) | Valid unless validation refuses; the same height is never drawn | 1 action, cost 3 | No variants |
| C7 | 3 | Code's gap fillers (#618) | Played before the first draw, in every arm | Not random's | One that keeps the goal on its re-test ends the round before any draw |
| W1 | 4 | After C1 was approved: wall (50.1, 12.8)–(50.1, 15.5) (case 13) | Refused: rule 9 passed, fails after | Redrawn; 1 rules run | – |
| W2 | 4 | 12 m free wall: gap 2 m at 3.0 / at 1.5 ([cuts](fix-wall-cuts.md) 3 / 1) | As drawn / settled into a 2.5 m shortening, as for a model | 1 action, cost 5 | Variants at_m ±1 m |
| W3 | 4 | 6 m free wall shortened 4.5 m (cuts 11); a gap and a shortening of one wall | Refused: a 1.5 m piece alone; a wall changed twice | Redrawn | – |
| W4 | 4 | Slanted outline: the slant removed (A4) / shortened 1 m at the gap (A1) ([#455](fix-rounds.md#outside-answers-stay-as-asked-455)) | Refused: ground called outside back on the map / taken beyond the answer | Redrawn | – |
| W5 | 4 | A new 1 m wall on open floor ([#658](fix-wall-cuts.md#a-new-wall-standing-alone-658) case 1) | Lengthened to 2 m by code, as for a model | 1 action, cost 5 | Variants end b, then a ±1 m |
| W6 | 4 | Remove cover 3 / remove the top wall of the slanted outline (A3) | Given / valid | 1 action, cost 5 / 6 | No variants |
| R1 | any | An option meets the goal on call 1's play | – | – | No call 2, as for a model |

The brief's "cover change" includes removal, but `remove_cover` is a round 4 change in the app, so it is drawn there (W6).

**Open questions** (for the user):
1. **What "same size" means.** (a) The same limits only: sizes even across each range, 1–3 actions evenly; a spawn move averages 8 m, cost 3, so random's options cost more (the picker's cheaper-first tie-break narrows this for the cards). (b) **A fixed "small first" prior** (recommended): 1, 2, 3 actions at 3 : 2 : 1, lengths log-uniform (median move 2.8 m, cost about 1.7), the prompt's "prefer the smallest change" and nothing more; random's sizes are then near a careful model's, so the cost clause compares choices, not scale. (c) Cost matched to a model arm's proposals: the purest "same size", but random then depends on one of four arms and needs its run first.
2. **How many proposals random plays.** (a) **3 valid per call, redrawn** (recommended): what the plan's "draws valid changes, as many as a model proposes" says; a model's own refusals count against it. (b) As many as the model got through validation on the same map and round: random inherits each model's mistakes, one random run per arm. (c) 3 draws, refusals count: most random draws are refused, a baseline no model needs to beat.
3. **The redraw budget.** (a) **50 draws per slot, 16 rules runs per call** (recommended): about what one model call can spend on the rules. (b) Unlimited until 3 are valid: a stronger random, slower on busy maps (a rules run takes 2 s at the caps, [rules](rules.md)). (c) No rules runs while drawing: a draw that breaks a rule counts as refused, like a model that never calls `rule_check`.
4. **Which change cost the bar compares** (not defined yet). (a) **The approved cards' total per run, over the runs that meet the goal** (recommended): cost matters only for a fix that works. (b) Over all runs, a run with no card costing 0: rewards changing nothing, which random does often. (c) Every played option's cost: measures the proposals' size, not what the user would get.

## Pass bars

- **#21:** wall and cover F1 ≥ 0.9, markers 100 % after the count check, on generated and hand-drawn sketches alike, reported separately. Code only vs code + Jev is a comparison with no bar of its own.
- **#22:** mirrored maps 50 ± 5 % on both sides; a planted imbalance counts as caught when the 95 % interval of its share (bots at the configured counts) lies outside 45–55 %; the rules' existing case tables run as the rule cases.
- **#23 goal met:** A 45–55 % on all three shares and every must rule passes (as in the app). **Better than random** (user, 2026-12-05): compared per map, the model's goal-met rate is higher than the random proposer's, the 90 % bootstrap interval of the gap stays above 0, and its mean change cost is no worse.
- A failed bar is a result: it goes in the log and the report, and the cause becomes an issue.

## Running it

- **Paid runs** (user, 2026-12-05): one OK for a small smoke run, then one OK per arm's full recording run, each stating the expected cost; the spend is reported after.
- **Prompts frozen:** a prompt bug found during a run is logged and filed. If it gets fixed, every arm re-runs under a new `run_id` with the new prompt version; both runs stay in the log.
- **Missing drawings:** a hand-drawn map without a photo yet is a skipped case, not a failure, so generated sketches and planted layouts can run first.
- **Backfill:** the numbers from the current tables in `fix-runs.md` and `fix-memory.md`, with `passed` against the bar of their time and `backfilled: true`; the fix-memory rows also carry `stale: true` (#667).
- The texts of #23 and #24 are updated to this budget and these arms when they are split.

## Budget

Luna up to about $2 in all, Anthropic about $1 for Haiku ($100 credit; Sonnet, about $10, only if its parked ticket runs). Local models cost $0 but take hours. The key lives in `.env` only.

## Not in M4

Opus 5.5 as a ceiling, a Claude-vs-Jev letter comparison, the #256 edge cases, and building the overview itself.
