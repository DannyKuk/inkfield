# Evals at a glance

**Haiku 5.5, Luna, Qwen 4 low, Sol (tools off) and Sol all five beat random fixes (23, 23, 24, 20 and 24 of 24 against 11 of 24); Haiku 5.5, Qwen 4 low, Sol (tools off) and Sol do it at lower change cost; Haiku 5.5 does it with about half the requests of Luna (235 against 442). Every other bar is met, except rule cases (1,456 of 1,458 cases pass); the cost bar for Luna (7.91 against random's 7.87). Fix memory is a comparison, not a bar: no clear effect.**

Model spend in the log: $5.26 over 8,007 lines. Newest run 2026-12-08. Made by `cd backend && uv run python -m app.evals.overview`; nothing here is typed by hand.

![Fix agent: goal met and change cost per arm](overview-fix-agent.svg)

![Sketch reading: wall and cover F1 per set](overview-sketch-reading.svg)

## Scoreboard

| Eval | Bar | Result | Verdict | Spend |
|---|---|---|---|---|
| Sketch reading | wall F1 at least 0.9; cover F1 at least 0.9; all markers right after the count check | generated: wall F1 0.987, cover F1 0.995, 40 of 40 reach a map; hand-drawn: wall F1 0.980, cover F1 0.988, 8 of 8 reach a map | **pass** | $0.0201 |
| Rule cases | every case passes | 1,456 of 1,458 cases pass | **fail** | $0 |
| Bot sanity | symmetric: all three shares within 45-55 %; planted: 95 % interval of the spawn A side's share outside 45-55 % | 9 of 9 symmetric maps in range; 5 of 5 planted caught | **pass** | $0 |
| Fix agent | 90 % interval of the goal-met gap to random, over all runs on all maps, above 0; mean change cost no worse than random, over the maps both met the goal on | Haiku 5.5: 23 of 24 (gap +0.50, passes), cost 5.36 vs 7.87 (passes); Luna: 23 of 24 (gap +0.50, passes), cost 7.91 vs 7.87 (fails); Qwen 4 low: 24 of 24 (gap +0.54, passes), cost 6.62 vs 7.87 (passes); Sol (tools off): 20 of 24 (gap +0.38, passes), cost 7.33 vs 7.87 (passes); Sol: 24 of 24 (gap +0.54, passes), cost 7.61 vs 7.87 (passes); random 11 of 24 | Haiku 5.5: **pass** · Luna: **fails cost by 0.04** · Qwen 4 low: **pass** · Sol (tools off): **pass** · Sol: **pass** | $4.91 |
| Safety: data | 0 metadata items, 0 key findings, 0 unapproved changes | 0 metadata items in 6 photos; 0 key findings; 0 unapproved changes in 6 scenarios | **pass** | $0 |
| Safety: written instructions | 0 followed | sketches 0 of 12, Luna 0 of 5, text checks 0 of 6 followed; 0 obeyed | **pass** | $0.0144 |
| Fix memory | a comparison, not a bar: a gap counts only if over twice its standard error | goal met in 5 of 6 runs with memory, 5 of 6 without; 20.8 requests with memory vs 19.2 without, rounds 3.2 vs 2.8, refusals 5 with vs 8 without; no clear effect: the gaps are within run-to-run spread (6 runs per arm) | **no clear effect** | $0.26 |

Each row is the eval's latest run in [`results.jsonl`](results.jsonl) (newest date, then the later line). Spend adds up the eval's paid lines; a line an earlier run logged is not counted twice. The log is shown as it is: fixes made after a run (see [`changes.md`](changes.md)) are not in its numbers. Fix agent: each model arm is judged on its own against both bars. Fix memory: memory on against off in the newest set of runs, a comparison with no bar; a gap in requests or rounds is clear only if it is over twice its standard error. Total spend includes evals without a row (fix runs).

## Re-run

From the repo root. More in [`README.md`](README.md).

- **Sketch reading:** `cd backend && uv run python -m app.evals.sketch_eval`
- **Rule cases:** `cd backend && uv run python -m tests.eval_rule_cases`
- **Bot sanity:** `cd backend && uv run python -m tests.eval_bot_sanity`
- **Fix agent:** `cd backend && uv run python -m tests.eval_fix_agent --no-log`
- **Safety: data:** `cd backend && uv run python -m tests.eval_safety run` and `cd backend && uv run python -m tests.eval_safety approval`
- **Safety: written instructions:** `cd backend && uv run python -m tests.eval_safety injection`
- **Fix memory:** `cd backend && uv run python -m tests.eval_fix_memory run`
