# API: runs (#45)

Code: `backend/app/api/` (routes in `runs.py`, error mapping in `errors.py`, background tasks in `drivers.py`), wired in `backend/app/main.py` (`create_app`). The runner is opened in the app's lifespan; one server worker.

- `POST /runs` -> 202 + the run. Two body types: `multipart/form-data` with a file in the field `image` (goes through `store_upload`, so metadata is gone before anything reads it), or `application/json` `{"layout": {...}}` (checked with the layout model; it becomes version 1 and "read" is skipped in effect). Anything else is 415. Refused requests create no run and store no file. Until the real reader lands, an image run still starts from a sample layout.
- `GET /runs/{id}` -> `id, created, updated, status, stage, cost_usd, error, question, layout` (newest version), `versions` (`version, stage, note`). `question` is set while `status` is `waiting`: `interrupt_id, round, question, options, skip`.
- `POST /runs/{id}/answer` `{"interrupt_id", "answer"}` -> 202 + the run (status `running`). The graph continues in a background task; follow it with `GET /runs/{id}/events` or poll `GET`.
- The driver is claimed before the request returns, so a double answer is a 409, and a `GET` right after `POST` already says `running`.
- Errors: `{"error": {"code", "message", "details"?}}`, `details` = `loc, message, type` per problem, never the input. 404 `run_not_found` / `not_found`; 409 `conflict` (not waiting, old `interrupt_id`, already running); 422 `validation_error` (body, layout), `invalid_answer` (not an option id or `skip`), `missing_image`, `corrupt_image`; 413 `too_large` (file over 15 MB, JSON over 1 MB), `image_too_big`; 400 `bad_form` (malformed multipart, e.g. no boundary); 415 `unsupported_type` (not png/jpg/heic), `unsupported_media_type`.
- Bodies are capped while they are read, also without `Content-Length` (chunked): 15 MB + 1 MB of form framing for an upload, 1 MB for JSON; over it is a 413 and the rest is not read. The multipart parser keeps file parts in memory (its temp-file spill is off, the cap makes that safe), so the original photo bytes, GPS included, never reach the disk; a test with a >1 MB geotagged image checks it.
- Layout errors are raised as the framework's request validation error; there is no app-wide pydantic handler, so a validation bug in our own response models stays a 500.
- Reading is safe next to a running driver: `view()` writes the `runs` row only if it still holds what was read (compare-and-swap), and redoes the read otherwise, so a poll never puts a stale stage or status over the driver's newer write.
- A node that raises leaves the run `failed` with `error`; `GET` shows it. Continuing a failed or stalled run is not exposed yet.

## Live events (#46)

Code: `backend/app/api/events.py` (the route), `backend/app/agent/history.py` (the log), `PipelineRunner.events()` (writes it).

- `GET /runs/{id}/events` is Server-Sent Events (`text/event-stream`, FastAPI's `EventSourceResponse`; it adds its own keep-alive comments). Each message has `id` (1, 2, 3 ... per run), `event` and `data` (JSON).
- Events: `stage_started {stage}`, `progress {stage, progress}` (0 to 1), `stage_finished {stage}`, `question {interrupt_id, round, question, options, skip}` (the run waits), `finished {status, cost_usd}` (the run is done), `error {stage, message}` (a node raised; the run is `failed`). A stage that is open when the run pauses (`approve`) has a `stage_started` and no `stage_finished`; after an answer it starts again.
- There is no snapshot event: `GET /runs/{id}` is the state, the stream is the history (the spike's first `snapshot` message is not kept).
- Every event is written to the `run_events` table in `runs.sqlite` before it is sent, so the log survives a restart and a reader never depends on being connected at the time.
- Resume: the browser's `EventSource` sends `Last-Event-ID` when it reconnects; the stream replays the events above that id, then goes live. No header (or an empty one) means from the start; anything but a number is 400 `bad_last_event_id`. A client that has seen `question` N is current until the next id; the newest `question` is the open one (an earlier one may be answered already; `GET /runs/{id}` has the truth).
- The stream stays open while the run works or waits for an answer, so one connection follows a run through every round. It ends after `finished` or `error`, and at once for a run with nothing to say: no driver and no open question (a crash left it `stalled`, or it was never started). An unknown run is 404 before the stream starts.
- A reader is woken by an in-memory event set on each append (single process, like the driver guard); it clears the flag, reads the log, and only then waits, so no event is lost between the read and the wait.
