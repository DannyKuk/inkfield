# API contract

What the app can call. Code: `backend/app/api/`; the typed client is `frontend/src/lib/api.ts`. Why it is built this way: [decisions/api.md](decisions/api.md). The generated OpenAPI is at `/openapi.json` when the server runs; the event stream is not in it, so it is written out here. A test (`backend/tests/test_api_docs.py`) fails when this page and the code drift apart.

JSON in and out, metres in layouts ([layout contract](design.md), schema in [layout.schema.json](layout.schema.json); the caps on walls, covers and cover points are checked in code only, see the contract). One server worker, no auth.

## Endpoints

| Method and path | Body | Answer |
|---|---|---|
| `POST /runs` | `multipart/form-data` with a file in `image`, or `application/json` `{"layout": Layout}` (a drawn map: no reading, the run starts at `check`; the size caps apply, 422 `validation_error`, 413 over 1 MB) | 202 + Run |
| `GET /runs/{id}` | none | 200 + Run |
| `POST /runs/{id}/answer` | `{"interrupt_id": string, "answer": string}`, `Content-Type: application/json` (else 415 `unsupported_media_type`), at most 16 kB (else 413 `too_large`; room for the longest letters answer with its quotes escaped) | 202 + Run |
| `POST /runs/{id}/layout` | `{"layout": Layout, "base_version": number}`, `application/json` (else 415), up to 1 MB | 202 + Run, or 409 `conflict`, 422 `no_change` ([saving an edit](#saving-an-edit-post-runsidlayout)) |
| `GET /runs/{id}/layout/{version}` | none | 200 + Layout of that map version (1 is what Read found), or 404 `not_found` (unknown version), 404 `run_not_found`, 422 `validation_error` (version is not a number) |
| `GET /runs/{id}/sketch.png` | none | 200, `image/png`, or 404 `not_ready`, `not_found` |
| `GET /runs/{id}/left-out` | none | 200 + `{left_out: [...]}` ([left-out ink](#left-out-ink-get-runsidleft-out)); empty for a run with none |
| `GET /runs/{id}/check` | none | 200 + Check, or 404 `not_ready` |
| `POST /check` | `application/json` `{"layout": Layout}` (else 415 `unsupported_media_type`), up to 1 MB | 200 + Check without `layout_version`; nothing is saved. At most 2 checks run at once and 4 wait; more get 503 `busy` (try again shortly) |
| `GET /runs/{id}/playtest` | none | 200 + Playtest, or 404 `not_ready` |
| `GET /runs/{id}/rounds` | none | 200 + Rounds, or 404 `not_ready` ([watching a round](#watching-a-round-get-runsidrounds)) |
| `GET /runs/{id}/rounds/{round}/frames` | none | 200 + Frames, or 404 `not_ready`, `not_found` |
| `GET /runs/{id}/scene` | none | 200 + Scene, or 404 `not_ready` |
| `GET /runs/{id}/scene/{theme}.glb` | none | 200, `model/gltf-binary`, or 404 `not_ready`, `not_found` |
| `GET /runs/{id}/scene/{theme}.png` | none | 200, `image/png`, or 404 `not_ready`, `not_found` |
| `GET /runs/{id}/events` | none; header `Last-Event-ID` optional | 200, `text/event-stream` |
| `GET /usage` | none; query `latest` (rows of the latest calls, default 50, up to 200) | 200 + Usage ([spend](decisions/usage.md)), or 404 `not_found` unless `USAGE_DASHBOARD=on` |
| `GET /demo` | none | 200 `{"runs": [{"id", "title", "note"}]}`: the saved runs of a demo ([demo mode](#demo-mode)), or 404 `not_found` unless `DEMO=on` |
| `GET /health` | none | 200 `{"status": "ok"}` |

Starting from an image takes png, jpg or heic up to 15 MB; a layout body up to 1 MB. The server strips photo metadata before anything reads it.

### Run

| Field | Type | Meaning |
|---|---|---|
| `id` | string | Run id (use it in URLs) |
| `created`, `updated` | string | ISO 8601 time |
| `status` | `queued`, `running`, `waiting`, `done`, `stalled`, `failed` | `waiting` = paused on `question`; `stalled` = a crash stopped it |
| `stage` | string or null | Last finished stage: `read`, `check`, `playtest`, `propose_fixes`, `approve`, `apply`, `ask_suggestions`, `openings`, `approve_fence`, `apply_fence`, `scene`; while waiting, the stage that asks: `read_question` (reading a sketch), `approve`, `ask_suggestions` or `approve_fence` |
| `cost_usd` | number | Model spend so far: every call on the run's ledger, also those of a stage that failed |
| `error` | string or null | Set when `status` is `failed` |
| `question` | Question or null | Set while `status` is `waiting` |
| `layout` | Layout or null | Newest layout version |
| `versions` | list of objects with `version`, `stage`, `note`, `round`, `option`, `cost`, `tested` | One per layout change; the first is what was read, or for a run started from a layout, the drawn map. `stage` is `read`, `drawn` (a run started from a layout: `note` "Drawn"), `apply`, `apply_fence` (a low fence from the Openings step: `option` and `cost` set, `round` null, `note` the card's label) or `edit` (saved from the editor, `note` "Edited"). A version made by `apply` names its fix `round`, the approved `option` id and its change `cost` (`note` is the option's label), and `tested`: the card's win shares from its re-test (`normal`, `swapped`, `spawn_a_win_rate`; also on `apply_fence`), so the Bots panel can say its fresh playtest differs; the others have them null. An `apply` belongs to the pass that starts at the nearest `edit` before it (or at version 1) |
| `stages` | list of Stage | Every stage run so far, oldest first |
| `fix_rounds` | `stub`, `luna`, or null | What the run started with: `stub` fix cards come from a fixture, the rules never run on them and their numbers are made up (the app marks them in red); `luna` is the real agent. A run from before this was kept is worked out from stored data: `luna` if a fix model call is on its ledger, `stub` if it asked a fix round without one, else null (the app shows nothing) |
| `model_mode` | `live`, `record`, `replay`, `record_missing`, or null | `replay` answers from recorded model answers, not a live model (the app notes it); null for a run from before this was kept |

### Stage

One entry each time a stage ran (`read` and the stages that ask run more than once).

| Field | Type | Meaning |
|---|---|---|
| `stage` | string | The stage, as in `stage` of the Run |
| `round` | number or null | The fix round it ran in; null while reading the sketch |
| `layout_version` | number or null | The newest layout version when it ended (`versions[].version`); null while reading has no layout yet |
| `started` | string | ISO 8601 time, UTC, in milliseconds |
| `seconds` | number | How long it ran; for a stage that asks, until it asked |
| `cost_usd` | number | Model spend while it ran |
| `outcome` | `done`, `asked`, `failed`, `cancelled` | `asked`: it paused on a question and runs again after the answer; `cancelled`: the server stopped it (shutdown), it runs again when the run is continued |

### Question

`{interrupt_id, round, question, options, skip}`, plus `kind` on the questions asked while reading a sketch and on the fix-round question. `options` is a list of `{id, label, ...}` (extra fields depend on the question; those of a fix round are [below](#fix-round-question)). `skip` is the id that means "none of these". The `answer` is an option `id` or `skip` (a fix round also takes `stop` and `retry`), except for `letters` and `letter_wall` (below). The `letters` question also carries `size_m` and `walls` at the top level, the `writing` question `image`.

While reading an uploaded sketch the run can ask first: `round` is 0, the run's `stage` is `read_question`, one question at a time. Nothing is read into a layout (`versions` stays empty) until every one is answered. Reading an upload sends `read` progress 0 then 1, and `read` can start again several times (after each Jev call and each answer). A run started from a layout does not read: it has no `read` events or stage rows, version 1 is the layout as sent (`stage` `drawn`), and the first stage is `check`.

| `kind` | When | Extra option fields | `answer` |
|---|---|---|---|
| `writing` | a line of writing lies on the drawing (one question per line, asked first while reading, before Jev sees any mark) | ids `note` and `map`, no extra fields; the question carries `image` at the top level (a JPEG data URL of the sketch round the line, with the line boxed and a thin blue box round each part `note` would take out; missing when the sketch is not at hand) | `note`, `map` or `skip` |
| `letters` | Jev did not find exactly one A, one B and one X | on the question itself: `size_m` (`[width, height]` in metres) and `walls` (the reading's walls, `[[x, y], [x, y]]` in metres, rounded to the centimetre), so a mark can be shown on the map. One option per small mark: `id` (`c0`, `c1`, ...), `image` (data URL, a grey PNG at most 96 px), `context_image` (a small JPEG data URL of the sketch round the mark, two mark-sizes wide on every side, with the mark boxed; missing when the sketch is not at hand), `read` (`A`, `B`, `X`, `other` or null: what Jev read), `position` (`[x, y]` in metres), `radius` (metres), `lost` (true: this mark is too small to keep as a shape, so it is left out unless it is a letter) | a JSON object as a string, option id to `A`, `B`, `X` or `other`, e.g. `"{\"c0\": \"A\", \"c1\": \"other\", \"c2\": \"B\", \"c3\": \"X\"}"`; every option id once, exactly one A, one B and one X, else 422 `invalid_answer` |
| `letter_wall` | once per sheet, right after the letters are known (from Jev or the user); no model call | one option per letter, A, B then X: `id` (`c0`, ...), `label` and `read` (the letter), `image`, `position`, `radius` (as for `letters`), `context_image` (as for `letters`), `skip_keeps` (true: skip keeps this mark's wall) | a JSON object as a string, option id to `letter` (just the letter: everything in the mark goes) or `keep` (a wall was drawn there: everything the mark was read as stays), e.g. `"{\"c3\": \"keep\", \"c0\": \"letter\", \"c5\": \"letter\"}"`; every option id once, else 422 `invalid_answer` |
| `block_or_room` | a large closed-in area nobody can reach (one question per area) | ids `block` and `room`; both carry the same `area` (`{polygon: [[x, y], ...] in metres, area_m2}`), `suggestion` (`block`, `room` or null: Jev's lean, only a default) and `probability` (Jev's for that option, or null) | `block`, `room` or `skip` |
| `outside` | ground a marker walks to (10 m² or more) is cut off behind a gap of 4 m or less in the outline, after the block-or-room answers (one question per region, biggest first) | ids `outside` and `map`; both carry the same `area` (`{polygon: [[x, y], ...], area_m2, gaps: [[[x, y], [x, y]], ...], point: [x, y], walls: [[[x, y], [x, y]], ...]}` in metres; `area_m2` is the ground markers walk to, `gaps` the lines taken as the outline, to draw dashed, `walls` the drawn walls within 10 m, for context) | `outside`, `map` or `skip` |
| `outside_clash` | after the `outside` answers, when two or more "outside" answers cut off a region answered `map` or skipped (one question per clash, until none is left) | id `outside` carries the cut-off region's `area`, as on `outside`, plus `others` (`[{polygon, area_m2, label}]`, the clashing regions; `label` is the size as the buttons name it); ids `map:<i>` (or `map:<i>,<j>,...`: the fewest that together keep it, when no one alone does) give the `outside` question `i` the answer `map`; `note` says which answers clash | `outside`, `map:<i>` or `skip` |

`skip` on `letters` ends the run as `failed` (a map needs A, B and X); a sketch with fewer than three small marks fails without asking. On `letter_wall` the marker goes at the mark's centre either way; `skip` keeps the wall only under a mark at least 1.3 times the size of the bigger other letter (`skip_keeps`) and treats the rest as letters. Reading a sketch has a time limit (60 s each time `read` runs); past it the run fails with the reason in `error`. On `writing`, `note` sets the line aside (never read as walls, covers or letters); `map` and `skip` read it as drawn. On `block_or_room`, `skip` leaves the area as drawn. On `outside`, `outside` adds the area's `point` to the layout's `outside` list (that ground is off the map for the rules and bots); `map` and `skip` keep the ground ([decision](decisions/map-area.md)). On `outside_clash`, `outside` changes the cut-off region's answer to `outside`, `map:<i>` changes question `i`'s; `skip` keeps the answers, so the region goes, and the next clash is asked about. What each answer does to the layout: [decision](decisions/sketch-reading.md).

### Fix-round question

At the end of each fix round the run waits on a question with `kind` `fix_round` (the run's `stage` is `approve`). Rounds: 1 spawns, 2 objective, 3 obstacles, 4 structure; each kind of change runs once, cheapest first ([rules](decisions/fix-rounds.md)). Nothing changes until the user answers. Besides `interrupt_id`, `round` (1 to 4; 5 and 6 are the [extra rounds](#extra-round-question)), `question` and `skip`:

| Field | Type | Meaning |
|---|---|---|
| `rounds` | number | How many normal rounds there are (4), for "round 2 of 4"; a `round` above it is an extra round |
| `round_kind` | `spawns`, `objective`, `obstacles`, `structure`, `suggestions` | The kind of change this round may make; `suggestions`: an extra round, cover and walls together, aimed at rule 8 (`failing` is `[8]`) |
| `escalation` | string | One short line for the Alert above the cards, always set: which rules fail ("rules 3 and 12 still fail"), what was tried ("Moving spawns wasn't enough", or "The map misses the goal" before round 1) and what this round may change and cost |
| `escalation_details` | string | The same line with the numbers behind each failing rule, shown on demand; empty on a question asked before it was added or on Openings |
| `failing` | list of numbers | Ids of the rules that still fail before this round, for "Rules 2 and 5 still fail" and the tooltips; 12 is the bots' fairness goal |
| `problem` | `no_safe_change`, `failed` or null | Null: the round has 1 to 3 `options`. Otherwise it has none; the `question` text says which |
| `options` | list of Option | The cards, best first |
| `lanes` | list | The lines the cards draw on their Now map: `{rule, kind, points, options}` per line of a failing rule 2, 5, 8 or 11 that a card clears; `kind` `sight` (a straight line, two points) or `walk` (a walk to X, its corners), `points` in metres, `options` the ids of the cards whose `after` passes the rule, for rule 5 where that line's spawn no longer sees X ([decision](decisions/fix-card-lines.md)); empty when no card clears one |
| `today` | object or null | The bots' numbers on the map as it is: `normal` and `swapped` (as on an Option), the pooled `spawn_a_win_rate` and `kills_near_x`; null on a question asked before it was added |
| `tried`, `tried_more` | list, integer | The agent's ideas that made no card, so the screen can say why a round found nothing: up to 8 objects in the order tried, one for each idea (a change asked again is listed once, and one that became a card is not listed), each `idea` (the change in plain words, as a card names it), `code` (a short reason code for tests and logs, e.g. `keep_out`, `breaks_rule`, `no_better`; the screen shows `reason`) and `reason` (a plain sentence made by code, e.g. "Refused: the changed cover right of X would sit 3.1 m from X, under the 4 m minimum."); `tried_more` counts the ideas past the 8. Both empty on a question from before they existed, and on a round whose first card came from code's own gap fillers |
| `stop` | string | The answer id that ends the fix rounds (`stop`) |
| `retry` | string or null | The answer id that runs the round again (`retry`); set only when `problem` is `failed` |

Option (a card; every change is of the round's kind, [actions](decisions/fix-rounds.md#actions)):

| Field | Type | Meaning |
|---|---|---|
| `id`, `label` | string | The answer id and a one-line name, e.g. "Move spawn B 4 m up" |
| `cost` | number | Change cost: the sum of its actions' costs |
| `actions` | list of objects | 1 to 3 changes, `{action, ...}` with that action's parameters in metres (`move_spawn`: `spawn` `a` or `b`, `to`), to outline what moved |
| `before`, `after` | Layout | The map as it is now and as it would be if approved |
| `normal`, `swapped` | object | Team A's win share with the spawns as laid out and with the sides swapped, from the re-test: `a_win_rate` (0 to 1, null if no round was decided) and `a_win_ci95` (`[low, high]` or null) and `borderline` (the range holds 45% or 55%), as in [Playtest](#playtest-get-runsidplaytest) |
| `spawn_a_win_rate` | number or null | Spawn A's side's win share over both arrangements from the re-test, pooled as the playtest's; the card's "now → after" uses it with `today.spawn_a_win_rate`. Absent in older runs |
| `kills_near_x` | number or null | Share of kills near X (0 to 1) |
| `capped` | boolean | The bots stopped at their time budget because the rounds ran long, so the re-test played fewer rounds |
| `rounds_played` | number or null | Bot rounds per arrangement the re-test played; a capped option has fewer than asked |
| `fixes` | list of numbers | Ids of the rules that fail now and hold after the change |
| `breaks` | list of numbers | Ids of the rules that pass now and fail after the change, must and suggestions; absent in older runs |
| `borderline` | boolean | The re-test is fair or unfair, but another playtest could say the opposite (see [fix rounds](decisions/fix-rounds.md#a-share-near-the-fair-line-says-borderline-587)); a label, it changes no decision. Older questions lack it |
| `spawn_a_likely` | `[low, high]` or null | The likely range of `spawn_a_win_rate` over the map's 16 versions, X and the spawns nudged up to 0.5 m ([fix rounds](decisions/fix-rounds.md#x-and-the-spawns-spread-05-m-a-play-on-the-edge-says-borderline-647)); one that holds 45% or 55% makes a 4000-round re-test `borderline`. Null on a map that plays as drawn; older questions lack it |
| `reason` | string | One plain sentence on why this change helps |

### Extra-round question

When the goal is met but rule 8 (No extreme sightlines) still fails, the run asks before the Openings step, with `kind` `suggestions` (the run's `stage` is `ask_suggestions`; [rule](decisions/suggestion-round.md)). At most twice a pass, and not again after a `skip`. Code writes every word; no model is called. Besides `interrupt_id`, `question` ("Try another fix round?") and `skip`:

| Field | Type | Meaning |
|---|---|---|
| `round` | number | The extra round a Yes runs: 5, then 6 |
| `extra`, `extras` | numbers | That extra round's number (1 or 2) and the most a pass gets (2) |
| `body` | string | The line above the list ("All must rules are fixed and the bots say fair, but a suggested rule is still open:") |
| `open` | list | One `{rule, name, text, aimed}` per failing suggestion, rule 8 first and once per failing check; `text` the first sentence of its explanation, `aimed` false for a rule the round doesn't aim at |
| `hint` | string | Time, cost and the warning that the round may find nothing; the second ask adds "This is the last extra round." |
| `options` | list | One: `{id: "try", label: "Try another round"}` |
| `failing` | list | Empty: the goal is met |

`problem`, `stop` and `retry` are null. Answer `try` (the extra round runs and asks a `fix_round` question with `round` 5 or 6 and `round_kind` `suggestions`; with no card its `question` says no change fixed rule 8, and `skip` goes on) or `skip` (Openings and the scene, as without the question).

### Openings question

After the fix rounds (the goal met, or round 4 done; not after `stop`) and any extra-round question, the run waits on a question with `kind` `openings` (the run's `stage` is `approve_fence`) when the outline has an open gap: a closing the map area closes, with ground called outside behind it. Each card is a low fence across one gap, widest first, at most 3: the same fields as a fix-round Option, with `actions` `[{"action": "add_fence", "a", "b"}]` (the closing) and `id` `fence_1`, `fence_2`, ... With two or more fences, a first card `fence_all` ("Fence all openings") has every fence, one action each (it may have more than 3), cost 3 per fence; answering it adds them all in one version, the rules and bots run again and the scene is built. `escalation` says in one line why a gap has no card (empty when each has one); `failing`, `lanes` and `today` as above; `problem`, `stop` and `retry` are null. Answer a card's `id` (the fence is added, the rules and bots run again, and the step comes back for the gaps left) or `skip` (the openings stay open, the scene is built). With no card the step asks nothing ([decision](decisions/fix-rounds.md#a-low-fence-across-an-opening-260)).

| `answer` | When | What happens |
|---|---|---|
| an option `id` | `problem` is null | The layout becomes the option's `after` (a new version, stage `apply`); the checks and the playtest run again, and the next round asks if the goal is still missed |
| `skip` | always | No change; the next round starts. After round 4 the scene is built |
| `stop` | always | No more rounds: the scene is built from the map as it is now |
| `retry` | `problem` is `failed` | The same round runs again from its ideas (new `propose_fixes` events), with no round used up, and asks a new question |

Any other answer is 422 `invalid_answer`.

The two states with no cards are questions too, not errors: the run stays `waiting` and the layout is untouched (an `error` event ends the run, and is not used for them).

| `problem` | Meaning | Buttons |
|---|---|---|
| `no_safe_change` | Nothing in this round improves the map without breaking a rule ("No safe change found in this round") | Skip |
| `failed` | The round could not finish ("This round couldn't finish"), e.g. a model call failed | Try again (`retry`), Skip |

Stub runs (`FIX_ROUNDS=stub`) send round 3 as a `failed` sample: `question` reads "Sample: this stub round fails on purpose" and `sample` holds a plain line saying no model call failed; Try again gives the cards. Real rounds send `sample: null` and the texts above.

**Progress.** While the round works, `propose_fixes` sends `progress` events with these fields besides `stage` and `progress` (0 to 1 over the whole round, rising). A field that does not fit the phase is null.

| Field | Type | Meaning |
|---|---|---|
| `round`, `rounds`, `round_kind` | | As in the question, for "Fix round 2 of 4: Objective" |
| `phase` | `ideas`, `testing`, `retest` | The agent proposes changes; the bots play each option; the best options are played again on fresh seeds with the sides swapped |
| `option`, `options` | number or null | While `testing` or `retest`, `options` is how many options are played. `option` is the one being played ("option 2 of 3", finished + 1) only when the options go one after another; it is null when they play side by side (the usual case: "3 options"), because no single option is in play |
| `bot_rounds_done`, `bot_rounds_total` | number or null | Bot rounds done and planned in this phase (`testing` or `retest`), all options together |
| `line` | text or null | A new plain-words line of what the agent is doing, built by code from its tool calls, ideas and the bots' counts (e.g. "Checking: shrink the cover in the top left to 60%", "Bots playing 3 options · 2,000 of 6,000 rounds"); null when the event has no new line. The client keeps the newest few. Older stored events have no `line` key |

**Stop.** While the round works there is no call to stop it: the app keeps the click and answers the next fix-round question with `stop`. The round still runs to its end first (its model calls and bots, up to a couple of minutes) and its model spend still happens.

## Saving an edit (`POST /runs/{id}/layout`)

The editor's Save. Body `{"layout": Layout, "base_version": n}`, where `base_version` is the version the editor opened. The run must have a layout and be `done`, `failed` or `stalled`; the save adds a version (`stage` `edit`) and the run starts again from `check`: a new pass, whose fix rounds start at round 1 with fresh proposals and a fresh budget per round (the run's own cap is shared by every pass). The answer is 202 with the Run already `running` and the new version in `versions`. Nothing is deleted: older versions, results, answers, stage rows and events stay. Saving also restarts a `failed` or `stalled` run, with or without a change. Rules and every case: [decision](decisions/editor-runs.md).

| Answer | When |
|---|---|
| 404 `run_not_found` | No such run (checked first) |
| 415, 413, 422 `validation_error` | Not JSON, over 1 MB, or a layout that breaks the contract (checked next) |
| 409 `conflict` | Nothing to edit yet (no layout: queued, reading, a read question, a read that failed); the run is running; it waits on a fix-round question (answer it first); `base_version` is not the newest version (the map changed since the editor opened it); another save got there first |
| 422 `no_change` | The run is `done` and the layout equals the newest version (after the clean-up below): a rerun would pay for fix rounds for nothing |

`outside` points in the layout are cleaned up on save: a point stays only if it was on the newest version's list and the walked-to ground it cuts off now lies within what it cut off there. Any other point is dropped, so its ground stays on the map; nothing is asked again.

## Results

The layout is in the Run (`layout`, newest version). Rule results, bot numbers and the scene have their own calls, each a 404 `not_ready` until its stage has produced it (a stage's result stays after the run moves on). `check`, `playtest` and `scene` carry `layout_version`, the layout version they were computed on. After a fix is applied the run's `layout` is the new version while `check` and `playtest` still describe the old one until their stage runs again (and `check` is ahead of `playtest` for a moment). Draw rule markers and kill zones only when `layout_version` equals the newest `versions[].version` of the run.

### Sketch picture (`GET /runs/{id}/sketch.png`)

The picture the reader read, for the editor to draw under the map: a PNG of the pixels only (no photo metadata), upright, at most 1500 px on its longer side. It is the whole picture, not cropped to the paper, and it fills the map exactly: its width is `layout.size_m[0]` and its height `layout.size_m[1]`, so a point at `(x, y)` metres is at pixel `(x / size_m[0] * width, y / size_m[1] * height)` (origin top-left, y down). The picture is saved when the reader has read it, before the first question. 404 `not_ready` while there is none yet, 404 `not_found` for a run started from a layout (or one read before pictures were kept).

### Left-out ink (`GET /runs/{id}/left-out`)

Ink the reader did not put on the map, for the editor to show greyed so nothing drawn disappears unseen: `{"left_out": [{"kind", "box"}, ...]}`. `box` is `[x, y, width, height]` in metres (origin top-left, y down, the same frame as the sketch picture). `kind` is `specks` (a pen dot too small to be a mark or a shape; one item each) or `note` (a line of writing set aside: it lies off the drawing, or the user answered "note"; one item each, boxed round its ink). More kinds may be added, so a client shows a kind it does not know as plain left-out ink. It is written each time the sketch is read (an answer such as "note" reads it again), and is `[]` for a run started from a layout, a sketch with nothing left out, or a run read before this was kept. Nothing here changes the layout.

### Check (`GET /runs/{id}/check`)

`layout_version`, `passed` (true when every `must` rule holds) and `rules`, a list of:

| Field | Type | Meaning |
|---|---|---|
| `id` | number | Rule number |
| `name`, `explanation` | string | Short name; one plain sentence with the measured numbers |
| `kind` | `must`, `suggest` | A `suggest` rule never fails the check |
| `passed` | boolean | The rule holds |
| `value`, `threshold` | number or null | What was measured and what it is held against, in `unit` (yes/no rules: 1 against 0) |
| `unit` | string | `m`, `s`, `can see` ... |
| `location` | list of `[x, y]` | Metres, layout contract: where to draw the marker on the map |

`barriers` lists the lines where the map area stops a walker at an open edge, as in the themed scenes: each `[[x, y], [x, y]]` in layout metres (empty when the map is closed, and for runs checked before the field existed); the 3D ink model draws them as low fences.

`POST /check` runs the same rules on a layout that is not a run (the editor's unsaved map) and answers `passed`, `rules` and `barriers` as above, with no `layout_version`. A bad layout is a 422 `validation_error`, as for `POST /runs`. No run, file or cost is created.

### Playtest (`GET /runs/{id}/playtest`)

The bot numbers of the last playtest: `layout_version`, `rounds` (per arrangement), `normal` and `swapped` (one per arrangement, with `spawn`, `a_wins`, `b_wins`, `draws`, `a_win_rate`, `a_win_ci95`, `borderline`, `kills`, `kills_near_x`, `first_contact_s`, `first_contact_rounds`, `round_s`, `endings`), the pooled `spawn_a_win_rate`, `spawn_a_win_ci95`, `spawn_a_likely` (the likely range of the pooled share over the map's 16 versions, X and the spawns nudged up to 0.5 m; null on a map that plays as drawn or in an older run), `versions` (per version, `[spawn_a side's wins, decided rounds]`; null in an older run), `kills_near_x`, `first_contact_s`, `round_s`, `kill_zones` (`cell_m`, `cols`, `rows`, `counts`: kills per cell as `counts[row][col]`, origin top-left), `near_x_m`, `capped` (the bots stopped at their tick budget, so `rounds` is what was played; only fix-round options are capped, so false here), `batches` (`seed`, `rounds`) `fair` (all three win shares are in 45 to 55%) and `borderline` (another playtest could flip `fair`: `spawn_a_likely` holds 45% or 55%, or the sides' ranges say so; a side's `borderline` is true when its `a_win_ci95` holds 45% or 55%; both only for 4000 rounds per side, else false). Win rates and shares are 0 to 1; a rate is null when no round was decided.

### Watching a round (`GET /runs/{id}/rounds`)

Plays rounds of the last playtest again, from its first batch's seed, so what you watch is a round the numbers counted. No model call, no rerun of the playtest; both calls run on the same small pool as `POST /check` (503 `busy` when it is full). `GET /runs/{id}/rounds` answers `layout_version` (the version played) and `rounds`: the first rounds of that seed won by each side, up to two a side, one of each first (fewer when a side wins none of the first 24); each has `id` (`normal-3`: the arrangement and the pair number, `swapped-3` has the sides swapped), `winner` (`spawn_a`, `spawn_b`, or null for a draw: the spawn marker the winning team started at), `how` (`elimination`, `capture`, `timeout`), `seconds` and `kills`.

`GET /runs/{id}/rounds/{round}/frames` plays one of those (any id of the batch, `normal-0` to `swapped-999`) and answers `id`, `layout_version`, `winner`, `how`, `seconds`, `plans` (by spawn side: `default`, `rush` or `split`), `times` (the second of each frame), `bots` (ten, in a fixed order: `side` is the spawn marker it started at, `role`, `died` the first frame it is dead in or null), `frames` (`frames[k][i]` is `[x, y]` of bot `i` in frame `k`, metres, layout contract, 0.1 m), `shots` (`frame`, `shooter` and `target` as bot indices, `hit`; one per pair in a frame) and `kills` (`frame`, `bot`, `pos`, `by`: the bot whose hit took its last HP, taken from the exact tick before sampling). A round has up to 360 ticks of 0.25 s; the answer has at most 200 frames, so a long round is sampled at every second tick or so and an event lands in the first frame that shows its result. The same id gives the same frames. An id that is not in the batch is a 404 `not_found`.

### Scene (`GET /runs/{id}/scene`)

`layout_version` is the layout version the scene was built from, or null when that is not known (a scene built before scenes recorded it, on a run edited since): treat it as not current. `theme` is the theme to show first (the layout's own `theme`, else `industrial`); `themes` lists every theme the scene was built in, that one first, each with its `name`, the paths of its files on this API (`glb`: `/runs/{id}/scene/<name>.glb`, `preview`: `/runs/{id}/scene/<name>.png`) and its `sky` colour (sRGB hex such as `#adbcce`, for the viewer's background). `dressing` is null when the scene was built without dressing (the default), else `{props, note}`: how many props stand in the scene and, when there are none, why. `note` is null when the goal was met. When the scene was built from a map that still misses it (the user stopped, or round 4 was not enough), `note` says which rules still fail, like the escalation message of a round ("No more rounds: ..."). The scene is built once per pass, after the last round, in every theme, into a folder of its own per layout version. The file routes check `{theme}` against the known themes (404 `not_found` otherwise) and read fixed names from the folder of the recorded scene; nothing in the request picks a file. So after an edit the old scene and its files are served until the new one is built; a new build that fails or is cancelled leaves them as they were.

## Events (`GET /runs/{id}/events`)

Server-Sent Events: each message has `id` (1, 2, 3 ... per run), `event` and `data` (JSON). The stream is the history of the run; `GET /runs/{id}` is its state.

| Event | Data | Meaning |
|---|---|---|
| `stage_started` | `{stage}` | A stage began (a stage that waits for an answer starts again after it) |
| `progress` | `{stage, progress}`; for `propose_fixes` also the [fix-round fields](#fix-round-question) | `progress` from 0 to 1: `check` and `scene` send 0.0 and 1.0, `playtest` sends 0.0 and then one per batch of bots, `read` sends 1.0, `propose_fixes` sends several per round (ideas, each option tested, each tested again) |
| `stage_finished` | `{stage}` | A stage is done |
| `question` | Question | The run waits for `POST .../answer`; the newest one is the open one |
| `finished` | `{status, cost_usd}` | The run is over (`done`); the stream ends |
| `error` | `{stage, message}` | A stage raised; the run is `failed`; the stream ends |
| `edited` | `{version}` | An edit was saved as layout `version`: a new pass starts at `check`. Reset what the timeline shows as finished or failed here, and count fix rounds from here |

- One connection follows a run through every round: after `question` the stream stays open, answer, and the next events arrive on it.
- After a save the run goes on in the same log (ids carry on): a stream read from the start, or resumed, skips a `finished` or `error` that later events follow, and does not end on the newest one while the run is busy (a save has just claimed it). So a stream opened after a 202 save reaches the new pass and ends only at its own `finished` or `error`. A stream that already ended on `finished` has to be opened again.
- Reconnect: `EventSource` sends `Last-Event-ID` itself; the server replays what came after that id, then goes live. No header means from the start.
- A run that nobody drives (crash, never started) gets one last `finished` with its real `status` (`stalled`, `queued`) and no `id`, then the stream ends. Treat `finished` with a status other than `done` as "stopped", not as success.
- A run that waits but whose `question` never reached the log (a crash) gets that `question` with no `id`, once per connection: the stream stays open, and every reconnect sends it again. Show it once.
- In a browser, an event without an `id` carries the previous event's id as `lastEventId` (the id buffer of `EventSource` persists, and is empty before the first id). So tell replays from new events by their content, not by the id alone.

### Example: one run

Lines that start with `:` are comments (here they mark what was cut, so the ids jump).

```text
event: stage_started
data: {"stage": "check"}
id: 1

event: progress
data: {"stage": "check", "progress": 0.0}
id: 2

event: progress
data: {"stage": "check", "progress": 1.0}
id: 3

event: stage_finished
data: {"stage": "check"}
id: 4

event: stage_started
data: {"stage": "playtest"}
id: 5

event: progress
data: {"stage": "playtest", "progress": 0.0}
id: 6

event: progress
data: {"stage": "playtest", "progress": 0.3333333333333333}
id: 7

event: progress
data: {"stage": "playtest", "progress": 0.6666666666666666}
id: 8

event: progress
data: {"stage": "playtest", "progress": 1.0}
id: 9

event: stage_finished
data: {"stage": "playtest"}
id: 10

event: stage_started
data: {"stage": "propose_fixes"}
id: 11

event: progress
data: {"stage": "propose_fixes", "progress": 0.0, "round": 1, "rounds": 4, "round_kind": "spawns", "phase": "ideas", "option": null, "options": null, "bot_rounds_done": null, "bot_rounds_total": null, "line": "Asking the agent for ideas: waiting for its answer (usually 10 to 60 s)"}
id: 12

: the bots test each option, then the best ones again (ids 13 to 17)

event: progress
data: {"stage": "propose_fixes", "progress": 1.0, "round": 1, "rounds": 4, "round_kind": "spawns", "phase": "retest", "option": 2, "options": 2, "bot_rounds_done": 2000, "bot_rounds_total": 2000, "line": "Re-test done: 2 options played again"}
id: 18

event: stage_finished
data: {"stage": "propose_fixes"}
id: 19

event: stage_started
data: {"stage": "approve"}
id: 20

event: question
data: {"interrupt_id": "847b58b507cd3badecf8ad7e6fbde03d", "kind": "fix_round", "round": 1, "rounds": 4, "round_kind": "spawns", "question": "Which fix do you approve?", "escalation": "The map misses the goal: rules 3 and 12 still fail. Round 1 may change the spawns: move a spawn.", "escalation_details": "The map misses the goal: rule 3 still fails (An enemy from spawn B reaches a spot that sees spawn A in only 3.8 s (needs 5.0 s)); rule 12 still fails (the bots find it unfair: team A wins 62% with sides swapped, fair is 45-55%). Round 1 may change the spawns: move a spawn.", "failing": [3, 12], "problem": null, "options": [{"id": "move_spawn_b", "label": "Move spawn B 4 m up", "cost": 2.0, "actions": [{"action": "move_spawn", "spawn": "b", "to": [50.0, 14.0]}], "before": {"version": 1, "size_m": [80.0, 45.0], "walls": [], "covers": [], "markers": {"spawn_a": [13.0, 34.7], "spawn_b": [52.9, 10.5], "objective": [32.3, 19.9]}}, "after": {"version": 1, "size_m": [80.0, 45.0], "walls": [], "covers": [], "markers": {"spawn_a": [13.0, 34.7], "spawn_b": [50.0, 14.0], "objective": [32.3, 19.9]}}, "normal": {"a_win_rate": 0.52, "a_win_ci95": [0.48, 0.56]}, "swapped": {"a_win_rate": 0.49, "a_win_ci95": [0.45, 0.53]}, "kills_near_x": 0.38, "fixes": [3], "reason": "B moved up, away from the open lane to A, so A's view of B is shorter."}, {"id": "move_spawn_a", "label": "Move spawn A 3 m left", "cost": 1.75, "actions": [{"action": "move_spawn", "spawn": "a", "to": [10.0, 34.7]}], "before": {"version": 1, "size_m": [80.0, 45.0], "walls": [], "covers": [], "markers": {"spawn_a": [13.0, 34.7], "spawn_b": [52.9, 10.5], "objective": [32.3, 19.9]}}, "after": {"version": 1, "size_m": [80.0, 45.0], "walls": [], "covers": [], "markers": {"spawn_a": [10.0, 34.7], "spawn_b": [52.9, 10.5], "objective": [32.3, 19.9]}}, "normal": {"a_win_rate": 0.55, "a_win_ci95": [0.51, 0.59]}, "swapped": {"a_win_rate": 0.51, "a_win_ci95": [0.47, 0.55]}, "kills_near_x": 0.31, "fixes": [3, 12], "reason": "A moved back from the middle, so the spawns are further apart."}], "lanes": [], "today": {"normal": {"a_win_rate": 0.416, "a_win_ci95": [0.386, 0.447]}, "swapped": {"a_win_rate": 0.381, "a_win_ci95": [0.351, 0.411]}, "spawn_a_win_rate": 0.398, "kills_near_x": 0.015}, "tried": [], "tried_more": 0, "skip": "skip", "stop": "stop", "retry": null, "sample": null}
id: 21
```

In the example the layouts of the question are cut down: `walls` and `covers` are left out (emptied); a real one carries the whole layout.

The client sends `POST /runs/{id}/answer` with `{"interrupt_id": "847b58b507cd3badecf8ad7e6fbde03d", "answer": "skip"}` and gets 202. The same stream goes on: `approve` starts again and finishes, and the next round asks at once (a `skip` changes no map, so no check or playtest runs; an approved fix is applied and then checked and played again, and the run ends early with the scene when the goal is met). Three more rounds ask in the same way (round 3 fails once and offers `retry`, round 4 finds no safe change). After the last `skip` the `openings` stage looks for open gaps (this map has none, so it asks nothing) and the scene is built:

```text
: the other rounds, their questions and answers, the openings stage and the scene stage starting (ids 22 to 67)

event: stage_finished
data: {"stage": "scene"}
id: 68

event: finished
data: {"status": "done", "cost_usd": 0.0}
id: 69
```

## Errors

Every error is JSON: `{"error": {"code", "message", "details"?}}`. `details` is a list of `{loc, message, type}` and never contains the input.

| Status | Codes | When |
|---|---|---|
| 400 | `bad_form`, `bad_last_event_id` | Broken multipart body; `Last-Event-ID` is not a number |
| 403 | `demo_read_only` | Demo mode: any request but a read (`DEMO=on`, [demo mode](#demo-mode)) |
| 404 | `run_not_found`, `not_found`, `not_ready` | No such run or path; the stage has not made that result yet |
| other | `http_error` | Any other framework error, e.g. 405 for the wrong method |
| 409 | `conflict` | Not waiting, old `interrupt_id`, or the run is already running; a save the run cannot take ([saving an edit](#saving-an-edit-post-runsidlayout)) |
| 413 | `too_large`, `image_too_big` | Body over the limit |
| 415 | `unsupported_media_type`, `unsupported_type` | Wrong content type; image is not png, jpg or heic |
| 422 | `validation_error`, `invalid_answer`, `missing_image`, `corrupt_image`, `no_change` | Bad body or layout; answer is not one the question offers (an option id, `skip`, and on a fix round `stop`, or `retry` when offered); no `image` field; unreadable image; a saved edit that changes nothing on a `done` run |
| 500 | `internal_error` | An unhandled server error |
| 503 | `busy` | `POST /check` only: too many checks running or waiting; try again shortly |

## Demo mode

`DEMO=on` makes the server read-only, for a public demo of saved runs ([how it is deployed](decisions/docker.md#the-public-demo)). Every request that is not a `GET`, `HEAD` or `OPTIONS` answers 403 `demo_read_only` before its body is read (uploads, new runs, answers, saved edits, `POST /check`), `GET /usage` is a 404 even with `USAGE_DASHBOARD=on`, and `GET /demo` lists the saved runs. Reading a saved run works as always.

## Not there yet

Browser pages call the API directly: `CORS_ORIGINS` lists the allowed origins (default `localhost:3000`).
