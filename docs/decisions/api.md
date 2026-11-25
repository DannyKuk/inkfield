# API: runs (#45)

Code: `backend/app/api/` (routes in `runs.py`, error mapping in `errors.py`, background tasks in `drivers.py`), wired in `backend/app/main.py` (`create_app`). The runner is opened in the app's lifespan; one server worker.

- `POST /runs` -> 202 + the run. Two body types: `multipart/form-data` with a file in the field `image` (goes through `store_upload`, so metadata is gone before anything reads it), or `application/json` `{"layout": {...}}` (checked with the layout model; it becomes version 1 and "read" is skipped in effect). Anything else is 415. Refused requests create no run and store no file. Until the real reader lands, an image run still starts from a sample layout.
- `GET /runs/{id}` -> `id, created, updated, status, stage, cost_usd, error, question, layout` (newest version), `versions` (`version, stage, note`). `question` is set while `status` is `waiting`: `interrupt_id, round, question, options, skip`.
- `POST /runs/{id}/answer` `{"interrupt_id", "answer"}` -> 202 + the run (status `running`). The graph continues in a background task; poll `GET` (SSE comes in #46: `RunDrivers._drive` is where events pass by).
- The driver is claimed before the request returns, so a double answer is a 409, and a `GET` right after `POST` already says `running`.
- Errors: `{"error": {"code", "message", "details"?}}`, `details` = `loc, message, type` per problem, never the input. 404 `run_not_found` / `not_found`; 409 `conflict` (not waiting, old `interrupt_id`, already running); 422 `validation_error` (body, layout), `invalid_answer` (not an option id or `skip`), `missing_image`, `corrupt_image`; 413 `too_large` (file over 15 MB, JSON over 1 MB), `image_too_big`; 415 `unsupported_type` (not png/jpg/heic), `unsupported_media_type`.
- A node that raises leaves the run `failed` with `error`; `GET` shows it. Continuing a failed or stalled run is not exposed yet.
