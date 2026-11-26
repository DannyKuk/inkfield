# API contract

What the app can call. Code: `backend/app/api/`; the typed client is `frontend/src/lib/api.ts`. Why it is built this way: [decisions/api.md](decisions/api.md). The generated OpenAPI is at `/openapi.json` when the server runs; the event stream is not in it, so it is written out here. A test (`backend/tests/test_api_docs.py`) fails when this page and the code drift apart.

JSON in and out, metres in layouts ([layout contract](design.md), schema in [layout.schema.json](layout.schema.json)). One server worker, no auth.

## Endpoints

| Method and path | Body | Answer |
|---|---|---|
| `POST /runs` | `multipart/form-data` with a file in `image`, or `application/json` `{"layout": Layout}` | 202 + Run |
| `GET /runs/{id}` | none | 200 + Run |
| `POST /runs/{id}/answer` | `{"interrupt_id": string, "answer": string}` | 202 + Run |
| `GET /runs/{id}/events` | none; header `Last-Event-ID` optional | 200, `text/event-stream` |
| `GET /health` | none | 200 `{"status": "ok"}` |

Starting from an image takes png, jpg or heic up to 15 MB; a layout body up to 1 MB. The server strips photo metadata before anything reads it.

### Run

| Field | Type | Meaning |
|---|---|---|
| `id` | string | Run id (use it in URLs) |
| `created`, `updated` | string | ISO 8601 time |
| `status` | `queued`, `running`, `waiting`, `done`, `stalled`, `failed` | `waiting` = paused on `question`; `stalled` = a crash stopped it |
| `stage` | string or null | Last finished stage: `read`, `check`, `playtest`, `propose_fixes`, `approve`, `apply`, `scene` |
| `cost_usd` | number | Model spend so far |
| `error` | string or null | Set when `status` is `failed` |
| `question` | Question or null | Set while `status` is `waiting` |
| `layout` | Layout or null | Newest layout version |
| `versions` | list of objects with `version`, `stage`, `note` | One per layout change; the first is what was read |

### Question

`{interrupt_id, round, question, options, skip}`, plus `kind` on the questions asked while reading a sketch. `options` is a list of `{id, label, ...}` (extra fields depend on the question, for fix rounds `cost`, `marker`, `delta`). `skip` is the id that means "none of these". The `answer` is an option `id` or `skip`, except for `letters` (below).

While reading an uploaded sketch the run can ask first: `round` is 0, the run's `stage` is `read_question`, one question at a time. Nothing is read into a layout (`versions` stays empty) until every one is answered.

| `kind` | When | Extra option fields | `answer` |
|---|---|---|---|
| `letters` | Jev did not find exactly one A, one B and one X | one option per small mark: `id` (`c0`, `c1`, ...), `image` (data URL, a grey PNG at most 96 px), `read` (`A`, `B`, `X`, `other` or null: what Jev read), `position` (`[x, y]` in metres), `radius` (metres), `lost` (true: this mark is too small to keep as a shape, so it is left out unless it is a letter) | a JSON object as a string, option id to `A`, `B`, `X` or `other`, e.g. `"{\"c0\": \"A\", \"c1\": \"other\", \"c2\": \"B\", \"c3\": \"X\"}"`; every option id once, exactly one A, one B and one X, else 422 `invalid_answer` |
| `block_or_room` | a large closed-in area nobody can reach (one question per area) | ids `block` and `room`; both carry the same `area` (`{polygon: [[x, y], ...] in metres, area_m2}`), `suggestion` (`block`, `room` or null: Jev's lean, only a default) and `probability` (Jev's for that option, or null) | `block`, `room` or `skip` |

`skip` on `letters` ends the run as `failed` (a map needs A, B and X); a sketch with fewer than three small marks fails without asking. On `block_or_room`, `skip` leaves the area as drawn. What each answer does to the layout: [decision](decisions/sketch-reading.md).

## Events (`GET /runs/{id}/events`)

Server-Sent Events: each message has `id` (1, 2, 3 ... per run), `event` and `data` (JSON). The stream is the history of the run; `GET /runs/{id}` is its state.

| Event | Data | Meaning |
|---|---|---|
| `stage_started` | `{stage}` | A stage began (a stage that waits for an answer starts again after it) |
| `progress` | `{stage, progress}` | `progress` from 0 to 1 |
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

: check, playtest and propose_fixes run the same way (ids 4 to 14)

event: stage_started
data: {"stage": "approve"}
id: 15

event: question
data: {"interrupt_id": "847b58b507cd3badecf8ad7e6fbde03d", "round": 1, "question": "Which fix do you approve?", "options": [{"id": "move_spawn_b", "label": "Move spawn B 4 m up", "cost": 1, "marker": "spawn_b", "delta": [0.0, -4.0]}, {"id": "move_x", "label": "Move X 3 m right", "cost": 2, "marker": "objective", "delta": [3.0, 0.0]}], "skip": "skip"}
id: 16
```

The client sends `POST /runs/{id}/answer` with `{"interrupt_id": "847b58b507cd3badecf8ad7e6fbde03d", "answer": "move_spawn_b"}` and gets 202. The same stream goes on: the fix is applied, the checks run again, and a second round asks again. After the last answer:

```text
event: stage_finished
data: {"stage": "scene"}
id: 49

event: finished
data: {"status": "done", "cost_usd": 0.0}
id: 50
```

## Errors

Every error is JSON: `{"error": {"code", "message", "details"?}}`. `details` is a list of `{loc, message, type}` and never contains the input.

| Status | Codes | When |
|---|---|---|
| 400 | `bad_form`, `bad_last_event_id` | Broken multipart body; `Last-Event-ID` is not a number |
| 404 | `run_not_found`, `not_found` | No such run or path |
| other | `http_error` | Any other framework error, e.g. 405 for the wrong method |
| 409 | `conflict` | Not waiting, old `interrupt_id`, or the run is already running |
| 413 | `too_large`, `image_too_big` | Body over the limit |
| 415 | `unsupported_media_type`, `unsupported_type` | Wrong content type; image is not png, jpg or heic |
| 422 | `validation_error`, `invalid_answer`, `missing_image`, `corrupt_image` | Bad body or layout; answer is not an option or `skip`; no `image` field; unreadable image |

## Not there yet

Playtest results and the 3D scene file are not served: the app gets them from later tickets. There is no CORS setting, so a browser page on another origin than the API needs a proxy.
