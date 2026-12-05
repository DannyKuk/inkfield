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
