# Rules and bots (2026-12-05)

Rule cases: 1,409 of 1,411 pass; the 2 that fail are one row rule 9 still gets wrong (known, listed below). Bot sanity is added by its own section.

Results are lines in [`results.jsonl`](results.jsonl) (run `rule-cases-2026-12-05`); design and bars: [`decisions/evals.md`](../decisions/evals.md).

## Rule cases

Re-run: `cd backend && uv run python -m tests.eval_rule_cases` (about 25 s; add `--no-log` to only print). It runs the rules' example-layout tests once and counts passes per rule. No model is called.

A case is one pytest item that builds a small layout and checks a rule's answer. Rule 9's count is large because each of its example layouts is also run turned, reversed, shifted and with float noise, and each run is one item. Tests of the parts under the rules (grid, sight, noise), of the registry and config, and of speed are not cases. Known-wrong rows (strict xfail in the suite) run as ordinary tests here, so they count as failed; the suite itself calls them expected failures.

| Rule | Cases | Pass |
|---|---|---|
| 1 spawns far apart | 5 | 5 |
| 2 spawns can't see each other | 3 | 3 |
| 3 no spawn camping | 8 | 8 |
| 4 X has cover | 10 | 10 |
| 5 X not visible from a spawn | 3 | 3 |
| 6 two routes to X | 12 | 12 |
| 7 no long open crossings | 7 | 7 |
| 8 no extreme sightlines (and the duel across X) | 62 | 62 |
| 9 passages wide enough | 1,281 | 1,279 |
| 10 no sealed areas | 14 | 14 |
| 11 similar timing to X | 6 | 6 |

**Failing:** rule 9, row `sealed-slit-into-strip-lane` (`tests/rule9_cases.py`, `MAIN_WRONG`): across a lane 2 m or longer a gap is never a nook, so the pocket at the lane's closed end still counts as a narrow passage. It shows as 2 failed items (the row itself and its float-noise run). The bar "every case passes" is therefore not met for rule 9.

Rules 1, 2, 5 and 11 have only 3 to 6 cases each, so a pass count there says little.
