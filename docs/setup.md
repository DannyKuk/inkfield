# Setup (development)

```bash
cp .env.example .env              # add your OpenRouter key (the only required one)
git config core.hooksPath .githooks   # checks before every commit, tests before every push
brew install gitleaks blender uv node   # macOS (Node 26, Python 3.14 via uv)
```

All checks (CI runs them on every push and PR, see [decisions/ci.md](decisions/ci.md)): `scripts/check.sh`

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
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | Frontend: the backend address |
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

## Fallback for a review (no model call, no network)

Saved runs live in `DATA_DIR/runs` (default: `~/Library/Application Support/map-prototyper/runs` on macOS) and open by URL; the start page has no run list. Start with `MODEL_MODE=replay FIX_ROUNDS=stub FIX_MEMORY=off`, then open `http://localhost:3000/runs/<id>`; a finished run shows the map, rules, bots, round history, both themes and the bot replay. Find a run id with `sqlite3 -readonly "<DATA_DIR>/runs/runs.sqlite" "select id,fix_rounds,layout_versions from runs where status='done'"`. The evals page is `/evals`; the landing page replay is `landing/` (`npm ci && npm run build && npx vite preview`). The evals page asks Google Fonts for its fonts: offline it falls back to system fonts.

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

## Landing page (deploy)

The landing page (`landing/`) is static files behind nginx, built by `landing/Dockerfile`. It needs no compose file, no keys and no backend.

Try it locally:

```bash
docker build -t inkfield-landing landing
docker run --rm -m 64m -p 8080:80 inkfield-landing   # http://localhost:8080
```

On Coolify (as Bleep's site):

1. **New resource:** Public repository `https://github.com/DannyKuk/inkfield`, branch `main`.
2. **Build pack:** Dockerfile. Base directory `/landing`, Dockerfile location `/Dockerfile`.
3. **Network:** port `80`; domain `https://inkfield.dkwebsite.de`. Coolify's proxy adds HTTPS.
4. **Resources:** memory limit `64M`. The container idles at about 16 MB.
5. **DNS:** an `A` record for `inkfield` pointing at the server, like `bleep`.
6. **No auto-deploy:** a push to `main` does not redeploy. After merging a landing change, press **Redeploy** in Coolify; the page rarely changes.
7. **Health check:** the image has one (`HEALTHCHECK` on `/healthz`). If Coolify's Healthcheck tab is used instead, set path `/healthz`, port `80`, method `GET`, expected status `200`.
8. **Deploy.** Live at https://inkfield.dkwebsite.de.

nginx keeps no access log (no visitor IP addresses) and hides its version. It caches the hashed files under `/assets/` for a year and gzips text, JSON and the `.glb` scenes.
