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

### When a reading matches the key

Draft (#687), waiting for the user's confirmation; no scorer before it. Where each number comes from, the fit in detail and what the keys must avoid: [eval-matching.md](eval-matching.md).

- **Alignment:** a generated sketch uses its known camera warp. A hand-drawn photo gets one fitted scale, turn and offset (trimmed least squares on walls and cover outlines, never on markers, since they are scored). A fit that leaves under half the key's wall length within 0.8 m, or turns over 20°, fails: logged, every key item a miss. Scale is logged, not scored.
- **Walls:** a key wall (key pieces that turn under 20° are one wall) is covered where a reading wall lies within 0.8 m and turns under 20°. Covered ≥ 90 % is a match; less earns the covered share (partial). Reading wall that covers no key wall, 0.5 m or longer, is one extra per stretch.
- **Openings** count as wall items: every gap rule 9 measures in the key under 4 m clear. The reading's width at the same place must fall in the same rule 9 class: shut under 0.5 m, narrow 0.5–2 m, open from 2 m; else a miss. A reading gap of 0.5 m or more where the key has none is an extra.
- **Covers:** paired when the middles are within 1.5 m. Same height and ≥ 90 % of the key outline within 0.8 m of the reading's: match. Same height, outline further off: partial, earning the larger of that outline share and the shared area over the larger area. Other height: miss. Unpaired: miss or extra.
- **Markers** (after the count check): the same label within 1.5 m, with no key wall or cover between: match; else a miss. The code-only arm has no labels, so it needs an unlabelled blob there.
- **F1** per set (generated, hand-drawn), walls and covers apart, counts added up over the set (open question 4): TP is the sum of credits, FN the rest of each key item, FP the extras; F1 = 2·TP / (2·TP + FN + FP). One mistake counts once (a door drawn shut is the opening's miss, not also an extra wall); a misplaced piece is a miss and an extra.

| Case (key → reading) | Result | Counts |
|---|---|---|
| Wall 0.5 m to the side | match | wall TP 1 |
| Wall bent a little (bulge ≤ 0.8 m) | match | wall TP 1 |
| 10 m wall bent 1.5 m at its middle | partial + extra | TP 0.56, FN 0.44, FP 1 (the bulge) |
| Wall split in two, end to end or overlapping | match | TP 1 |
| Wall drawn with two overlapping strokes | match | TP 1 |
| Wall 1.5 m to the side | miss + extra | FN 1, FP 1 |
| Wall missing | miss | FN 1 |
| Extra wall, letter stroke or paper edge read as a wall | extra | FP 1 |
| Wall runs on 1.5 m past a corner | match + extra | TP 1, FP 1 (0.7 m beyond the 0.8 m) |
| Closed wall drawn with a pen gap under 0.5 m clear | match | TP 1 (rule 9 calls it shut) |
| Closed wall drawn with a 1.5 m gap, or a corner left 0.8 m open | match + extra opening | TP 1, FP 1 |
| Short wall between two others missing (a gap opens) | extra opening | FP 1; the wall is not also a miss |
| 2.5 m door drawn closed | opening miss | FN 1; the closing stroke is not an extra |
| 1.2 m narrow gap drawn closed (or bridged by the reader) | opening miss | FN 1 |
| 2.5 m door drawn 1.8 m (open → narrow) | opening miss | FN 1 |
| 2.5 m door, both sides drawn 0.5 m inward (1.5 m) | walls match, opening miss | TP 2, FN 1 |
| 4 m door drawn 3 m (open both) | match | TP 1 |
| Door's wall missing, so the gap reads wider | wall miss, opening match | FN 1, TP 1 |
| 2 m crate 0.5 m off | match | cover TP 1 |
| 4 x 4 m low cover drawn 3 x 3 m | match | TP 1 (corners 0.7 m off) |
| 4 x 4 m low cover drawn 2 x 2 m | partial | TP 0.25, FN 0.75 |
| 2 x 2 m crate drawn 1.4 m off | partial | TP 0.35, FN 0.65 |
| 1 x 6 m crate drawn turned 90° | partial | TP 0.37, FN 0.63 |
| 12 x 12 m full cover drawn 6 x 6 m (reads low) | miss | FN 1, no extra |
| Cover drawn as the other height | miss | FN 1, no extra |
| Cover 2 m off | miss + extra | FN 1, FP 1 |
| Cover left open, read as walls | cover miss | FN 1; its walls are not extras |
| Extra cover | extra | FP 1 |
| Marker 1 m off | match | 1 of 3 |
| Marker 2 m off, or 1 m off across a wall | miss | 0 of 3 |
| A and B swapped (count check passes) | 2 misses | 1 of 3 |
| Count check fails (two A, no X) | not scored | logged as a count failure |
| Drawing turned 5°, scaled 0.8, shifted | fitted away | scale 0.8 logged |
| Fit fails | every key item a miss | F1 0 for the case, reason logged |

**Open questions** (the user's call; recommendation first):

1. Hand-drawn alignment: (a) **scale, turn, offset** only, as the issue says and above; a slanted photo then loses walls near its far edge, so photos are taken flat over the sheet; (b) also the camera tilt (a plane warp), capped at 10 % length change across the map, like the generated sketches' known warp. Recommend (a): fewer free numbers can't soak up a real reading error; switch to (b) if the overlays show misses from tilt alone.
2. Scale: (a) **fit and log only**; (b) fail the case when the fitted scale is off by more than 10 %, since the app plays the map at the photo's scale (a 2 m door plays as 1.8 m). Recommend (a): the scale comes from how the photo is framed, not from reading; a follow-up issue can let the user set the map's width. Either way framing still shows in the score: the reader calls a cover full by its size in the photo, so a drawing that fills less than 0.75 of the photo's width can read a full cover as low; photos are framed so the sheet fills the width.
3. Openings: (a) **inside the wall F1** and listed on their own in the report; (b) their own score with its own bar, since one door drawn shut barely moves a wall F1 over about 20 items (the arena sample: 14 walls, 6 openings; 0.97) but changes the game; (c) reported only. Recommend (a), the bars as set; (b) if the user wants a shut door to fail the eval on its own.
4. F1 over a set: (a) **pooled** (all sketches' counts added up), each sketch's F1 in the report; (b) the mean of each sketch's F1; (c) every sketch ≥ 0.9. Recommend (a): with 4–8 covers a map, one height miss puts a single sketch at about 0.8.
5. A hand-drawn sheet the user drew wrong (a cover drawn too small, a gap forgotten): (a) **counts as a miss**, and the user may redraw and re-run under a new `run_id` (both stay in the log); (b) the user marks it and the item is left out. Recommend (a): the scorer can't tell a drawing slip from a reading slip, and the overlay shows which it was.

## Fix agent comparison (#23)

- The question (user, 2026-12-05): what is the smallest model that is good enough? Arms, small to large: a random proposer, one local model (LM Studio on the user's machine, 24 GB VRAM), Claude Haiku 5.5 (Anthropic provider, the user's key), Luna (`openai/gpt-6-luna`). Claude Sonnet 5.5 runs only if no smaller arm beats random (parked ticket). Every model gets the same prompt, tools, rounds and maps. `claude -p` is dropped here: it can't call the check tools.
- The local model is picked by a $0 check on one planted map (valid tool calls, valid answers, seconds per request, memory): gpt-oss 20B first, then Gemma 4 26B A4B QAT and Qwen 3.8 27B, and Qwen 4 35B A3B last, only after a fit test, since it may not fit in 24 GB. The best one, at most two, goes into the eval. Local times depend on the machine, so the log names it.
- The random proposer replaces only the model: each round it draws valid changes of that round's kind, as many as a model proposes, and the same bots and checks pick the best. Claude drafts the exact rule (what is random, what is the same size) with a table of example cases; the user confirms it before code.
- At least 8 maps (planted imbalances with a known cause plus the user's drawings), 3 repeats per arm.
- Metrics: goal met, change cost, rounds, requests, spend, cached tokens, time.
- The Anthropic route gets record/replay (today it is refused) and prompt caching on the part of the prompt that repeats each request. Re-runs replay for $0.
- Prompts are frozen during the eval; the log carries their versions. No prompt is tuned to the eval maps.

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
