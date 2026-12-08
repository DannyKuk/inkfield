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
