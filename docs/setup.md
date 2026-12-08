# Setup (development)

```bash
cp .env.example .env              # add your OpenRouter key
git config core.hooksPath .githooks   # checks before every commit, tests before every push
brew install gitleaks blender uv node   # macOS (Node 26, Python 3.14 via uv)
```

All checks (what CI would run; CI is paused, see [decisions/ci.md](decisions/ci.md)): `scripts/check.sh`

## Docker (one command)

```bash
cp .env.example .env     # optional: replay mode needs no key
docker compose up        # app on http://localhost:3000, API on :8000
```

Runs the backend (with headless Blender) and the frontend in replay mode: recorded model answers, stub fix cards, no paid call. Blender.org has no Linux arm64 build, so on an Apple Silicon Mac the backend runs under emulation: a theme takes about 25 s to build (native speed on x86). Live mode, data and the choices: [decisions/docker.md](decisions/docker.md).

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
