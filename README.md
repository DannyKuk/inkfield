# Map prototyper

> Working name. AI Engineering capstone, in development (deadline 16 Dec 2026).

**Draw a shooter map on paper, walk through it in 3D a minute later.** Code reads the sketch, bots playtest it, and an AI agent proposes the smallest changes that make the map fair: spawns first, then the objective, then cover, walls last. You approve every change. Then pick a theme and export the scene as `.glb`.

It's for people who aren't level designers: the tool catches the traps they don't know about (spawns that see each other, "equal distance" that still isn't fair) and explains why.

- **Design (short):** [docs/design.md](docs/design.md)
- **Build plan and tickets:** [docs/plan.md](docs/plan.md) · [roadmap board](https://github.com/users/DannyKuk/projects/5)
- **Why it works (spike results):** [docs/spikes/](docs/spikes/README.md)
- **Evals at a glance:** [docs/evals/overview.md](docs/evals/overview.md) (generated from the results log)

## Open the exported map in an engine

In the 3D view pick **Industrial** or **Desert** and press **Download .glb**, then drop the file into your engine. Tested in Godot 4.7 (screenshot below).

- **Units:** metres (1 unit = 1 m). **Up** is +y.
- **Origin:** the top-left corner of the sketch, on the floor. The map runs along +x (to the right) and +z (down the sketch, toward you); the floor reaches 4 m past the map on every side, so a few coordinates are negative.
- **Collision:** the floor, walls, low cover, full cover and the bodies of props (crate, barrel, sandbag, rock, lamp pole) are named `…-col`. Godot turns that into solid collision on import and drops the suffix. Rails, trim, roofs, prop straps, bands and lamp heads, an approved fence's posts and rails, and the spawn and objective pads are look-only. Invisible blockers are named `…-colonly` (Godot keeps only their collision): the barrier across an opening or along an open edge of the map, and a fence's hidden 1 m block of its footprint. Other engines ignore the suffix (not tested there); switch on their "generate colliders" import option.
- **Markers:** the spawns and objective are flat pads named `spawn_a`, `spawn_b` and `objective`.

![The exported map imported in Godot 4.7](docs/images/godot-import.png)

Why `-col` and not `-colonly`: [docs/decisions/scene.md](docs/decisions/scene.md).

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

Tracing (optional, off by default): set `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY` in `.env` to see every node and model call of a run in LangSmith (project `inkfield`, EU endpoint by default); what is sent: [docs/decisions/observability.md](docs/decisions/observability.md).

Fix memory (optional): `uv run python -m scripts.fetch_bge_m3` fetches the 2.3 GB embedding model once; without it the memory is off (`FIX_MEMORY=off` turns it off too).

Checks: `uv run ruff format --check . && uv run ruff check . && ../scripts/test.sh` (tests run in parallel, one run at a time per machine)

### Frontend

```bash
cd frontend
npm ci
npm run dev                            # http://localhost:3000
```

Checks: `npm run lint && npm run typecheck && npm test && npm run build`
