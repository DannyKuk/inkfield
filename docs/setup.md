# Setup (development)

```bash
cp .env.example .env              # add your OpenRouter key (the only required one)
git config core.hooksPath .githooks   # checks before every commit, tests before every push
brew install gitleaks blender uv node   # macOS (Node 26, Python 3.14 via uv)
```

All checks (what CI would run; CI is paused, see [decisions/ci.md](decisions/ci.md)): `scripts/check.sh`

## Settings

One table for every setting. `.env.example` only shows the required key and the common optional ones; a line there is commented out when it keeps the default. `scripts/env-check.sh` prints which keys in your `.env` nothing reads any more and which required keys are missing (key names only, never values).

| Name | Default | What it does |
|---|---|---|
| `OPENROUTER_API_KEY` | none (required for live calls) | OpenRouter key; the default provider for every model call |
| `ANTHROPIC_API_KEY` | none | Only for `LLM_PROVIDER=anthropic` |
| `MODEL` | `openai/gpt-6-luna` | The LLM: diagnosis, fix proposals, explanations |
| `DECISION_MODEL` | `typesafe/jev-1.14` | The decision model: letters on the sketch, block vs room, input safety |
| `LLM_PROVIDER` | `openrouter` | `openrouter`, `anthropic`, `claude-cli` (local dev only) or `lmstudio` |
| `LMSTUDIO_BASE_URL` | `http://localhost:1234/v1` | LM Studio's server address |
| `LMSTUDIO_REASONING_EFFORT` | unset (LM Studio's own) | `low`, `high` or `none` for local reasoning models |
| `MODEL_MODE` | `live` | `live`, `record` (save each answer), `replay` (saved answers, no network) or `record_missing` |
| `RECORDINGS_DIR` | `backend/tests/fixtures/recorded` | Where saved model answers are read and written |
| `RUN_BUDGET_USD` | `0.25` | What one run may spend on model calls; it stops once spent |
| `FIX_ROUNDS` | `stub` | `stub` (made-up cards), `luna` (real rounds, up to $0.02 each) or `random` (random valid changes, no model call) |
| `FIX_RANDOM_SEED` | `0` | Base seed of `FIX_ROUNDS=random` |
| `FIX_ROUND_USD` | unset (the round's own cap) | Spend cap for one fix round |
| `FIX_MEMORY` | `on` | `on` or `off`; approved fixes are kept in `DATA_DIR/fix-memory`, off if bge-m3 is not fetched |
| `SCENE_DRESSING` | `off` | `luna` lets Luna place props outside the map (about $0.002 a scene) |
| `USAGE_DASHBOARD` | `off` | `on` shows model cost (counts only) at `/usage` |
| `DEMO` | `off` | `on` makes the backend read-only (set by `docker-compose.demo.yml`) |
| `BLENDER_PATH` | unset (`blender` from PATH) | Blender binary for the scene stage |
| `APP_ENV` | `development` | `development`, `test` or `production` |
| `DATA_DIR` | your app data folder | Uploads, runs and fix memory; must be outside the repo |
| `CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | Browser origins allowed to call the API, comma-separated |
| `LANGSMITH_TRACING` | `false` | `true` (with a key) traces runs to LangSmith |
| `LANGSMITH_API_KEY` | none | LangSmith key |
| `LANGSMITH_PROJECT` | `inkfield` | LangSmith project the traces go to |
| `LANGSMITH_ENDPOINT` | `https://eu.api.smith.langchain.com` | LangSmith region (US: `https://api.smith.langchain.com`) |
| `DOCKER_MODEL_MODE` | `replay` | `MODEL_MODE` inside `docker compose up` |
| `DOCKER_FIX_ROUNDS` | `stub` | `FIX_ROUNDS` inside `docker compose up` |
| `DEMO_PLATFORM` | `linux/amd64` | Image platform of `docker-compose.demo.yml` |
| `PUBLIC_APP_URL` | `http://localhost:3000` | Demo: the frontend's public address (backend CORS list) |
| `PUBLIC_API_URL` | `http://localhost:8000` | Demo: the backend's public address, baked into the frontend at build time |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | Frontend: the backend address |
| `NEXT_PUBLIC_DEMO` | unset | Frontend: `on` shows the read-only demo UI |
| `EVALS_PAGE_PATH` | unset | Frontend: path of the evals page to serve (set in Docker) |
| `SHOWCASE` | unset | Frontend: `1` builds the static showcase |
| `LIFTED_ROOMY` | `0.5` | Tuning of `backend/scripts/letter_on_wall_rule.py` only |
| `GROUP_GAP` | `0.25` | Same script: gap of a letter group, of its long side |

## Docker (one command)

```bash
cp .env.example .env     # optional: replay mode needs no key
docker compose up        # app on http://localhost:3000, API on :8000
```

Runs the backend (with headless Blender) and the frontend in replay mode: recorded model answers, stub fix cards, no paid call. Blender.org has no Linux arm64 build, so on an Apple Silicon Mac the backend runs under emulation: a theme takes about 25 s to build (native speed on x86). Live mode, data and the choices: [decisions/docker.md](decisions/docker.md).

## A public demo on a small server (Coolify)

A read-only copy with two saved runs, no Blender and no model call: `docker-compose.demo.yml`. It publishes no host port and limits memory, so a proxy such as Coolify's can sit in front.

Try it here first: `DEMO_PLATFORM=linux/arm64 docker compose -f docker-compose.demo.yml -f docker-compose.demo.local.yml up --build` (on an x86 machine leave `DEMO_PLATFORM` out), then open http://localhost:3000.

**What it needs.** An x86-64 server with about 1 GB of free RAM while it builds and about 0.5 GB to run, and 3 GB of disk for the images. Measured on a 2-CPU container capped at 1.7 GB RAM plus 1 GB swap:

| | RAM |
|---|---|
| Frontend build, `npm ci` | 0.3 GB peak |
| Frontend build, `next build --webpack` (Turbopack needs 1.5 GB, so the demo image uses webpack) | 0.86 GB peak |
| Running, backend | about 210 to 270 MiB, 275 MiB after 24 parallel requests and a watched round (limit 352 MiB) |
| Running, frontend | about 50 MiB, 121 MiB at most with 24 parallel requests (limit 144 MiB) |
| Running, both | about 260 to 320 MiB idle; the limits add up to 496 MiB |

The Node heap of the build is capped at 1 GB (`NODE_OPTIONS`). The backend image is 1.3 GB and the frontend image 1.5 GB. The backend number was measured on an Apple Silicon Mac with the native arm64 image; an x86 server should be close. The backend build (Python packages only) was not measured.

**Coolify steps** (steps 3 and 4 follow Coolify's compose docs; confirm them at the first deploy):

1. New resource, Docker Compose, from this repository, compose file `docker-compose.demo.yml`. Build on the server; turn auto deploy off and deploy by hand when the demo should change.
2. Environment variables: `PUBLIC_API_URL` (the backend's public address, with `https://`, no trailing slash; it is baked into the frontend at build time, so a change needs a new deploy) and `PUBLIC_APP_URL` (the frontend's public address, for the backend's CORS list).
3. Domains: one for the `frontend` service ending in `:3000`, one for `backend` ending in `:8000` (this is the `PUBLIC_API_URL`). Coolify's proxy gets the HTTPS certificates.
4. Deploy. Check `https://<api domain>/health`, then open the frontend domain: two saved runs are listed.

Nothing else to set: no key, no `.env`, no volume (the saved runs are inside the image). Writes are refused by the backend itself, so the API is safe to expose. What it is and why: [decisions/docker.md](decisions/docker.md#the-public-demo).

## Backend

```bash
cd backend
uv sync
uv run uvicorn app.main:app --reload   # http://localhost:8000/health
```

Tracing (optional, off by default): set `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY` in `.env` to see every node and model call of a run in LangSmith (project `inkfield`, EU endpoint by default); what is sent: [decisions/observability.md](decisions/observability.md).

Fix memory (optional): `uv run python -m scripts.fetch_bge_m3` fetches the 2.3 GB embedding model once; without it the memory is off (`FIX_MEMORY=off` turns it off too).

Checks: `uv run ruff format --check . && uv run ruff check . && ../scripts/test.sh` (tests run in parallel, one run at a time per machine)

## Frontend

```bash
cd frontend
npm ci
npm run dev                            # http://localhost:3000
```

Checks: `npm run lint && npm run typecheck && npm test && npm run build`
