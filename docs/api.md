# API contract

What the app can call. Code: `backend/app/api/`; the typed client is `frontend/src/lib/api.ts`. Why it is built this way: [decisions/api.md](decisions/api.md). The generated OpenAPI is at `/openapi.json` when the server runs; the event stream is not in it, so it is written out here. A test (`backend/tests/test_api_docs.py`) fails when this page and the code drift apart.

JSON in and out, metres in layouts ([layout contract](design.md), schema in [layout.schema.json](layout.schema.json)). One server worker, no auth.

## Endpoints

| Method and path | Body | Answer |
|---|---|---|
| `POST /runs` | `multipart/form-data` with a file in `image`, or `application/json` `{"layout": Layout}` | 202 + Run |
| `GET /runs/{id}` | none | 200 + Run |
| `POST /runs/{id}/answer` | `{"interrupt_id": string, "answer": string}`, `Content-Type: application/json` (else 415 `unsupported_media_type`), at most 16 kB (else 413 `too_large`; room for the longest letters answer with its quotes escaped) | 202 + Run |
| `GET /runs/{id}/check` | none | 200 + Check, or 404 `not_ready` |
| `GET /runs/{id}/playtest` | none | 200 + Playtest, or 404 `not_ready` |
| `GET /runs/{id}/scene` | none | 200 + Scene, or 404 `not_ready` |
| `GET /runs/{id}/scene/{theme}.glb` | none | 200, `model/gltf-binary`, or 404 `not_ready`, `not_found` |
| `GET /runs/{id}/scene/{theme}.png` | none | 200, `image/png`, or 404 `not_ready`, `not_found` |
| `GET /runs/{id}/events` | none; header `Last-Event-ID` optional | 200, `text/event-stream` |
| `GET /health` | none | 200 `{"status": "ok"}` |

Starting from an image takes png, jpg or heic up to 15 MB; a layout body up to 1 MB. The server strips photo metadata before anything reads it.

### Run

| Field | Type | Meaning |
|---|---|---|
| `id` | string | Run id (use it in URLs) |
| `created`, `updated` | string | ISO 8601 time |
| `status` | `queued`, `running`, `waiting`, `done`, `stalled`, `failed` | `waiting` = paused on `question`; `stalled` = a crash stopped it |
| `stage` | string or null | Last finished stage: `read`, `check`, `playtest`, `propose_fixes`, `approve`, `apply`, `scene`; while waiting, the stage that asks: `read_question` (reading a sketch) or `approve` |
| `cost_usd` | number | Model spend so far: every call on the run's ledger, also those of a stage that failed |
| `error` | string or null | Set when `status` is `failed` |
| `question` | Question or null | Set while `status` is `waiting` |
| `layout` | Layout or null | Newest layout version |
| `versions` | list of objects with `version`, `stage`, `note` | One per layout change; the first is what was read |
| `stages` | list of Stage | Every stage run so far, oldest first |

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

`{interrupt_id, round, question, options, skip}`, plus `kind` on the questions asked while reading a sketch. `options` is a list of `{id, label, ...}` (extra fields depend on the question, for fix rounds `cost`, `marker`, `delta`). `skip` is the id that means "none of these". The `answer` is an option `id` or `skip`, except for `letters` and `letter_wall` (below).

While reading an uploaded sketch the run can ask first: `round` is 0, the run's `stage` is `read_question`, one question at a time. Nothing is read into a layout (`versions` stays empty) until every one is answered. Reading an upload sends `read` progress 0 then 1, and `read` can start again several times (after each Jev call and each answer); a run from a layout reads once.

| `kind` | When | Extra option fields | `answer` |
|---|---|---|---|
| `letters` | Jev did not find exactly one A, one B and one X | one option per small mark: `id` (`c0`, `c1`, ...), `image` (data URL, a grey PNG at most 96 px), `read` (`A`, `B`, `X`, `other` or null: what Jev read), `position` (`[x, y]` in metres), `radius` (metres), `lost` (true: this mark is too small to keep as a shape, so it is left out unless it is a letter) | a JSON object as a string, option id to `A`, `B`, `X` or `other`, e.g. `"{\"c0\": \"A\", \"c1\": \"other\", \"c2\": \"B\", \"c3\": \"X\"}"`; every option id once, exactly one A, one B and one X, else 422 `invalid_answer` |
| `letter_wall` | once per sheet, right after the letters are known (from Jev or the user); no model call | one option per letter, A, B then X: `id` (`c0`, ...), `label` and `read` (the letter), `image`, `position`, `radius` (as for `letters`), `skip_keeps` (true: skip keeps this mark's wall) | a JSON object as a string, option id to `letter` (just the letter: everything in the mark goes) or `keep` (a wall was drawn there: everything the mark was read as stays), e.g. `"{\"c3\": \"keep\", \"c0\": \"letter\", \"c5\": \"letter\"}"`; every option id once, else 422 `invalid_answer` |
| `block_or_room` | a large closed-in area nobody can reach (one question per area) | ids `block` and `room`; both carry the same `area` (`{polygon: [[x, y], ...] in metres, area_m2}`), `suggestion` (`block`, `room` or null: Jev's lean, only a default) and `probability` (Jev's for that option, or null) | `block`, `room` or `skip` |
| `outside` | ground a marker walks to (10 m² or more) is cut off behind a gap of 4 m or less in the outline, after the block-or-room answers (one question per region, biggest first) | ids `outside` and `map`; both carry the same `area` (`{polygon: [[x, y], ...], area_m2, gaps: [[[x, y], [x, y]], ...], point: [x, y], walls: [[[x, y], [x, y]], ...]}` in metres; `area_m2` is the ground markers walk to, `gaps` the lines taken as the outline, to draw dashed, `walls` the drawn walls within 10 m, for context) | `outside`, `map` or `skip` |

`skip` on `letters` ends the run as `failed` (a map needs A, B and X); a sketch with fewer than three small marks fails without asking. On `letter_wall` the marker goes at the mark's centre either way; `skip` keeps the wall only under a mark at least 1.3 times the size of the bigger other letter (`skip_keeps`) and treats the rest as letters. Reading a sketch has a time limit (60 s each time `read` runs); past it the run fails with the reason in `error`. On `block_or_room`, `skip` leaves the area as drawn. On `outside`, `outside` adds the area's `point` to the layout's `outside` list (that ground is off the map for the rules and bots); `map` and `skip` keep the ground ([decision](decisions/map-area.md)). What each answer does to the layout: [decision](decisions/sketch-reading.md).

## Results

The layout is in the Run (`layout`, newest version). Rule results, bot numbers and the scene have their own calls, each a 404 `not_ready` until its stage has produced it (a stage's result stays after the run moves on). `check`, `playtest` and `scene` carry `layout_version`, the layout version they were computed on. After a fix is applied the run's `layout` is the new version while `check` and `playtest` still describe the old one until their stage runs again (and `check` is ahead of `playtest` for a moment). Draw rule markers and kill zones only when `layout_version` equals the newest `versions[].version` of the run.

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

### Playtest (`GET /runs/{id}/playtest`)

The bot numbers of the last playtest: `layout_version`, `rounds` (per arrangement), `normal` and `swapped` (one per arrangement, with `spawn`, `a_wins`, `b_wins`, `draws`, `a_win_rate`, `a_win_ci95`, `kills`, `kills_near_x`, `first_contact_s`, `first_contact_rounds`, `round_s`, `endings`), the pooled `spawn_a_win_rate`, `spawn_a_win_ci95`, `kills_near_x`, `first_contact_s`, `round_s`, `kill_zones` (`cell_m`, `cols`, `rows`, `counts`: kills per cell as `counts[row][col]`, origin top-left), `near_x_m`, `batches` (`seed`, `rounds`) and `fair` (all three win shares are in 45 to 55%). Win rates and shares are 0 to 1; a rate is null when no round was decided.

### Scene (`GET /runs/{id}/scene`)

`layout_version` is the layout version the scene was built from. `theme` is the theme to show first (the layout's own `theme`, else `industrial`); `themes` lists every theme the scene was built in, that one first, each with its `name`, the paths of its files on this API (`glb`: `/runs/{id}/scene/<name>.glb`, `preview`: `/runs/{id}/scene/<name>.png`) and its `sky` colour (sRGB hex such as `#c4ceda`, for the viewer's background). The scene is built once, after the last round, in every theme. The file routes check `{theme}` against the known themes (404 `not_found` otherwise) and read fixed names from the run's own folder; nothing in the request picks a file.

## Events (`GET /runs/{id}/events`)

Server-Sent Events: each message has `id` (1, 2, 3 ... per run), `event` and `data` (JSON). The stream is the history of the run; `GET /runs/{id}` is its state.

| Event | Data | Meaning |
|---|---|---|
| `stage_started` | `{stage}` | A stage began (a stage that waits for an answer starts again after it) |
| `progress` | `{stage, progress}` | `progress` from 0 to 1: `check` and `scene` send 0.0 and 1.0, `playtest` sends 0.0 and then one per batch of bots, `read` and `propose_fixes` send 1.0 |
| `stage_finished` | `{stage}` | A stage is done |
| `question` | Question | The run waits for `POST .../answer`; the newest one is the open one |
| `finished` | `{status, cost_usd}` | The run is over (`done`); the stream ends |
| `error` | `{stage, message}` | A stage raised; the run is `failed`; the stream ends |

- One connection follows a run through every round: after `question` the stream stays open, answer, and the next events arrive on it.
- Reconnect: `EventSource` sends `Last-Event-ID` itself; the server replays what came after that id, then goes live. No header means from the start.
- A run that nobody drives (crash, never started) gets one last `finished` with its real `status` (`stalled`, `queued`) and no `id`, then the stream ends. Treat `finished` with a status other than `done` as "stopped", not as success.
- A run that waits but whose `question` never reached the log (a crash) gets that `question` with no `id`, once per connection: the stream stays open, and every reconnect sends it again. Show it once.
- In a browser, an event without an `id` carries the previous event's id as `lastEventId` (the id buffer of `EventSource` persists, and is empty before the first id). So tell replays from new events by their content, not by the id alone.

### Example: one run

Lines that start with `:` are comments (here they mark what was cut, so the ids jump).

```text
event: stage_started
data: {"stage": "read"}
id: 1

event: progress
data: {"stage": "read", "progress": 1.0}
id: 2

event: stage_finished
data: {"stage": "read"}
id: 3

event: stage_started
data: {"stage": "check"}
id: 4

event: progress
data: {"stage": "check", "progress": 0.0}
id: 5

event: progress
data: {"stage": "check", "progress": 1.0}
id: 6

event: stage_finished
data: {"stage": "check"}
id: 7

event: stage_started
data: {"stage": "playtest"}
id: 8

event: progress
data: {"stage": "playtest", "progress": 0.0}
id: 9

event: progress
data: {"stage": "playtest", "progress": 0.3333333333333333}
id: 10

event: progress
data: {"stage": "playtest", "progress": 0.6666666666666666}
id: 11

event: progress
data: {"stage": "playtest", "progress": 1.0}
id: 12

event: stage_finished
data: {"stage": "playtest"}
id: 13

: propose_fixes runs the same way (ids 14 to 16)

event: stage_started
data: {"stage": "approve"}
id: 17

event: question
data: {"interrupt_id": "847b58b507cd3badecf8ad7e6fbde03d", "round": 1, "question": "Which fix do you approve?", "options": [{"id": "move_spawn_b", "label": "Move spawn B 4 m up", "cost": 1, "marker": "spawn_b", "delta": [0.0, -4.0]}, {"id": "move_x", "label": "Move X 3 m right", "cost": 2, "marker": "objective", "delta": [3.0, 0.0]}], "skip": "skip"}
id: 18
```

The client sends `POST /runs/{id}/answer` with `{"interrupt_id": "847b58b507cd3badecf8ad7e6fbde03d", "answer": "move_spawn_b"}` and gets 202. The same stream goes on: `approve` starts again and finishes, the fix is applied, the checks and the playtest run again, and a second round asks again. After the last answer, the third playtest is fair and the scene is built:

```text
: the second round, its question and answer, the third round, and the scene stage starting (ids 19 to 54)

event: stage_finished
data: {"stage": "scene"}
id: 55

event: finished
data: {"status": "done", "cost_usd": 0.0}
id: 56
```

## Errors

Every error is JSON: `{"error": {"code", "message", "details"?}}`. `details` is a list of `{loc, message, type}` and never contains the input.

| Status | Codes | When |
|---|---|---|
| 400 | `bad_form`, `bad_last_event_id` | Broken multipart body; `Last-Event-ID` is not a number |
| 404 | `run_not_found`, `not_found`, `not_ready` | No such run or path; the stage has not made that result yet |
| other | `http_error` | Any other framework error, e.g. 405 for the wrong method |
| 409 | `conflict` | Not waiting, old `interrupt_id`, or the run is already running |
| 413 | `too_large`, `image_too_big` | Body over the limit |
| 415 | `unsupported_media_type`, `unsupported_type` | Wrong content type; image is not png, jpg or heic |
| 422 | `validation_error`, `invalid_answer`, `missing_image`, `corrupt_image` | Bad body or layout; answer is not an option or `skip`; no `image` field; unreadable image |
| 500 | `internal_error` | An unhandled server error |

## Not there yet

Browser pages call the API directly: `CORS_ORIGINS` lists the allowed origins (default `localhost:3000`).
