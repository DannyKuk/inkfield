# Editor: what saving an edit does to the run

**Proposed (2026-11-28, #337); the user confirms in the issue.** What `POST /runs/{id}/layout` (built in #345) does in each run state. Each case row is a test: run state, HTTP answer, what the graph does, the version list after.

## The rule

1. You can save only when the run has a layout and is not running or waiting on a question: `done`, `failed` or `stalled`. Everything else gets 409 and leaves the run as it was.
2. A save adds a layout version (stage `edit`). The run starts again from `check`, and the fix rounds start again at round 1 with fresh proposals.
3. Nothing is deleted: older versions, results, answers, stage rows and events stay.

## Cases

Body: `{"layout": Layout, "base_version": n}`. `base_version` is the version the editor opened. "Has a layout" means the checkpoint's `layout_versions` is not empty, which is true only once `read` has finished.

| # | Run state (how the code sees it) | HTTP | What the graph does | Versions after |
|---|---|---|---|---|
| 1 | `queued`: a row, no checkpoint values | 409 `conflict`, "nothing to edit yet" | nothing | `[]` |
| 2 | `running` while reading: the driver is active and there are no versions | 409 | reading goes on | `[]` |
| 3 | `waiting` on a read question: an interrupt in `read_question`, no versions | 409 | the question stays pending with the same `interrupt_id` | `[]` |
| 4 | `failed` or `stalled` before a layout exists (a read that failed, `letters` skipped) | 409 | nothing; the user starts a new run (upload or draw) | `[]` |
| 5 | `running` with a layout: the driver is active in `check`, `playtest`, `propose_fixes`, `apply` or `scene` | 409, "the run is running" | the stage goes on; nothing is cancelled | unchanged |
| 6 | `waiting` on approval: an interrupt in `approve` (refused, [ui.md](../ui.md#decided-2026-11-25-98) decision 5) | 409, "answer the fix-round question first" | the question stays pending with the same `interrupt_id`; its cards still rest on the newest version | unchanged |
| 7 | `done` (no `next`, no interrupt) | 202 + Run, `status` `running`, the new version already in `versions` | from `check`: `playtest`, then `scene` if the goal is met, else round 1 | `[…, {n+1, stage: "edit"}]` |
| 8 | `failed` with a layout: a node raised, `error` set, `next` = that node | 202 + Run, also for an unchanged layout | the failed node is not retried; `error` is cleared; from `check` as in row 7 | `[…, edit]` |
| 9 | `stalled` with a layout: crash or shutdown between stages, `next` set, no interrupt (a cancelled `propose_fixes` too) | 202 + Run, also for an unchanged layout | the pending node is dropped; from `check` as in row 7 | `[…, edit]` |
| 10 | Two saves, or a save and an answer, at the same moment | the first 202, the second 409 | the save claims the run the way an answer does, before it writes anything | one new version |
| 11 | `base_version` is not the newest version (two tabs; a fix was applied after the editor opened) | 409, "the map changed since you opened the editor" | nothing | unchanged |
| 12 | Layout breaks the contract (no X, a point outside `size_m`) | 422 `validation_error` | nothing | unchanged |
| 13 | `done`, and the layout equals the newest version after the `outside` clean-up (below) | 422 `no_change` | nothing (a rerun would pay for fix rounds again for nothing) | unchanged |
| 14 | No such run | 404 `run_not_found` | nothing | n/a |

The checks run in this order: 404, then the body (415, 413, 422), then the state (409), then `no_change`. No pending interrupt is ever thrown away, because both states that have one (rows 3 and 6) are refused. Saving is also the way to restart a failed or stalled run that has a layout, with or without a change. No route continues one today. Rows 5 and 6 narrow ui.md decision 5: approving or skipping opens no window, because the next round starts at once. Only Stop does, once the scene is built.

## After a save

- **New version:** `{version: n+1, stage: "edit", note: "Edited", round: null, option: null, cost: null}`, appended. Version 1 (what was read) and every `apply` version stay in the list. A later `apply` with `round: 1` belongs to the pass that starts at the nearest `edit` before it.
- **Next stage:** `check` on the new version, then `playtest`. Goal met: `scene` (built again; the old one is served, with its old `layout_version`, until then). Missed: round 1, Spawns.
- **Fix rounds start again at round 1** with fresh proposals. Everything kept per round is kept per pass, where a pass starts at version 1 or at an edit: the stored proposer answers, the ledger tag with its $0.02 budget, and the retry count. Today these are keyed by run, round and try, so without this a second round 1 would replay the cards made for the old map, or find its budget already spent. Test: a round 1 after an edit sends new proposer calls, and its cards' `before` is the edited layout.
- **Kept in the state:** `approved` (the answer log), `read_answers` and `reader` (`read` never runs again), and the old `check`, `playtest` and `scene` until their stages run again; each carries `layout_version`. Reset: `round` to 1, `fix_round` cleared. `cost_usd` is left alone (it adds up).
- **Events:** the new stages append to the run's event log; ids carry on. A client whose stream ended with `finished` reconnects with `Last-Event-ID` and gets the new events. A stream read from the start stops at the old `finished` or `error` (it ends at the first terminal event), so #345 either has the client resume from the last id or skips a terminal event that later events follow. Test: after a save, a stream from the start reaches the new `check`.
- **Run budget:** the run's cap (`RUN_BUDGET_USD`, $0.25) counts every call of the run over all passes. Once it is spent, the next model call is refused and the run ends `failed` with the budget message, as today. It continues after the cap is raised.
- **How (for #345):** claim the run, then write the checkpoint with `aupdate_state(..., as_node="read")` and start the driver with no input. Checked on the real graph (stub stages) from `waiting` and `done`, and on a small graph from `failed`: after the update, `next` is `("check",)`, and a pending interrupt is dropped (so the 409s above must come first). Until the driver starts, `view()` reads the run as `stalled` (a `failed` run stays `failed`). A crash in that window leaves the run with `check` as its next stage.

## `outside` points and block-or-room answers

The read stage already applied block-or-room and letter-wall answers to version 1's walls and covers: a "block" is a full cover, a "room" is walls. Nothing else stores them, so no answer can go stale. After an edit they are just shapes the user can change. A newly sealed area is flagged by rule 10. Nothing is asked again, because `read` doesn't run.

`outside` points are part of the layout the editor sends. **Requirement on the editor:** it shows, live, the ground the points take off the map (from `map_area`, next to the live rule results), so saving is the user's approval of what they see. If the editor doesn't do that, the server also removes a point whose ground grew (O6 becomes "removed"). The server removes, on save, every point that lies in no cut-off region a marker walks to. Such a point does nothing now, and removing it stops it from taking ground after a later edit. Measured on the slanted test outline (answered: 221 cells off):

| # | The edit | The point then | On save | Cells off |
|---|---|---|---|---|
| O1 | Nothing near the gap | in the same region | kept | 221 |
| O2 | A wall now covers the point | in a wall cell, in no region | removed; the ground stays on the map | 0 |
| O3 | A spawn moved into that ground | on the markers' ground (never dropped) | removed | 0 |
| O4 | The gap drawn closed, or the outline wall erased | not cut off (a closed gap: ground nobody walks to goes anyway, as with no answer) | removed | 0 |
| O5 | The outline moved so the region shrinks | still in it | kept: takes less than was answered | 139 |
| O6 | The outline moved so the region grows | still in it | kept; the editor showed the bigger tint before Save | 474 |
| O7 | The edit cuts off new ground | no point there | nothing; the new ground stays on the map (no answer keeps it, nothing asks) | unchanged |

## Drawing from scratch

No run exists until the first save. The editor holds the drawing in the browser. Save is enabled once the drawing has A, B and X, because the layout contract requires them. Save sends the existing `POST /runs` with `{"layout": …}`. A 422 keeps the drawing in the editor. The run starts as any run from a layout: `read` takes the layout as version 1 (`stage: read`, `note: as read`, no model call, no questions), then `check`, `playtest`, fix rounds if needed, and `scene`. The app then shows `/runs/{id}`. Which page holds the unsaved drawing is for the editor decision (`docs/decisions/editor.md`). This changes ui.md screen 7, which says Draw a map "creates a run with an empty layout": a run can't hold a layout without A, B and X.

## Questions for the user

1. **Saving while the run is running** (rows 5 and 6): refused, as proposed. To edit during fix rounds you answer Stop first (the scene is built from the current map, with no model spend), then edit. The other way: the save cancels the running stage. That needs a per-run cancel, the model call in flight is still paid, and the round's spend is lost.
2. **`outside` answers after an edit.** O6, a point whose ground grew: kept, as proposed, because the editor showed it; the other way, it is removed, the ground comes back on the map and that answer is lost. O2 and O7: a small wall move can undo an "outside" answer, and new cut-off ground stays on the map. Nothing asks again after an edit, so the user sees it only in the editor's tint. Marking ground as outside in the editor would be a follow-up. OK?
3. **Fresh fix rounds after every edit:** up to $0.02 per round and 4 rounds, so at most about $0.08 per edit. A recorded proposer call cost about $0.003, and a round makes at most 2. The run's $0.25 cap is not reset by an edit, so it allows about 3 full passes at the round cap. OK, or should an edit get a fresh run budget?
4. **Drawing from scratch:** no run until the first Save, which goes through `POST /runs {layout}`. Confirm.
