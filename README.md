# Map prototyper

> Working name. Turing College AI Engineering capstone, in development (deadline 16 Dec 2026).

**Draw a shooter map on paper, walk through it in 3D a minute later.** Code reads the sketch, bots playtest it, and an AI agent proposes the smallest changes that make the map fair: spawns first, then the objective, then cover, walls last. You approve every change. Then pick a theme and export the scene as `.glb`.

It's for people who aren't level designers: the tool catches the traps they don't know about (spawns that see each other, "equal distance" that still isn't fair) and explains why.

- **Design (short):** [docs/design.md](docs/design.md)
- **Build plan and tickets:** [docs/plan.md](docs/plan.md) · [roadmap board](https://github.com/users/DannyKuk/projects/5)
- **Why it works (spike results):** [docs/spikes/](docs/spikes/README.md)

## Setup (development)

```bash
cp .env.example .env              # add your OpenRouter key
git config core.hooksPath .githooks   # checks before every commit, tests before every push
brew install gitleaks blender uv node   # macOS (Node 26, Python 3.14 via uv)
```

All checks (what CI would run; CI is paused, see [docs/decisions/ci.md](docs/decisions/ci.md)): `scripts/check.sh`

### Backend

```bash
cd backend
uv sync
uv run uvicorn app.main:app --reload   # http://localhost:8000/health
```

Checks: `uv run ruff format --check . && uv run ruff check . && ../scripts/test.sh` (tests run in parallel, one run at a time per machine)

### Frontend

```bash
cd frontend
npm ci
npm run dev                            # http://localhost:3000
```

Checks: `npm run lint && npm run typecheck && npm test && npm run build`
