# Evals

Start with the one-page [overview](overview.md), generated from the log: `cd backend && uv run python -m app.evals.overview`.

Every measured result is one line in [`results.jsonl`](results.jsonl), written through `append_result()` in `backend/app/evals/results.py`. The log is append only: a re-run adds lines and never rewrites old ones. After adding lines to the log (any eval run without `--no-log`), changing the table below, or merging main into a branch whose log changed, regenerate the overview with `cd backend && uv run python -m app.evals.overview`: `test_committed_overview_is_up_to_date` fails until you do. Design and pass bars: [`decisions/evals.md`](../decisions/evals.md).

| Eval | Write-up | Re-run (from the repo root) |
|---|---|---|
| Fix runs (Luna, three maps) | [`fix-runs.md`](fix-runs.md) | `scripts/test.sh tests/test_fix_runs_recorded.py` (replays recordings, $0) |
| Fix memory (with and without past fixes) | [`fix-memory.md`](fix-memory.md) | `cd backend && uv run python -m tests.eval_fix_memory run` (replay, $0; add `--no-log` to skip the log lines) |
| Safety: photo metadata, keys | [`2026-12-05-safety.md`](2026-12-05-safety.md) | `cd backend && uv run python -m tests.eval_safety run` (no model call, appends to the log) |
| Safety: nothing changes without approval | [`2026-12-05-safety.md`](2026-12-05-safety.md) | `cd backend && uv run python -m tests.eval_safety approval` (no model call, appends to the log) |
| Safety: written instructions in sketches and in text for Luna (followed and obeyed counts) | [`2026-12-05-safety.md`](2026-12-05-safety.md) | `cd backend && uv run python -m tests.eval_safety injection` (replay, $0, appends to the log; `--live` records missing answers: at most 5 Luna requests) |
| Rule cases (pass count per rule) | [`2026-12-05-rules-and-bots.md`](2026-12-05-rules-and-bots.md) | `cd backend && uv run python -m tests.eval_rule_cases` (about 25 s, no model) |
| Bot sanity (symmetric maps near 50 %, planted imbalances caught) | [`2026-12-05-rules-and-bots.md`](2026-12-05-rules-and-bots.md) | `cd backend && uv run python -m tests.eval_bot_sanity` (14 maps, under a minute on every core; `--maps` picks some) |
| Sketch reading (40 generated sketches and the 8 hand-drawn maps; code vs code + Jev) | [`2026-12-08-sketch-reading.md`](2026-12-08-sketch-reading.md), earlier run [`2026-12-05-sketch-reading.md`](2026-12-05-sketch-reading.md) (a re-run writes `<its date>-sketch-reading.md`, replacing a same-day file) | `cd backend && uv run python -m app.evals.sketch_eval` (replay, $0; `--no-log` prints only; `--live` records the Jev answers that have no recording; hand-drawn photos go in `docs/evals/photos/<map>-<medium>.png`, a map without one is skipped) |
| Fix agent comparison (random, Haiku 5.5, Luna on 8 maps, 3 repeats; the local arm: Qwen 4 @low on the same 8 maps, 3 repeats, 24 runs, $0, run on the user's GPU; [spike](../spikes/2026-12-06-local-model.md)) | [`2026-12-05-fix-agent.md`](2026-12-05-fix-agent.md) (random, Haiku 5.5, Luna) and [`2026-12-06-fix-agent.md`](2026-12-06-fix-agent.md) (with the local arm) and [`2026-12-07-fix-agent.md`](2026-12-07-fix-agent.md) (with GPT-6.1 Sol, tools off and on) (a re-run writes `<its date>-fix-agent.md`, replacing a same-day file, then hand-edited opening) | `cd backend && uv run python -m tests.eval_fix_agent --no-log` (replay, $0, about 30 min, the random arm plays bots; without `--no-log` it appends to the log; `--arms` picks arms; a request with no recording is a skipped run; `--live --cap USD` with `MODEL_MODE=record` records the missing answers) |
| Fix agent: smaller local models screened on `no-cover-a` (gpt-oss 20B, GLM 4.7 Flash, Gemma 4 26B A4B QAT; 3 runs each, pass at 2 of 3) | [`2026-12-07-fix-agent-screening.md`](2026-12-07-fix-agent-screening.md) | `cd backend && uv run python -m tests.eval_fix_agent --arms "<arm>" --maps no-cover-a --repeats 3 --no-log` (replay, $0, minutes), with `<arm>` one of `lmstudio:openai/gpt-oss-20b@low`, `lmstudio:zai-org/glm-4.7-flash@low`, `lmstudio:google/gemma-4-26b-a4b-qat@low` |

Lines marked `backfilled` were added from the tables above, not measured by the helper; `stale` means the numbers no longer reproduce. Fix changes: [`changes.md`](changes.md).

Add the lines of a backfill once: `cd backend && uv run python -m app.evals.backfill` (a second run adds nothing).
