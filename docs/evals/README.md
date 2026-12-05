# Evals

Every measured result is one line in [`results.jsonl`](results.jsonl), written through `append_result()` in `backend/app/evals/results.py`. The log is append only: a re-run adds lines and never rewrites old ones. Design and pass bars: [`decisions/evals.md`](../decisions/evals.md).

| Eval | Write-up | Re-run (from the repo root) |
|---|---|---|
| Fix runs (Luna, three maps) | [`fix-runs.md`](fix-runs.md) | `scripts/test.sh tests/test_fix_runs_recorded.py` (replays recordings, $0) |
| Fix memory (with and without past fixes) | [`fix-memory.md`](fix-memory.md) | `cd backend && uv run python -m tests.eval_fix_memory run` (replay; stale since #556) |
| Rule cases (pass count per rule) | [`2026-12-05-rules-and-bots.md`](2026-12-05-rules-and-bots.md) | `cd backend && uv run python -m tests.eval_rule_cases` (about 25 s, no model) |
| Sketch reading (40 generated sketches and the 8 hand-drawn maps; code vs code + Jev) | `YYYY-MM-DD-sketch-reading.md`, written by the run | `cd backend && uv run python -m app.evals.sketch_eval` (replay, $0; `--no-log` prints only; `--live` records the Jev answers that have no recording; hand-drawn photos go in `docs/evals/photos/<map>-<medium>.png`, a map without one is skipped) |
| Fix agent comparison | added by its ticket | added by its ticket |

Lines marked `backfilled` were added from the tables above, not measured by the helper; `stale` means the numbers no longer reproduce. Fix changes: [`changes.md`](changes.md).

Add the lines of a backfill once: `cd backend && uv run python -m app.evals.backfill` (a second run adds nothing).
