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

## A public demo on a small server (Coolify)

The frontend alone, stepping through two saved runs from static files: no backend, no Blender, no model call. `docker-compose.demo.yml` publishes no host port and limits memory, so a proxy such as Coolify's can sit in front. What a visitor sees and how the paths were made: [decisions/demo.md](decisions/demo.md).

Try it here first: `docker compose -f docker-compose.demo.yml -f docker-compose.demo.local.yml up --build`, then open http://localhost:3000 (`DEMO_PORT=3300` picks another port). `uv run --with playwright python scripts/walk_demo.py http://localhost:3000` clicks every saved path and fails on any write.

**What it needs.** About 1 GB of free RAM while it builds, about 50 MiB to run, and 2 GB of disk for the image (1.5 GB). Measured on an Apple Silicon Mac:

| | RAM |
|---|---|
| Build, `npm ci` | 0.3 GB peak |
| Build, `next build --webpack` (Turbopack needs 1.5 GB, so the demo image uses webpack) | 0.86 GB peak |
| Running | about 50 MiB idle; 100 MiB of process memory at most with 24 parallel requests, 6000 requests in all (limit 144 MiB, never killed) |

The Node heap of the build is capped at 1 GB (`NODE_OPTIONS`).

**Coolify steps** (confirm them at the first deploy):

1. New resource, Docker Compose, from this repository, compose file `docker-compose.demo.yml`. Build on the server; turn auto deploy off and deploy by hand when the demo should change.
2. Domain: one for the `frontend` service ending in `:3000`. Coolify's proxy gets the HTTPS certificate.
3. Deploy, then open the domain: two saved runs are listed.

Nothing else to set: no key, no `.env`, no environment variable, no volume (the saved paths are inside the image). Why: [decisions/docker.md](decisions/docker.md#the-public-demo).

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
