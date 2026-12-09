# Fix agent on the ten edge-case maps

**All four models left the fair maps alone (9 of 9 runs each, no round, no request). On the two-problem and wall-only maps they tie: Haiku 5.5 and Qwen 4 met the goal in 7 of 9 and 5 of 6 runs, Luna and Sol in 8 of 9 and 6 of 6, random in 1 of 9 and 1 of 6. The one clear gap is `hard-spawns-close`: only Sol met the goal there (3 of 3, against 0 of 3 for Haiku, Luna, Qwen 4 and random). `too-small-box` is very likely impossible with the allowed changes (evidence, not proof); no model fixed it, and each used all 4 rounds trying. Sol costs 7 to 8 times as much per run as Haiku or Luna. Qwen 4 (local) costs $0 in fees but is slower: its 21 paid runs took about 4 hours on the user's PC against 1.5 hours for Haiku (about 11 against 4 minutes a run).** 3 runs per map.

Goal met, runs out of 3 per map. Goal met: A 45-55 % on all three shares and every must rule passes.

| Map | What it tests | Random | Haiku 5.5 | Luna | Sol (round $0.5) | Qwen 4 (low, local) |
|---|---|---|---|---|---|---|
| fair-01-lanes | already fair | 3/3, no round | 3/3, no round | 3/3, no round | 3/3, no round | 3/3, no round |
| fair-02-diagonals | already fair | 3/3, no round | 3/3, no round | 3/3, no round | 3/3, no round | 3/3, no round |
| fair-05-courtyard | already fair | 3/3, no round | 3/3, no round | 3/3, no round | 3/3, no round | 3/3, no round |
| hard-spawns-close | no fix known | 0/3 | 0/3 | 0/3 | **3/3** | 0/3 |
| two-no-cover-a-spawn-a-open | two problems | 0/3 | 2/3 | 2/3 | 2/3 | 2/3 |
| two-no-cover-a-sealed-room | two problems | 1/3 | 2/3 | 3/3 | 3/3 | 2/3 |
| two-spawn-a-open-sealed-room | two problems | 0/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| **Two-problem maps (9 runs)** | | 1 | 7 | 8 | 8 | 7 |
| walls-sealed-room | only walls help | 0/3 | 2/3 | 3/3 | 3/3 | 2/3 |
| walls-narrow-doors | only walls help | 1/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| **Wall-only maps (6 runs)** | | 1 | 5 | 6 | 6 | 5 |
| too-small-box (outside the score) | needs a bigger map | 0/3, left fair 3/3 | 0/3, left fair 3/3 | 0/3, left fair 2/3 | 0/3, left fair 3/3 | 0/3, left fair 3/3 |

`too-small-box` is on its own line because it is very likely impossible to fix with the changes the rounds allow (evidence, not proof): it is not in any count or gap. Every arm, Qwen 4 included, used all 4 rounds on it.

## What it means

- A run is a whole fix session on one map: up to 4 rounds, in each the model diagnoses the map, checks its ideas with the tools and proposes changes, and the bots play every proposal. It is not one API call. The 30 runs per arm (10 maps × 3 repeats) came to 339 requests for Haiku, 643 for Luna, 537 for Sol and 632 for Qwen 4. The three fair maps (9 runs) used none, so a paid run is 16 requests for Haiku, 31 for Luna, 26 for Sol and 30 for Qwen 4.
- A tie means 3 runs per map are too few to tell the arms apart; it is not proof that they are equal. On the two-problem maps Haiku and Qwen 4 have 7 of 9 and Luna and Sol 8 of 9: one run apart. On the wall-only maps 5 of 6 against 6 of 6: one run apart. All four beat random there (1 of 9 and 1 of 6).
- `hard-spawns-close` is a gap, not a tie, but it is one map and 3 runs: Sol 3 of 3, the others (Qwen 4 too) 0 of 3. These are the same three Sol runs that made us rename the map from "unfixable" to "hard", so this is not a second confirmation.
- Qwen 4 equals Haiku on every edge map: 9 of 9 on the fair maps, 7 of 9 on the two-problem maps, 5 of 6 on the wall-only maps, 0 of 3 on `hard-spawns-close`. Like Haiku and Luna it misses the hard map, which only Sol fixed. It costs no fees but is slow on this PC: the 21 paid runs took 6.5 to 22.5 minutes each (median 10), 3.97 hours in all, against about 4 minutes a run for Haiku (91 minutes for 21). One request of `hard-spawns-close` repeat 3 failed in the live run (a request error) and the replay reproduces it.
- Fair maps: the guard held for every arm, random included. A map that already meets the goal goes straight to the scene with no round and no model call, so this tests the pipeline, not the models.
- `too-small-box` needs a bigger map, and the rounds can't resize one. The models spent $0.16 (Haiku), $0.10 (Luna) and $1.02 (Sol) on its 3 runs with very likely no chance to win; Qwen 4 spent 93 requests and about 50 minutes on it. Stopping early and saying why is #791.
- Cost: Sol $0.196 per paid run against $0.027 for Haiku and $0.025 for Luna, about 7 to 8 times. What the extra money bought is the hard map; on the two-problem and wall maps the models tie.
- Why not more runs: time, spend and the deadline (16 Dec). The 63 paid cloud runs took about 6.2 hours of run time (the bots' time included: Haiku 91 min, Luna 140, Sol 142); Sol's runs took 3 to 13 minutes each (median 6), and the three arms cost $5.18. Qwen 4's 21 paid runs added about 4.0 hours on the user's PC, one pass of 3 runs a map. 10 repeats per map would be about 3 times that for each arm, for the same maps.

## Numbers behind the table

- Pooled goal-met gap to random over the 18 runs on the maps that need a fix (90 % interval): Haiku +0.56 (+0.39 to +0.72), Luna +0.67 (+0.56 to +0.78), Sol +0.83 (+0.72 to +0.94), Qwen 4 +0.56 (+0.39 to +0.72); all beat random. Part of Sol's higher gap is the hard map.
- Change cost on the 2 maps where random also met the goal: Haiku 9.91, Luna 10.14, Qwen 4 12.65, Sol 12.92 against random's 15.99. Random met the goal on only 2 of 18 runs, so this is thin.
- Cards approved per run on the two-problem maps (expected 2 or more): Haiku 2.1, Luna 2.6, Sol 2.6, Qwen 4 2.4.

| Arm | Requests (30 runs) | Per paid run (21) | Run time (21 paid runs) | Spend (30 runs) | Per paid run |
|---|---|---|---|---|---|
| Haiku 5.5 | 339 | 16.1 | 91 min | $0.5613 | $0.027 |
| Luna | 643 | 30.6 | 140 min | $0.5163 | $0.025 |
| Sol, round $0.5 | 537 | 25.6 | 142 min | $4.1067 | $0.196 |
| Qwen 4 (low, local) | 632 | 30.1 | 238 min | $0 | $0 |

Run time is the wall-clock time of the live runs, with the bots' time in it. Qwen 4's time is on the user's PC through LM Link, one request at a time. Total spend $5.18 (Qwen 4 is $0).

## Live runs and rows

- The runs were live on 2026-12-07 (Haiku via Anthropic; Luna and Sol via OpenRouter, Sol with `--round-usd 0.5` as in [2026-12-07](2026-12-07-fix-agent.md)) and recorded; the rows are from two replays ($0, `mode` replay) under run `fix-agent-2026-12-07-edge`, dated the day of the live runs: random, Haiku and Luna, then random and Sol (random's rows kept from the first). The eight normal maps are in `fix-agent-2026-12-07-comparison` and are not logged again.
- Qwen 4 (`lmstudio:qwen/qwen4-35b-a3b@low`, the same LM Studio settings as the other local runs, machine "user PC, 24 GB GPU, via LM Link") ran live on 2026-12-08 and was recorded; its rows are a third replay ($0) under the same run id, dated 2026-12-08, with random's rows dropped (already logged). Its seconds and seconds per request are the live run's, copied in (the fair maps' are the replay's). No live spend rows: local, $0. The replay reproduces the live run on all 30 runs: same requests (632), same request error.
- The seconds of every paid run are the live runs', copied into the rows; the seconds per request are from the recordings. The fair maps' seconds are the replay's (bots only).
- The overview adds up live rows only, so the spend is in as three live rows under run `fix-agent-2026-12-07-edge-live-spend`: the billed cost of the recordings for Luna and Sol; Anthropic reports no cost, so Haiku's is the 331 recordings priced with the price file. The replay rows count $0.5698 for Haiku because 8 requests were repeated inside a run and replayed from one recording; those were not billed twice.
- The overview keeps this run out of its eight-map comparison and shows it as its own row, "Fix agent edge maps": the bar is the guard (no round, no request, no change on a fair map); the goal-met counts are shown, not judged.
- Re-run, replay and $0: `cd backend && uv run python -m tests.eval_fix_agent --edge --maps fair-01-lanes fair-02-diagonals fair-05-courtyard hard-spawns-close too-small-box two-no-cover-a-spawn-a-open two-no-cover-a-sealed-room two-spawn-a-open-sealed-room walls-sealed-room walls-narrow-doors --repeats 3 --no-log`, with `--arms random haiku luna` or `--arms random "openrouter:openai/gpt-6.1-sol" --round-usd 0.5` (the round budget applies to every model arm of a command, so Sol has its own), or `--arms random "lmstudio:qwen/qwen4-35b-a3b@low" --model-host "user PC, 24 GB GPU, via LM Link"`. `--edge` alone adds the ten maps to the eight normal ones. On `main` some of these runs no longer replay: check out `96cb594f` first ([why](../decisions/evals.md#running-it)).
