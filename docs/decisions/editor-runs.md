# Editor: what saving an edit does to the run

**Decided (2026-11-28, #337; confirmed by the user 2026-11-29).** What `POST /runs/{id}/layout` (built in #345) does in each run state. Each case row is a test: run state, HTTP answer, what the graph does, the version list after.

## The rule

1. You can save only when the run has a layout and is not running or waiting on a question: `done`, `failed` or `stalled`. Everything else gets 409 and leaves the run as it was.
2. A save adds a layout version (stage `edit`). The run starts again from `check`, and the fix rounds start again at round 1 with fresh proposals.
3. Nothing is deleted: older versions, results, answers, stage rows and events stay.

## Cases

Body: `{"layout": Layout, "base_version": n}`. `base_version` is the version the editor opened. "Has a layout" means the checkpoint's `layout_versions` is not empty, which is true only once `read` has finished. "Busy" means `drivers.busy(id) or runner.is_active(id)`, the test `api/events.py` uses.

| # | Run state (how the code sees it) | HTTP | What the graph does | Versions after |
|---|---|---|---|---|
| 1 | `queued`: a row, no checkpoint values | 409 `conflict`, "nothing to edit yet" | nothing | `[]` |
| 2 | `running` while reading: busy, no versions | 409 | reading goes on | `[]` |
| 3 | `waiting` on a read question (interrupt in `read_question`, no versions) | 409 | the question stays pending with the same `interrupt_id` | `[]` |
| 4 | `failed` or `stalled` before a layout exists (a read that failed, `letters` skipped) | 409 | nothing; the user starts a new run (upload or draw) | `[]` |
| 5 | Busy with a layout: `check`, `playtest`, `propose_fixes`, `apply` or `scene`, also in the moment after `events()` has let go of the run but before its driver task ends | 409, "the run is running" | the stage goes on; nothing is cancelled | unchanged |
| 6 | `waiting` on approval (interrupt in `approve`; refused, [ui.md](../ui.md#decided-2026-11-25-98) decision 5) | 409, "answer the fix-round question first" | the question stays pending with the same `interrupt_id` | unchanged |
| 7 | `done` | 202 + Run (`running`, the new version already in `versions`) | from `check`: `playtest`, then `scene` if the goal is met, else round 1 | `[…, {n+1, stage: "edit"}]` |
| 8 | `failed` with a layout (`error` set, `next` = the failed node) | 202, also for an unchanged layout | the failed node is not retried; `error` is cleared; from `check` | `[…, edit]` |
| 9 | `stalled` with a layout (`next` set, no interrupt) | 202, also for an unchanged layout | the pending node is dropped; from `check` | `[…, edit]` |
| 10 | Two saves with the same `base_version`, sent together | first 202, second 409 before it writes anything | one run from `check` | exactly one new version, n+1 |
| 11 | A save and an answer, sent together, on a run that waits on approval | the answer 202, the save 409 (row 6), whichever arrives first: the save refuses before it claims | the answered round goes on | unchanged by the save |
| 12 | `GET /runs/{id}` right after a 202 save | 200, `status` `running` | | the new version listed |
| 13 | `base_version` is not the newest version (two tabs; a fix was applied after the editor opened) | 409, "the map changed since you opened the editor" | nothing | unchanged |
| 14 | Layout breaks the contract (no X, a point outside `size_m`) | 422 `validation_error` | nothing | unchanged |
| 15 | `done`, and the layout equals the newest version after the `outside` clean-up (below) | 422 `no_change` | nothing (a rerun would pay for fix rounds again for nothing) | unchanged |
| 16 | No such run | 404 `run_not_found` | nothing | n/a |
| 17 | `done` with a scene; after the save the new scene build fails or is cancelled | (the save was 202) | the run ends `failed` or `stalled` | the old scene's files and `GET /runs/{id}/scene` still serve the old version |

The checks run in this order: 404, then the body (415, 413, 422), then the state (409), then `no_change`. No pending interrupt is ever thrown away, because both states that have one (rows 3 and 6) are refused. Saving is also the way to restart a failed or stalled run that has a layout, with or without a change. No route continues one today. Rows 5 and 6 narrow ui.md decision 5: approving or skipping opens no window, because the next round starts at once. Only Stop does, once the scene is built.

## After a save

- **Check, claim, check again (new code in #345):** no claim-then-write exists today. `RunDrivers.start` is the only claim, and it starts `events()` at once, which refuses a `done` run. #345's route first checks the state and `base_version` (`view()` and busy) and refuses at once, so a save never claims a run it would refuse (row 11). Only then does it start a driver job that claims the run (as `start` does: a second call while busy is 409). Inside the claimed task, the job checks the state and `base_version` again, writes the version and the state update, then runs the graph. The route waits for that check-and-write step and returns its outcome: 202 with the new version already in `versions`, 409 for a stale `base_version`, or 422 `no_change`. A refused job ends without running the graph. So a second save is refused before it writes (rows 10 to 12).
- **The write:** `aupdate_state(..., as_node="read")`, then the graph runs with no input. Checked on the real graph (stub stages) from `waiting` and `done`, and on a small graph from `failed`: after the update, `next` is `("check",)`, and a pending interrupt is dropped, so the 409s must come first.
- **New version:** `{version: n+1, stage: "edit", note: "Edited", round: null, option: null, cost: null}`, appended. Version 1 and every `apply` version stay in the list. A later `apply` with `round: 1` belongs to the pass that starts at the nearest `edit` before it.
- **Fix rounds start again at round 1** with fresh proposals. Everything kept per round is kept per pass, where a pass starts at version 1 or at an edit: the stored proposer answers, the ledger tag (its budget), and the retry count. Today these are keyed by run, round and try, so a second round 1 would replay the cards made for the old map, or find its budget spent. Test: a round 1 after an edit sends new proposer calls, and its cards' `before` is the edited layout.
- **Kept in the state:** `approved` (the answer log), `read_answers` and `reader` (`read` never runs again), and the old `check`, `playtest` and `scene` until their stages run again; each carries `layout_version`. Reset: `round` to 1, `fix_round` cleared. `cost_usd` is left alone (it adds up).
- **Scene:** today `build_scene` writes fixed file names into the run's folder, and a failed or cancelled build deletes every theme's files while the state still points to the old scene. #345 builds each scene into a folder of its own per layout version, and the file routes read the folder of the recorded scene, so the old files stay valid until the new scene is recorded (row 17). docs/api.md's "the scene is built once" changes to "once per pass".
- **Events:** the save stores an `edited` event (`{version}`) before the new stages' events; ids carry on. A browser `EventSource` can't set `Last-Event-ID` itself, and today the stream ends at the first `finished` or `error` in the log. So the server changes: a stream read from the start or resumed skips a terminal event that later events follow, and it doesn't end on an old terminal event while the run is busy or a save has just claimed it. Test: after a save, a stream from the start reaches the new `check` and ends only at the new `finished`. docs/api.md's Events table changes in #345.
- **For #346 (Save and re-check):** after a 202 the app opens the stream again (`use-run-events.ts` closes on `finished` and doesn't reconnect). The timeline (`run-stages.ts`) resets `finished`, `stoppedAs` and `error` at an `edited` event and counts `roundsDone` from there, not over all passes. `edited` is added to `EVENT_NAMES` in `frontend/src/lib/api.ts`, or the browser drops it.
- **Run budget:** the run's cap (`RUN_BUDGET_USD`, $0.25) counts every call of the run over all passes and is not reset by an edit. Once it is spent, the next model call is refused and the run ends `failed` with the budget message, as today.

## `outside` points and block-or-room answers

The read stage already applied block-or-room and letter-wall answers to version 1's walls and covers: a "block" is a full cover, a "room" is walls. Nothing else stores them, so no answer can go stale. After an edit they are just shapes the user can change. A newly sealed area is flagged by rule 10. Nothing is asked again, because `read` doesn't run.

`outside` points are part of the layout the editor sends. On save, the server keeps a point only while the cut-off ground it takes (a region a marker walks to, holding the point) lies within what it took on the base version. Every other point is removed, so its ground stays on the map: no ground goes that the user didn't answer about. Measured on the slanted test outline (answered: 221 cells off):

| # | The edit | The point then | On save | Cells off |
|---|---|---|---|---|
| O1 | Nothing near the gap | in the same region | kept | 221 |
| O2 | A wall now covers the point | in a wall cell, in no region | removed; the ground stays on the map | 0 |
| O3 | A spawn moved into that ground | on the markers' ground (never dropped) | removed | 0 |
| O4 | The gap drawn closed, or the outline wall erased | not cut off (a closed gap: ground nobody walks to goes anyway, as with no answer) | removed | 0 |
| O5 | The outline moved so the region shrinks | still in it | kept: takes less than was answered | 139 |
| O6 | The outline moved so the region grows | still in it, but it would take 474 cells | removed; the ground stays on the map | 0 |
| O7 | The edit cuts off new ground | no point there | nothing; the new ground stays on the map (no answer keeps it, nothing asks) | unchanged |

## As built (#345)

How the code reads the points the rules above leave open:

- **What a point takes:** the walked-to ground that goes when that point alone is the map's only `outside` answer (`lost_ground`), on the edited map and on the version the read asked on (the base only says which answers still stand). Kept only when the first is not empty and lies within the second, cell by cell (both grids start top-left with the same cell size, so a changed `size_m` compares too), both with every cover taken out: [below](#every-cover-and-outside-answers-431). Then the kept points together: answers can also take ground that markers reach only through their regions (shared ground, which goes only when every way to it is outside). If all kept points together take any cell that the asked version's points together did not take on it (as shown, and with every cover taken out of both), every point is dropped. That is the simplest rule that keeps "no ground goes that the user didn't answer about"; it can drop an answer that alone was fine, which only costs ground staying on the map.
- **A point that was not on the base version's list** is removed: it was never answered, so it took nothing there. The editor sends the points back unchanged, so this only drops points added or moved by hand.
- **The O-table, measured with this code** on the slanted outline (`tests/test_edit_outside.py`): the cases keep or drop as the table says; the counts differ because the edits behind 139 and 474 are not written down. Moving the slant's left end 1 m left shrinks the region (209 cells, kept); moving it 1 m up grows it (299 cells, dropped).
- **Passes:** the pass number is the count of `edit` versions so far (0 before any edit). Each fix-round answer in `approved` carries its `pass`; the retry count, the kept proposer calls (`fix_calls` gets a `pass` column, older rows are pass 0) and the ledger tag ("fix round 1 after edit 1") are per pass. Pass 0 keeps its old tags and keys, so recordings stay valid.
- **When a save has happened:** once the checkpoint holds the new version. A refusal or a failed checkpoint write leaves nothing written (409, or a 500 with the run as it was). After it, the route answers 202 with the version; the row update and the `edited` event are tried again on a SQLite error (a locked file), a shutdown cancel waits for them, and the graph runs. A cancel that lands after the checkpoint write leaves the run `stalled` at `check` with its `edited` event, so a save with the new `base_version` restarts it.
- **Holding the stream:** "busy" is the same test the route uses (`drivers.busy or runner.is_active`). The newest `finished` or `error` is held while it is true and sent once the driver task ends (its end wakes the readers), so a normal run's stream still ends on its own `finished`, a moment after the driver lets go.

## Approved fences and `outside` answers (#413)

**Decided while the user was away (delegated, 2026-11-30); for the user to re-check.** An approved fence (#260) shuts the ground behind its gap, so on the fenced map the gap's `outside` answer takes no walked ground. The edit check used to drop it on any save, and once the fence was taken out the ground behind joined the map with no barrier and no question.

**The rule.** Widened to every cover in [#431](#every-cover-and-outside-answers-431), which also moved the per-answer check on the map as it is to the answers together; this is #413's fence-only form. An approved fence never changes what an `outside` answer names. The save first checks each point as before, on the maps as they are (O-table). If that drops it and either map has approved fences (`fence: true`), it checks again with them: kept when, with the fences taken out of both maps, it takes some ground and that lies within what it took on the base without fences, and on the edited map as it is it takes nothing beyond what it took on the base with or without fences. The points together are checked the same way. So taking a fence out, or moving or reshaping it off the gap, keeps the answer while it still names that ground, and the ground behind stays off the map behind the gap's barrier. A fence dragged outward into that ground keeps the answer too, but the map area reads a cover there as drawn in and brings the ground back, as on main (F3b). Where the answer no longer names its ground (the edit also grew the region), it goes as in O6, and nothing asks again: an edit never asks a question (confirmed decision 2 below).

Measured on the slanted test outline, 3.2 m gap called outside, then its fence approved (3261 cells off the map, the gap's barrier standing); `tests/test_edit_outside.py`, and the whole run in `tests/test_pipeline_routing.py`:

| # | The edit (on the fenced map) | The answer | Cells off, barrier at the gap | Main before |
|---|---|---|---|---|
| F1 | The fence taken out | kept | 3261, yes (as before the fence) | dropped: 3040, no barrier |
| F2 | X moved, the fence kept; a later save takes the fence out | kept both times | 3261, yes | dropped at the first save; 3040 after the second |
| F3 | The fence dragged off the gap, into the map | kept | 3261, yes | dropped |
| F3b | The fence dragged outward into the ground behind, by (−0.5, 0.5) up to (−2, 2), (−1, 3) or (0, 3) m | kept | 3040, no: the cover there brings the ground back; by (−4, 4) m: 3261, yes | dropped: 3040, no |
| F4 | The fence cut to half its length, so the gap is open again | kept | 3261, yes | dropped |
| F5 | A border fence (#414) taken out, the gap's fence kept; the gap's taken out, the border's kept; then both | kept | 3261, yes: the map as it was before any fence | dropped |
| F6 | The user's own low cover across the gap (no flag), drawn in one save, taken out in the next | kept both times (since #431) | 3261, yes | dropped at the first save; 3040, no |
| F7 | No fence; the answer took ground and still does | kept (O1) | 3261, yes | the same |
| F8 | Two fences on the gap: one taken out; then both | kept | 3261, yes | dropped |
| F9 | The fence taken out and the slant moved: the region grows (299 cells) / shrinks (209) | dropped (O6) / kept (O5) | 3040, no / 3249, yes | dropped both |
| F10 | `THREE_QUESTIONS`, three answers, two gaps into one area, one of them fenced (each answer behind them takes 486 cells with the fence, 396 and 57 without): saved unchanged, X moved, then the fence taken out | all 3 kept | 11540 off each time | the same |

Where the ground joins the map (3040), it reaches the map's box, so the border's barrier (#414) stands on that open edge instead of at the gap. F5 is measured on the outline without its top wall (an open edge to fence); F7 is O1's test. A save with nothing changed on a fenced map is `no_change` (row 15), as tested on F2 and F10; on main the slanted map's save dropped the answer, which made it a change.

Left open for the user: F3b, a fence dragged into the ground behind it brings that ground back (as on main); and F9's grown region, which joins the map unasked (O6). Asking again would need a question after an edit, which the run doesn't have. F6 is settled by [#431](#every-cover-and-outside-answers-431).

## Every cover and `outside` answers (#431)

**Draft, built with the recommended options while the user confirms it (2026-12-01).** #413 kept an answer across an approved fence; a cover the user drew across the gap still dropped it, so taking that cover out joined the ground behind to the map with no barrier and no question (F6).

**The rule.** An `outside` answer names exactly the ground its question showed: version 1, the map as read, with its covers standing. Every later save is measured against that map (the asked map), not against the version before it; no cover drawn, moved or taken out later changes what the answer names, the user's own or a fence.

- **Each answer** still on the newest version's list is kept when, with every cover taken out of the edited and the asked map, it takes some ground and that lies within what it took on the asked map without covers (the O-table check, on the walls alone). With no covers on either map this is the O-table check itself. A dropped answer never comes back.
- **All answers together** take nothing the answers together did not take on the asked map: on the maps as they are, and with every cover taken out of both. If they do, every answer goes, as before. (The check on the map as it is is made here, not per answer: with one of two gaps shut, each answer alone takes the ground behind both, which the answers together already took.)

**The guarantee, from the read on:** no ground goes off the map that the question didn't show. What goes on any save is what the kept answers together take on the map as it is, and that is checked against what they took on the asked map, with its covers standing (C12). The check without covers makes the outcome the same whether or not a cover hides a wall edit: an edit that joins new ground to the answered region drops the answer at that save, as it would with no cover (C11), instead of a later save that takes the cover out. This also closes that hole for approved fences, which #413 compared without fences only when the check as it is failed.

The check without covers compares with the asked map *without* covers, not with what the question showed: on a map read with a cover sealing ground behind the answered region (C12), the asked map without covers takes that ground too, so comparing it with what the question showed would drop the answer on every save, even one that changes nothing. The check as it is already keeps that ground on the map.

The choices built:

1. **Every cover counts**, full height too: the map area never reads a cover as part of the outline.
2. **A cover drawn inside the answered ground** puts that ground on the map while it stands (the map area reads it as drawn in, [map-area.md](map-area.md)); taking it out puts the ground off the map again, without asking. The answer stands until the walls change.
3. **Ground that grows** (O6, a gap redrawn or reopened, F9) still drops the answer and the ground joins the map, as confirmed decision 2. Asking again after a save would be its own issue.

Measured on the slanted outline (3.2 m gap answered outside: 3261 cells off with the gap's barrier; 3040 means the ground behind joined the map with no barrier) and on `THREE_QUESTIONS`; `tests/test_edit_outside.py`. "Cover" is the user's own low cover where #413's fence goes. One save per arrow.

| # | The edit | Main before | After |
|---|---|---|---|
| C1 | **F6:** cover across the gap → taken out; also with saves moving X and cutting the cover to half in between | dropped at the first save; 3040, no barrier | kept every save; 3261, barrier |
| C2 | A fence (F1–F10) | kept | the same |
| C3 | Cover moved 0.5 m along the gap or inward, still across → taken out | dropped; 3040 | kept; 3261 |
| C4 | Cover moved 0.5 m past the gap's end or outward → taken out | dropped; 3040 | kept; 3040 while it pokes into the ground behind (drawn in, as F3b), 3261 once out |
| C5 | Full-height cover across → taken out | dropped; 3040 | kept; 3261 |
| C6 | `THREE_QUESTIONS` (3 answers, two gaps into one area): cover across one gap → taken out | 1 of 3 kept at the first save; 11054 off | 3 of 3 kept; 11540 both times |
| C7 | A crate drawn in the answered ground → taken out | dropped; 3040, and it stays on after | kept; 3040 while it stands, 3261 once out, no question (choice 2) |
| C8 | Gap drawn closed with a wall (O4) → the wall taken out; or a wall end at the gap moved 0.5 m | dropped; the ground joins the map | the same (choice 3) |
| C9 | **F9:** cover across → taken out with the slant moved: grows (299) / shrinks (209) | dropped both; 3040 | grows: dropped, 3040 (choice 3); shrinks: kept, 3249 |
| C10 | Answer "part of the map": cover across → taken out (*given, not measured*) | nothing stored | the same |
| C11 | Room S above the slant, with a door into the answered ground and one into the map: a crate (or an approved fence) in the first door → a wall shuts the second, so S is reached only through the answered ground → the crate taken out | own crate: kept, then dropped at the third save, 3040; fence: kept every save, S (108 cells, never asked about) goes off the map: 3369 off | dropped at the second save, as without the crate; S stays on the map: 3040 |
| C12 | Read with S's door to the map walled and a crate in its door to the answered ground (the question shows 221 cells, S sealed): saved unchanged, X moved, then the crate taken out | kept, kept, then dropped: 3040, S on the map | the same |
| C13 | S's door to the map plugged with a crate, so S is reached only through the answered ground | dropped: 3040 | the same |

A cover drawn and undone before Save never reaches the server: the editor sends only the final map.

Fix rounds keep the same guarantee since #455: a fix that would make a save drop an answer is refused, measured against the same map as read ([fix rounds](fix-rounds.md#outside-answers-stay-as-asked-455)).

## An editor open while a fix round is answered (#421)

**Decided while the user was away (delegated, 2026-12-01); for the user to re-check.** The editor's Save used to turn on again at the first event after an answer, while the run was still running, so a save got 409 ("the run is running", then "the map changed since you opened the editor" once the fix was applied), and the edits could never be saved.

**The rule.** The editor follows the server's rule 1 above, and never changes the map on its own:

1. Save (and Ctrl+S) is off while the run is running, with "Save once the run has finished or stopped" beside it; while a question waits, the question's line shows instead (#390). Save comes on once the run is `done`, `failed` or `stalled`.
2. When the run has a newer layout version than the one the editor opened on (an applied fix), Save is off for good in that editor, with "The map changed since you opened the editor" beside it, and a plain message above it: the fix was applied, these edits can't be saved on it, they stay on screen, and Cancel then Edit map opens the new map. Nothing is re-applied onto the fixed map: the user redraws what they still want there.

| # | With the editor open | While the run goes on | Once the run has finished | Saved on |
|---|---|---|---|---|
| E1 | Approve, no edits | Save off (nothing to save anyway) | the message shows; Save off; Cancel closes at once, Edit map opens version n+1 | n+1, after Edit map again |
| E2 | Approve, with edits | Save off | the message shows, the edits stay on screen, Save and Ctrl+S off; Cancel asks to discard, then Edit map opens version n+1 | n+1, the edits redrawn by hand |
| E3 | Skip, with edits | Save off | no new version: Save comes on | n, the edits as drawn |
| E4 | Approve, but the fix is not applied (no new version) | Save off, also while it asks again | the editor is not stale: Save comes on once the run is `done`, `failed` or `stalled` (a crashed run's stream ends on a `stalled` `finished`) | n |

Stop during the fix rounds builds the scene and ends the run, so Save comes on then; a fix applied before the stop still makes the editor stale (E2). Tested at the page level in `frontend/src/components/run-view.events.test.tsx` (Skip and Approve, through the real event flow).

## Drawing from scratch

ui.md decision 8 (confirmed): a drawn map skips Read and starts at the rule checks.

- **Page:** `/draw` hosts the editor with no run; the drawing lives in the browser. Save is enabled once it has A, B and X (the layout contract). Save sends `POST /runs` with `{"layout": …}`, then the app goes to `/runs/[id]`. A 422 keeps the drawing.
- **Built (#347):** a layout run used to go through `read`, with its stage events and version 1 as `stage: read`, `note: as read`. Now `POST /runs {layout}` puts version 1 (`stage: "drawn"`, `note: "Drawn"`, the version's `round` null like every non-`apply` version) and the state's `round` 1 in the graph input, and the graph's start goes straight to `check` when versions are given. No `read` events and no `read` stage row. The timeline shows Read as skipped when `check` has started and `read` never did, which is the same case as version 1 being `drawn` (the timeline reads events only). The size caps are the layout model's, so they apply as before. A Save on `/draw` has no run to lock and sends no `base_version`.
- **ui.md edits (#347):** the route table gets `/draw`; screen 7's "creates a run with an empty layout" becomes "opens the editor on `/draw`; the first Save creates the run"; "Two routes only" becomes three. In docs/api.md, "the first is what was read" (Run `versions`) and "a run from a layout reads once" (questions while reading) stop being true.

## Confirmed by the user (2026-11-29)

1. **Saving while the run is running** (rows 5 and 6) is refused. To edit during fix rounds, press Stop first (the scene is built from the current map, with no model spend), then edit. Cancelling the running stage was not chosen: it needs a per-run cancel and loses spend already paid.
2. **`outside` answers after an edit** (O2, O6, O7): an edit that moves the answered ground drops that answer, and new cut-off ground stays on the map. Nothing asks again after an edit.
3. **Spend after an edit:** fix rounds start fresh, each try has its own $0.02 budget, and the run's $0.25 cap is shared by all passes and not reset by an edit (about 80 proposer calls).
4. **Drawing from scratch:** a `/draw` page with no run until the first Save, which goes through `POST /runs {layout}` and skips Read.
