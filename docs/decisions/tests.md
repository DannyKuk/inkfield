# Test speed

**Decided 2026-12-04, #607.** Backend suite on main: about 150 s parallel plus 59 s serial; after: about 125 s plus 59 s. Same 5493 tests before and after, none removed, skipped or weakened.

- #607 changed the parallel pass from xdist `--dist load` to `--dist worksteal` → about 1.2× faster (152 s → 125 s, mean of two runs each) because a worker that runs dry now takes the tail of a busy worker's queue instead of waiting behind it.
- #607 changed the pre-push secret scan from the whole history to the pushed commits → about 90× faster (4.5 s → 0.05 s on a quiet machine, 14 s when loaded) because the old commits were scanned again on every push.
- #607 changed `test_scene_output.py` so each sample and theme is built in Blender once for all xdist workers → 1.25× faster (CPU 104 s → 82 s, wall 18 s → 15 s) because the workers each rebuilt the scenes the others had just built.

Numbers are from a shared machine (load average 7 to 17; another session ran bots), so each pair was run back to back through the test lock. Main and branch ran alternately, twice each: parallel pass 157.9 s and 146.7 s on main, 126.9 s and 122.4 s on the branch; serial pass 58.8 s and 58.6 s against 58.6 s and 58.6 s (unchanged).

## What stays as it was, and why

- **Test ordering (slowest first):** tried a collection hook that puts the slowest tests at the head of different workers' shares. With `worksteal` it ran 102 s against 98 s without (two runs each; these ran under a different load than the 125 s headline above, so compare them only with each other), with `load` 126 s against 120 s (one run). Dropped.
- **Vitest `pool: 'vmThreads'`:** 6 tests fail (the "no document on the server" ones and the layout schema test). **`isolate: false`:** 1 to 18 tests fail, a different set each run (state leaks between files). **`pool: 'threads'`:** 6.7 s against 6.8 s, no gain. The whole frontend suite is 6.8 s (1080 tests), so it stays as it is.
- **`test_read_stage.py`:** a case takes about 4.9 s, of which about 3.5 s is the run itself (reading, pause, resume in the app) and about 1.2 s the test's own `read_sketch` calls. The runs mutate state and each case answers differently, so they stay isolated; sharing the 1.2 s would save under 1% of the suite's CPU.
- **The paper round "replayed by many tests":** only `test_fix_runs_recorded.py` and `test_end_to_end_fix_rounds.py` replay the recorded round, once each and with different drivers and answers (the end-to-end run also approves both fences). `test_fix_memory_graph.py` and `test_pipeline_fix_round.py` (profiled) each run their own script (other answers, errors, stores) and spend their time in the app's fix validation (`fixes/validate.py`, `rules/map_area.py`), which is app code. Nothing to share without caching in the app.
- **Bot runs "larger than needed":** `test_pipeline_stages.py`, `test_api_rounds.py` and `test_pipeline_fix_round.py` already use small rounds (`ROUNDS_PER_BATCH` 6, 4 rounds, fake bots); the remaining big ones assert counts or the process pool.

## Not done (ideas from the measurement)

Caching grids, walk graphs and the map area by layout, vectorising `grid.py`, computing the fix baseline once, and marking the three slowest serial tests `slow` are app-code or coverage changes, left out on purpose. The 40 s tests (`test_end_to_end_fix_rounds`, `test_fix_runs_recorded`) are mostly rules and validation work in the app, so they set the floor of the parallel pass until the first of these is done.

## The secret scan

`scripts/check.sh secrets` still scans the whole history (so does a manual run and the paused CI job). The pre-push hook sets `MAP_PROTOTYPER_SECRETS_SINCE` to the remote branch's tip, or for a new branch the merge-base with the target remote's own main (`refs/remotes/<remote>/main`), and gitleaks then scans only `<base>..HEAD`. With no known base (that remote has no main ref, or the push goes to a URL) it scans everything; a `MAP_PROTOTYPER_SECRETS_SINCE` that isn't a commit fails the check. Findings still print rule, file and line only (checked with a planted token).
