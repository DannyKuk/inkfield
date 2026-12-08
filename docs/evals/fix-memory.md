# Fix memory: rounds and cost with and without past fixes (re-recorded 2026-12-08, #794; first run #510)

**With past fixes in the prompt, a run needed 20.8 Luna requests and $0.0141 instead of 19.2 and $0.0136 (mean of 6 runs per arm), reached the goal in 5 of 6 runs either way, in 3.2 rounds against 2.8 (a run that never reaches it counts 5). Refusals: 5 with, 8 without. That is no clear effect:** the gap is smaller than the spread between runs of the same arm (no cover on B, memory off: 20 to 35 requests), and 3 runs per map and arm cannot show a small one.

What it means: with 3 runs per map and arm there are too few runs to separate memory on from memory off in requests, rounds or cost; that is not proof they are equal. Refusals on X near A were 8 without memory and 4 with it, a gap that is also within run-to-run spread (3, 2, 3 against 0, 2, 2 per run). The first run (2026-12-02) also found no clear effect.

Design: [fix memory](../decisions/fix-memory.md#eval-design-510-29s-last-criterion). Code: `backend/tests/eval_fix_memory.py`. Recordings, bot games and the raw results: `backend/tests/fixtures/memory_eval/` (`results.json`, `results.md`). Log lines: `results.jsonl`, eval `fix-memory`, run ids `fix-memory-2026-12-08-105352-...`.

**Live spend: $0.135795** (195 requests, every run recorded fresh; approved $0.13 to $0.18, cap $0.25). `uv run python -m tests.eval_fix_memory run --no-log` replays all 12 runs for $0. The 2026-12-02 numbers (16.0 against 18.7 requests) no longer reproduced after #556 (a different seed store and rule 3's new sentence), so they were replaced, not added to: the old recordings are deleted (they stay in git history) and the old log lines stay in the log, marked `stale`.

## What was run

- **Seed:** the three recorded runs replayed with writes on and lookups off ($0): 6 approved fixes (paper rounds 1 to 3, no cover on A round 3, X near B rounds 1 and 2). The store is frozen during the eval. Since #556 the no cover on A run no longer has a round 4 fix, so the seed is 6 fixes, not the 7 of the first run.
- **Maps:** the two planted maps mirrored left to right with the spawn letters swapped, so each has a new `map_id`: **no cover on B** and **X near A**. Paper is out.
- **Arms:** memory off and memory on, 3 repeats each, one recordings folder per repeat, the off arm first. The best card is approved each round; a round with no card is skipped.
- **Start numbers (bots, as drawn):** spawn A's side wins as laid out / swapped / pooled.

| Map | Shares % | Gap | Original's gap |
|---|---|---|---|
| No cover on B | 90.4 / 9.6 / 90.4 | 40.4 | 38.8 (no cover on A) |
| X near A | 88.2 / 12.8 / 87.7 | 38.2 | 37.1 (X near B) |

## Per run

Spend is what the run's requests cost (replays included). Paid is what was billed live: on no cover B the memory arm replays rounds 1 and 2 of the off arm, so it paid less.

| Map | Memory | Repeat | Rounds to goal | Requests | Spend | Paid | Refusals | Past fixes shown in round |
|---|---|---|---|---|---|---|---|---|
| No cover on B | off | 1 | 3 | 20 | $0.0168 | $0.0168 | 0 | - |
| | on | 1 | 3 | 18 | $0.0151 | $0.0050 | 0 | 3 |
| | off | 2 | never (gap 11.1) | 35 | $0.0238 | $0.0238 | 0 | - |
| | on | 2 | 3 | 23 | $0.0134 | $0.0046 | 0 | 3 |
| | off | 3 | 3 | 23 | $0.0181 | $0.0181 | 0 | - |
| | on | 3 | 4 | 28 | $0.0222 | $0.0105 | 1 | 3 |
| X near A | off | 1 | 2 | 13 | $0.0076 | $0.0076 | 3 | - |
| | on | 1 | 2 | 15 | $0.0066 | $0.0066 | 0 | 1, 2 |
| | off | 2 | 2 | 12 | $0.0081 | $0.0081 | 2 | - |
| | on | 2 | 2 | 10 | $0.0063 | $0.0063 | 2 | 1, 2 |
| | off | 3 | 2 | 12 | $0.0076 | $0.0076 | 3 | - |
| | on | 3 | never (gap 8.4) | 31 | $0.0208 | $0.0208 | 2 | 1, 2 |

All 12 runs are comparable (no call failed).

## Means per map and arm

| Map | Memory | Requests | Spend | Rounds to goal (never = 5) | Refusals |
|---|---|---|---|---|---|
| No cover on B | off | 26.0 | $0.0196 | 3.7 | 0 |
| | on | 23.0 | $0.0169 | 3.3 | 0.3 |
| X near A | off | 12.3 | $0.0077 | 2 | 2.7 |
| | on | 18.7 | $0.0113 | 3 | 1.3 |
| Both | off | 19.2 | $0.0136 | 2.8 | 1.3 |
| | on | 20.8 | $0.0141 | 3.2 | 0.8 |

Per round (16 rounds without memory, 18 with): 7.2 → 6.9 requests, $0.0051 → $0.0047. Call 1 alone found a card in 3 of 16 rounds without memory and 5 of 18 with it.

## What it shows, and what it does not

- **X near A:** the memory arm was shown one fix in rounds 1 and 2 of every run, and call 1 proposed that kind of fix in 5 of those 6 rounds. Without memory Luna found a 2-round fix in all 3 runs, and with it in 2 of 3. The third memory run never reached the goal (31 requests, rounds 3 and 4 found no safe change) and this alone lifts the memory mean from 2 to 3 rounds. Refusals: 8 without memory, 4 with it.
- **No cover on B:** a fix was shown in round 3 of every memory run. Call 1 proposed a shown kind of fix in none of those 3 rounds, so the card Luna chose owed nothing visible to the block. The differences (26.0 → 23.0 requests, one run that never reached the goal, this time in the off arm) are Luna's run-to-run spread.

## Caveats

- **Easy case, by design:** each variant sees the fixes of its mirrored original. Leaving out the variant's own `map_id` removes nothing, because the store holds only the originals. A redrawn variant is the harder test.
- **Paired arms:** both arms of a repeat share one recordings folder, and on no cover B the memory arm replays the off arm's rounds 1 and 2 (no memory was shown there). The arms can only differ from round 3 on that map. Report Paid as the real bill.
- **3 runs per arm** can show a large effect and not a small one. No claim beyond "no clear effect" holds. The two recordings (2026-12-02 and 2026-12-08) differ in direction on requests (16.0 against 18.7 then, 20.8 against 19.2 now), which is what spread alone looks like.
