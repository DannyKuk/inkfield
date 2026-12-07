# Fix memory: rounds and cost with and without past fixes (2026-12-02, #510)

**With past fixes in the prompt, a run needed 16.0 Luna requests and $0.0119 instead of 18.7 and $0.0140 (mean of 6 runs per arm), and reached the goal in the same number of rounds (2.8 in both, one run per arm never did). Refusals fell from 6 to 1. That is no clear effect:** the gap is smaller than the spread between runs of the same arm (no cover on B, memory off: 16 to 34 requests), and 3 runs per map and arm cannot show more.

Design: [fix memory](../decisions/fix-memory.md#eval-design-510-29s-last-criterion). Code: `backend/tests/eval_fix_memory.py`. Recordings, bot games and the raw results: `backend/tests/fixtures/memory_eval/` (`results.json`, `results.md`).

**Live spend: $0.127028** (168 requests; approved about $0.18, cap $0.25). Every run was recorded, so `uv run python -m tests.eval_fix_memory run` replayed all 12 for $0 (only the Luna seconds differed, by under 0.5 s a run). **Since #556 that no longer reproduces these numbers:** they come from the old seed store (7 fixes; the seed runs now make 16, 17 and 12 requests and 6 fixes: no cover on A round 4 is gone), and the rep2/rep3 recordings carry rule 3's old sentence, so reproducing them needs a live re-record.

## What was run

- **Seed:** the three recorded runs replayed with writes on and lookups off ($0): 7 approved fixes (paper rounds 1 to 3, no cover on A rounds 3 and 4, X near B rounds 1 and 2). The design said 5: after #505 and #511 the paper run reaches the goal, so it adds three fixes. The store is frozen during the eval.
- **Maps:** the two planted maps mirrored left to right with the spawn letters swapped, so each has a new `map_id`: **no cover on B** and **X near A**. Paper is out.
- **Arms:** memory off and memory on, 3 repeats each, one recordings folder per repeat, the off arm first. The best card is approved each round; a round with no card is skipped.
- **Start numbers (bots, as drawn):** spawn A's side wins as laid out / swapped / pooled.

| Map | Shares % | Gap | Original's gap |
|---|---|---|---|
| No cover on B | 90.6 / 9.1 / 90.8 | 40.9 | 40.6 (no cover on A) |
| X near A | 84.9 / 14.6 / 85.2 | 35.4 | 33.9 (X near B) |

## Per run

Spend is what the run's requests cost (replays included). Paid is what was billed live: on no cover B the memory arm replays rounds 1 and 2 of the off arm, so it paid less.

| Map | Memory | Repeat | Rounds to goal | Requests | Spend | Paid | Refusals | Past fixes shown in round |
|---|---|---|---|---|---|---|---|---|
| No cover on B | off | 1 | 3 | 16 | $0.0138 | $0.0138 | 0 | - |
| | on | 1 | 3 | 15 | $0.0133 | $0.0035 | 0 | 3 |
| | off | 2 | 3 | 25 | $0.0181 | $0.0181 | 0 | - |
| | on | 2 | never (gap 7.8) | 34 | $0.0256 | $0.0160 | 1 | 3, 4 |
| | off | 3 | never (gap 7.1) | 34 | $0.0273 | $0.0273 | 0 | - |
| | on | 3 | 3 | 15 | $0.0117 | $0.0023 | 0 | 3 |
| X near A | off | 1 | 2 | 10 | $0.0076 | $0.0076 | 3 | - |
| | on | 1 | 2 | 12 | $0.0073 | $0.0073 | 0 | 1, 2 |
| | off | 2 | 2 | 11 | $0.0082 | $0.0082 | 3 | - |
| | on | 2 | 2 | 12 | $0.0072 | $0.0072 | 0 | 1, 2 |
| | off | 3 | 2 | 16 | $0.0093 | $0.0093 | 0 | - |
| | on | 3 | 2 | 8 | $0.0064 | $0.0064 | 0 | 1, 2 |

All 12 runs are comparable (no call failed).

## Means per map and arm

| Map | Memory | Requests | Spend | Rounds to goal (never = 5) | Refusals |
|---|---|---|---|---|---|
| No cover on B | off | 25.0 | $0.0197 | 3.7 | 0 |
| | on | 21.3 | $0.0169 | 3.7 | 0.3 |
| X near A | off | 12.3 | $0.0084 | 2 | 2 |
| | on | 10.7 | $0.0070 | 2 | 0 |
| Both | off | 18.7 | $0.0140 | 2.8 | 1 |
| | on | 16.0 | $0.0119 | 2.8 | 0.2 |

Per round (16 rounds in each arm): 7.0 → 6.0 requests, $0.0053 → $0.0045. Call 1 alone found a card in 4 of 16 rounds without memory and 5 of 16 with it.

## What it shows, and what it does not

- **X near A:** the memory arm was shown one fix in rounds 1 and 2 of every run (a spawn move, then an X move), and call 1 proposed that kind of fix in all 6 rounds. Luna proposed the same kinds without help, so the two arms took the same 2 rounds. The one consistent difference is refusals: 3 in round 1 of two off runs, none in any memory run.
- **No cover on B:** a fix was shown in round 3 of every memory run (round 4 as well in repeat 2). Call 1 proposed a shown kind of fix in none of those 4 rounds, so the card Luna chose owed nothing visible to the block. The differences (25.0 → 21.3 requests, one run that never reached the goal in each arm) are Luna's run-to-run spread.

## Caveats

- **Easy case, by design:** each variant sees the fixes of its mirrored original. Leaving out the variant's own `map_id` removes nothing, because the store holds only the originals. A redrawn variant is the harder test.
- **Paired arms:** both arms of a repeat share one recordings folder, and on no cover B the memory arm replays the off arm's rounds 1 and 2 (no memory was shown there). The arms can only differ from round 3 on that map. Report Paid as the real bill.
- **3 runs per arm** can show a large effect and not a small one. No claim beyond "no clear effect" holds.
