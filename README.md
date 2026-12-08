# Inkfield

Inkfield turns a hand-drawn shooter map into a fair, playable 3D level. Level design is hard for newcomers: they don't see the traps, like spawns that see each other or "equal distance" that still isn't fair. You sketch the map on paper or in the browser. Code reads the sketch and checks the map rules, bots playtest it, and an AI agent proposes the smallest changes that make it fair: spawns first, then the objective, then cover, walls last. You approve every change. Then pick a theme, walk through the map in 3D and export it as `.glb`.

```mermaid
flowchart LR
  A[Sketch] --> B[Read] --> C[Rules] --> D[Bot playtest]
  D --> E{Fair?}
  E -- no --> F[Fix rounds] -->|you approve| C
  E -- yes --> G[Themed 3D + .glb]
```

## How to run

With Docker (nothing else to install; replay mode, no key and no model cost):

```bash
docker compose up                                     # app on :3000, API on :8000
```

On an Apple Silicon Mac the 3D build runs under emulation and is slower (about 25 s per theme). A demo that steps through saved runs, frontend only, for a small server: [setup](docs/setup.md#a-public-demo-on-a-small-server-coolify). Or run it from source:

```bash
cp .env.example .env                                  # add your OpenRouter key
cd backend && uv sync && uv run uvicorn app.main:app --reload    # :8000
```

In a second terminal, from the repo root:

```bash
cd frontend && npm ci && npm run dev                  # :3000
```

Full setup, checks and optional extras: [docs/setup.md](docs/setup.md).

## Read more

- [Design](docs/design.md) (short)
- [Architecture](docs/architecture.md)
- [Prompts](docs/prompts.md)
- [Build plan](docs/plan.md) and the [roadmap board](https://github.com/users/DannyKuk/projects/5)
- [Spike results](docs/spikes/README.md): why it works
- [Evals at a glance](docs/evals/overview.md) and the [evals page](docs/evals/index.html) (charts, one file)
- [Open the exported map in an engine](docs/export.md) (Godot notes)
