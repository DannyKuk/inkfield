# X and spawns spread ±0.5 m: what the bots read (2026-12-04, #647)

**Playing each test over 16 versions of the map, with X and both spawns nudged up to 0.5 m, turns v3's 50.5% "fair" into 55.8% with a likely range of 52.4–59.2%, so it reads borderline (17 of 18 runs); v2 stays unfair (67.1%, now far: swapped 32.8%), the paper and digital samples stay fair, and the whiteboard sample stays far. The range of the 16 versions themselves is no verdict: even the digital sample's versions run 42–55%.**

Bots only, no model calls. Numbers are the spawn_a side's share over both arrangements (pooled). Settings are a fix round's re-test (seed 1250, 4000 rounds per side) unless a row says otherwise. Prototype: `spread.py` (not the app's bots; the app's `run` is unchanged).

## How the prototype spreads

- 16 versions. Each coordinate of X, spawn A and spawn B takes 16 evenly spaced values from −0.5 to +0.5 m, in an order shuffled once with a fixed seed (`TABLE_SEED`), so the nudges average to the drawn spot. Version *k* plays at placement *k* mod 4; pair *i* of the rounds plays on version *i* mod 16. Round counts as today.
- A nudged marker stays at its drawn spot in that version when it would leave the map, or when its cleared square (the 7 × 7 cells the bots open around every marker) would open a wall, cover or off-map cell the drawn spot's square doesn't. On the paper sample 6 of the 48 nudges stay; on the other maps none.
- Reproduced first: v3 with no nudges gives 49.8 / 48.8%, the card's re-test, exactly.

## The case maps (`results/matrix.jsonl`, `summary.py`, `ranges.py`)

| Map | Today (as laid out / swapped) | With the spread | Likely range | 16 versions | Outcome |
|---|---|---|---|---|---|
| v2 (round 2's map before) | 61.8 (62.0 / 38.5) | 67.1 (67.0 / 32.8) | 64.8–69.5 | 52.9–71.0 | far (today unfair) |
| v3 (round 2's card) | 50.5 (49.8 / 48.8) | 55.8 (55.4 / 43.9) | 52.4–59.2 | 42.9–70.3 | borderline, unfair under it (today fair) |
| Digital sample | 49.1 (49.7 / 51.6) | 48.4 (49.0 / 52.1) | 47.3–49.5 | 42.2–54.5 | fair |
| Paper sample | 49.4 (49.0 / 50.1) | 49.4 (49.0 / 50.1) | 48.5–50.4 | 44.8–53.6 | fair |
| Whiteboard sample | 75.2 (74.6 / 24.3) | 74.9 (74.8 / 25.0) | 73.3–76.5 | 62.2–79.6 | far |

Outcomes by the drafted rule (`outcome.py`): fair = all three shares in 45–55%; far = one more than 15 points out; borderline = the likely range holds 45 or 55%, or #587's bar rule says so.

The likely range is the share ± 1.96 standard errors of the 16 versions, each compared only with the 3 others at its placement (the placements are fixed, so their differences don't move the share). With no nudges it reads the dice only: v3 49.3–51.7, v2 60.8–62.7.

**How stable:** 16 offset tables (seeds 1–15 and 647) and the seeds 1350 and 8–11 (4 × 1000, the playtest stage's shape), 18 runs a map (`results/tables.jsonl`):

| Map | Share over the 16 tables | Outcome in 18 runs |
|---|---|---|
| v2 | 64.0–67.1 (sd 0.8) | far 11, unfair 7 |
| v3 | 52.6–58.5 (sd 1.6) | borderline 17 (fair under it 6, unfair 11), unfair 1 |
| Digital sample | 47.7–49.8 (sd 0.6) | fair 18 |

The range is close to the real scatter: its standard error (v2 1.6, v3 2.1, digital 0.6 points) against the spread over tables plus the dice (v2 1.0, v3 1.7, digital 0.8): a little wide on v2 and v3, a little narrow on digital. The plain standard error over all 16 versions would also count the fixed placements (digital 0.9).

**Fewer versions:** 4 versions (one per placement) read v2 70.7% and v3 56.0%, 32 read 64.0 / 53.7%: the share then hangs on where 4 points fall. **X only** (spawns not nudged) reads within 1.5 points of X and spawns: v2 66.0, v3 55.4%.

## Jumpiness along the slope (`results/row.jsonl`, `results/column.jsonl`)

X moved 0.25 m at a time through v3's corner of the spike's sweep: the row dy = −0.25 m (dx 0 to +1 m) and the column dx = +0.75 m (dy −1 to +1 m).

| | Largest step | Mean step | Steps of 3 points or more |
|---|---|---|---|
| Today | 8.4 | 3.6 | 6 of 12 |
| Spread | 6.8 | 2.6 | 5 of 12 |

Row today 61.7, 57.9, 55.3, 47.2, 48.3 → spread 65.1, 58.3, 56.6, 53.0, 49.5. Column today 54.2, 49.7, 47.0, 47.2, 50.9, 51.9, 53.0, 59.2, 67.6 → spread 54.0, 54.2, 52.8, 53.0, 54.9, 57.8, 60.9, 63.2, 66.4. The cliffs become a slope, but the map really is steep here (about 15 points over 1.5 m), which is why the label is needed. Of the 13 positions (one is in both), 7 read borderline, 3 unfair, 2 far and 1 fair: X at (40.31, 32.84), 49.5% (46.0–53.1), while X 0.5 m from it read 55.3% in the spike's sweep. The label is about the share, not every spot.

## Time (`results/build-time.txt`, the `s` column of `matrix.jsonl`)

| | Today (4 arenas) | Spread (16) |
|---|---|---|
| A test on 8 workers, samples, v2, v3 (seeds 8–11 × 1000 or 1250 × 4000) | 1.1–1.5 s | 1.9–2.9 s |
| One option's arenas in one process: samples, v2 | 0.21–0.26 s | 0.85–1.04 s |
| The same on a busy map at the cap (80 × 113 m, 150 walls and cover edges in one band, #480's slowest kind) | 2.91 s | 11.64 s |

## Files

- `spread.py`: one map, X optionally moved first, any K, spread, seeds and table seeds; one JSON line per run.
- `summary.py`, `ranges.py`, `outcome.py`: the tables above. `build_time.py`: arena build times.
- `round_time.py` (`results/round-time.txt`, added with the app's code): a whole fix round's time on the busy map, main's `app` against the branch's (the app shares a placement's openness probes between its 4 versions).

Run from `backend/` with `PYTHONPATH=$PWD uv run python ../docs/spikes/2026-12-spread-rule/<script> …` (add `:$PWD/../docs/spikes/2026-12-spread-rule` to `PYTHONPATH` for `build_time.py`).
