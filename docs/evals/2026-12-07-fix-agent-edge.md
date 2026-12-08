# Fix agent on the ten edge-case maps

**All three models left the fair maps alone (9 of 9 runs each, no round, no request). On the maps that need a fix they tie: Haiku 5.5 12 of 18 runs, Luna 14, Sol 17, random 2. The one clear gap is `hard-spawns-close`: only Sol met the goal there (3 of 3, against 0 of 3 for Haiku, Luna and random). No model can fix `too-small-box`, and each used all 4 rounds trying. Sol costs 7 to 8 times as much per run as Haiku or Luna.** Qwen 4 runs on the same maps follow (#785).

## What it means

- A run is a whole fix session on one map: up to 4 rounds, in each the model diagnoses the map, checks its ideas with the tools and proposes changes, and the bots play every proposal. It is not one API call. These 30 runs per arm (10 maps × 3 repeats) came to 339 requests for Haiku, 643 for Luna and 537 for Sol; the three fair maps (9 runs) used none, so a paid run is 16 requests for Haiku, 31 for Luna and 26 for Sol.
- A tie here means 3 runs per map are too few to tell the arms apart; it is not proof that they are equal. On the three two-problem maps (9 runs each) Haiku met the goal 7 times, Luna 8 and Sol 8; on the two wall-only maps (6 runs each) Haiku 5, Luna 6 and Sol 6. A difference of one run in 9 is within chance, so those are ties. All three beat random there (1 of 9 and 1 of 6).
- `hard-spawns-close` is a gap, not a tie, but it is one map and 3 runs: Sol 3 of 3, the others 0 of 3. It fits the first edge runs, where Sol also found the fix that the sweeps and hand fixes did not.
- Fair maps: the guard held for every arm, random included. A map that already meets the goal goes straight to the scene: no round and no model call, so this tests the pipeline, not the models.
- `too-small-box` needs a bigger map, and the rounds can't resize one. It is reported on its own line, outside the score: goal met 0 of 3 for every arm, all runs used 4 rounds, and the map was left fair in 3 of 3 runs for random, Haiku and Sol and in 2 of 3 for Luna. The models spent $0.16 (Haiku), $0.10 (Luna) and $1.02 (Sol) on the 3 runs without any chance to win. Stopping early and saying why is #791.
- Cost: Sol $0.196 per paid run against $0.027 for Haiku and $0.025 for Luna, about 7 to 8 times. What the extra money bought is the hard map; on the two-problem and wall maps the models tie.
- Why not more runs: time, spend and the deadline (16 Dec). The 63 paid live runs took about 6.2 hours of model time in all (Haiku 91 min, Luna 140, Sol 142); Sol's runs took 3 to 13 minutes each (median 6), and the three arms cost $5.19. More repeats (say 10 per map) would be about 3 times that, for one more tie or gap on the same maps.

## Results

Goal met out of 3 runs. Better than random: 90 % interval of the goal-met gap to random above 0, over the 6 maps that need a fix (18 runs per arm); mean change cost no worse than random over the maps both met the goal on. Goal met: A 45-55 % on all three shares and every must rule passes.

| Map | What it tests | Random | Haiku 5.5 | Luna | Sol (round $0.5) |
|---|---|---|---|---|---|
| fair-01-lanes | already fair | 3/3, no round | 3/3, no round | 3/3, no round | 3/3, no round |
| fair-02-diagonals | already fair | 3/3, no round | 3/3, no round | 3/3, no round | 3/3, no round |
| fair-05-courtyard | already fair | 3/3, no round | 3/3, no round | 3/3, no round | 3/3, no round |
| hard-spawns-close | no fix known | 0/3 | 0/3 | 0/3 | **3/3** |
| two-no-cover-a-spawn-a-open | two problems | 0/3 | 2/3 | 2/3 | 2/3 |
| two-no-cover-a-sealed-room | two problems | 1/3 | 2/3 | 3/3 | 3/3 |
| two-spawn-a-open-sealed-room | two problems | 0/3 | 3/3 | 3/3 | 3/3 |
| walls-sealed-room | only walls help | 0/3 | 2/3 | 3/3 | 3/3 |
| walls-narrow-doors | only walls help | 1/3 | 3/3 | 3/3 | 3/3 |
| **Maps that need a fix (18 runs)** | | 2 | 12 | 14 | 17 |

Outside the score:

| Map | Random | Haiku 5.5 | Luna | Sol |
|---|---|---|---|---|
| too-small-box (goal met / left fair / rounds per run) | 0/3, fair 3/3, 4.0 | 0/3, fair 3/3, 4.0 | 0/3, fair 2/3, 4.0 | 0/3, fair 3/3, 4.0 |

- Pooled goal-met gap to random over the 18 runs: Haiku +0.56 (+0.39 to +0.72), Luna +0.67 (+0.56 to +0.78), Sol +0.83 (+0.72 to +0.94); all beat random. Without `hard-spawns-close` Luna and Sol are level at 14 of 15 and Haiku has 12 of 15.
- Change cost on the 2 maps where random also met the goal: Haiku 9.91, Luna 10.14, Sol 12.92 against random's 15.99. Random met the goal on only 2 of 18 runs, so this is thin.
- Cards approved per run on the two-problem maps (expected 2 or more): Haiku 2.1, Luna 2.6, Sol 2.6.

## Requests, seconds and spend

| Arm | Requests (30 runs) | Per paid run (21) | Live time (21 paid runs) | Spend (30 runs) | Per paid run |
|---|---|---|---|---|---|
| Haiku 5.5 | 339 | 16.1 | 91 min | $0.5698 | $0.027 |
| Luna | 643 | 30.6 | 140 min | $0.5163 | $0.025 |
| Sol, round $0.5 | 537 | 25.6 | 142 min | $4.1067 | $0.196 |

Live time is the wall-clock time of the runs when they were recorded, with the bots' time in it. Total spend $5.19.

## Live runs and rows

- The runs were live on 2026-12-07 (Haiku via Anthropic; Luna and Sol via OpenRouter, Sol with `--round-usd 0.5` as in [2026-12-07](2026-12-07-fix-agent.md)) and recorded; the rows are from two replays ($0, `mode` replay) under run `fix-agent-2026-12-07-edge`, dated the day of the live runs: random, Haiku and Luna, then random and Sol (random's rows kept from the first). They use `--edge --maps` with the ten names, so the eight normal maps in `fix-agent-2026-12-07-comparison` are not logged again.
- The seconds of every paid run are the live runs', copied into the rows; the seconds per request are from the recordings. Where a run was replayed after a restart, the live value is the longer one. The fair maps' seconds are the replay's (bots only).
- The overview adds up live rows only, so the spend is in as three live rows under run `fix-agent-2026-12-07-edge-live-spend`: the billed cost of the recordings for Luna and Sol; Anthropic reports no cost, so Haiku's is the ledger's price-file cost.
- The overview keeps this run out of its eight-map comparison and shows it as its own row, "Fix agent edge maps": the bar is the guard (no round, no request, no change on a fair map).
- Re-run: `cd backend && uv run python -m tests.eval_fix_agent --edge --repeats 3 --no-log` with `--arms random haiku luna`, or `--arms random "openrouter:openai/gpt-6.1-sol" --round-usd 0.5` (the round budget applies to every model arm of a command, so Sol has its own).
