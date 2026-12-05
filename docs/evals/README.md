# Evals

Every measured result is one line in [`results.jsonl`](results.jsonl), written through `append_result()` in `backend/app/evals/results.py`. The log is append only: a re-run adds lines and never rewrites old ones. Design and pass bars: [`decisions/evals.md`](../decisions/evals.md).

| Eval | Write-up | Re-run (from the repo root) |
|---|---|---|
| Fix runs (Luna, three maps) | [`fix-runs.md`](fix-runs.md) | `scripts/test.sh tests/test_fix_runs_recorded.py` (replays recordings, $0) |
| Fix memory (with and without past fixes) | [`fix-memory.md`](fix-memory.md) | `cd backend && uv run python -m tests.eval_fix_memory run` (replay; stale since #556) |
| Safety: photo metadata, keys | [`2026-12-05-safety.md`](2026-12-05-safety.md) | `cd backend && uv run python -m tests.eval_safety run` (no model call, appends to the log) |
| Safety: nothing changes without approval | [`2026-12-05-safety.md`](2026-12-05-safety.md) | `cd backend && uv run python -m tests.eval_safety approval` (no model call, appends to the log) |
| Sketch reader, rules, fix agent comparison | added by their tickets | added by their tickets |

Lines marked `backfilled` were added from the tables above, not measured by the helper; `stale` means the numbers no longer reproduce. Fix changes: [`changes.md`](changes.md).

Add the lines of a backfill once: `cd backend && uv run python -m app.evals.backfill` (a second run adds nothing).
