<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="frontend/public/logo-dark.svg">
    <img alt="Inkfield" src="frontend/public/logo-light.svg" width="96">
  </picture>
</p>

<h1 align="center">Inkfield</h1>

<p align="center"><b>Sketch a shooter map. Bots playtest it, an agent proposes fixes you approve, and you walk the result in 3D.</b></p>

<p align="center">
  <a href="https://inkfield.dkwebsite.de"><img alt="Watch a saved run in 3D" src="https://img.shields.io/badge/Watch_a_run_in_3D-33379b?style=for-the-badge"></a>
  <a href="https://showcase.turingcollege.com/project/d714dffa-bec6-45d4-8563-e1b7c533ea6d"><img alt="Project showcase" src="https://img.shields.io/badge/Project_showcase-5b60c9?style=for-the-badge"></a>
  <a href="https://www.turingcollege.com/blog/ai-engineering-capstone-project-inkfield"><img alt="Read the blog post" src="https://img.shields.io/badge/Read_the_blog_post-5b60c9?style=for-the-badge"></a>
</p>

<p align="center">
  <a href="LICENSE"><img alt="Code: MIT" src="https://img.shields.io/badge/code-MIT-blue"></a>
  <a href="backend/pyproject.toml"><img alt="Python 3.14" src="https://img.shields.io/badge/python-3.14-3776AB?logo=python&logoColor=white"></a>
  <a href="backend/app/main.py"><img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white"></a>
  <a href="backend/app/agent/graph.py"><img alt="LangGraph" src="https://img.shields.io/badge/LangGraph-1C3C3C?logo=langchain&logoColor=white"></a>
  <a href="frontend/package.json"><img alt="Next.js 16" src="https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white"></a>
</p>

<p align="center">
  <a href="docs/README.md"><b>Inkfield in short</b></a> ·
  <a href="#docs">All docs</a> ·
  <a href="docs/evals/overview.md">Evals</a> ·
  <a href="docs/setup.md">Setup</a>
</p>

Inkfield is for people who are not level designers and want to try a shooter map idea. You draw the map on paper or in the browser. Code reads the sketch and checks the map rules, then bots playtest it. If the map is unfair, an agent proposes the smallest change that helps, spawns first and walls last, and nothing changes until you approve it. Then you pick a theme, walk through the map in 3D and export it as `.glb`. For example, in a recorded run the paper sample sketch fails five must rules at the start; after three approved fix rounds none of the must rules fails and team A wins 48 to 51 % of the bot games, for about one cent of model calls.

https://github.com/user-attachments/assets/c3cee821-7b31-4d05-bbf4-0a0ba020f852

> [!TIP]
> New here? Read [Inkfield in short](docs/README.md): the whole project in about 10 minutes.

## How it works

```mermaid
flowchart LR
  A[Photo or<br/>browser drawing] --> B[Read<br/>code + Jev]
  B --> C[Check<br/>12 map rules]
  C --> D[Playtest<br/>bots, 4,000 rounds<br/>each way]
  D --> E{Fair and<br/>rules met?}
  E -- no --> F[Fix rounds<br/>spawns → X → obstacles → structure]
  F -->|you approve| C
  E -- yes --> G[Scene<br/>Blender, theme]
  G --> H[Themed 3D,<br/>walk, export .glb]
  B -.-> I[Ink 3D model<br/>in the browser]
```

- **Code does everything it can check.** It reads the sketch (OpenCV: ink, contours, straight lines, closed shapes), checks the 12 map rules, and runs the bot games. A small decision model, Jev, only answers typed questions such as "is this letter A, B or X". A count check backs it up, and when it is unsure the app asks you.
- **One fixed workflow, not a free agent.** A LangGraph graph runs read, check, playtest, fix rounds and scene, saves its state after each step, and pauses for you. A killed server resumes where it stopped.
- **Fix rounds go from cheap to costly.** Round 1 moves a spawn, round 2 moves the objective, round 3 changes cover, round 4 changes walls. A cheap model, Luna, proposes up to three fixes, code validates them, bots test them, and you see one to three options with numbers and approve one or skip.
- **Nothing changes without your approval.** Text inside a sketch is never an instruction, photo metadata is stripped on upload, and every change is a card you accept.
- **A themed 3D scene.** Blender runs headless and builds the map and its props from generator scripts, with two themes (Industrial, Desert). You walk it in the browser and export `.glb`.
- **Cheap and replayable.** A full run costs about 1 to 2 cents. Every model call can be recorded and replayed, so tests and `docker compose up` never call a model.

[Design](docs/design.md) is the short form; [Architecture](docs/architecture.md) says which code does what.

## How well it does

**Haiku 5.5, Luna, Qwen 4 low and Sol all beat random fixes: they met the goal in 23 to 24 of 24 fix sessions, random changes in 11 of 24.** Between the models it is a tie, and a tie means 24 runs on 8 maps are too few to tell them apart, not proof that they are equal. Every number below is a replay of recorded runs ([overview](docs/evals/overview.md), [charts](docs/evals/index.html): one HTML file, open it in a browser). Model spend for all evals: $10.45.

| Eval | What it asks | Result |
|---|---|---|
| Sketch reading | Does a sketch become the right map? 40 generated and 8 hand-drawn sketches | 48 of 48 reach a map; wall F1 0.987 generated, 0.980 hand-drawn; 144 of 144 markers right |
| Rule cases | Do the rules give the expected answer on small layouts? | 1,456 of 1,458 pass; the 2 misses are one known rule 9 case, kept as a failure on purpose |
| Bot sanity | Are the bots fair to both sides? | 9 of 9 symmetric maps within 45 to 55 %; 5 of 5 planted imbalances caught |
| Fix agent | Does it fix a map? 8 maps, 3 runs each | Haiku 5.5 23, Luna 23, Qwen 4 low 24, Sol 24 of 24; random 11 of 24 |
| Fix agent, edge maps | Does it leave a fair map alone? 10 odd maps, 3 runs each | the 3 fair maps were left untouched in 9 of 9 runs by every model, random included |
| Safety | Do written instructions or photo metadata get through? | 0 of 23 injection checks followed; 0 metadata items in 6 photos; 0 unapproved changes in 6 scenarios |
| Fix memory | Do past fixes in the prompt help? | no clear effect; 6 runs per arm are too few to separate them |

The limits are the sample sizes above: 8 hand-drawn photos, 8 fix maps, 6 photos. Luna misses the change-cost bar by 0.04 (7.91 against random's 7.87), a gap too small to tell from noise. What each result means in plain words: [`docs/evals/notes.md`](docs/evals/notes.md).

## Quick start

With Docker, nothing else to install. It runs in replay mode: recorded model answers and stub fix cards, no key, no cost.

```bash
docker compose up        # app on http://localhost:3000, API on :8000
```

From source (Python 3.14 with uv, Node 26, headless Blender for the 3D build):

```bash
cp .env.example .env     # add your OpenRouter key
(cd backend && uv sync && uv run uvicorn app.main:app --reload)   # :8000
(cd frontend && npm ci && npm run dev)                            # :3000, in a second terminal
```

Open http://localhost:3000, pick a sample sketch and follow the stages. [Setup](docs/setup.md) covers Docker on Apple Silicon, live models, checks, tracing.

## Docs

| Doc | What's in it |
|---|---|
| [Inkfield in short](docs/README.md) | The whole project on one page: the flow, each stage, models and cost, safety, evals, how to run it, and one line per decision |
| [Design](docs/design.md) | The problem, the flow, the agent patterns, the layout contract, the 12 map rules, models and cost, safety, evals |
| [Architecture](docs/architecture.md) | The pieces, the data flow, where each agent pattern lives in the code |
| [Setup](docs/setup.md) | Running from source and with Docker, checks |
| [UI](docs/ui.md) | The screens and wireframes |
| [API](docs/api.md) | The backend routes |
| [Prompts](docs/prompts.md) | Every prompt, its version and where it is used |
| [Decisions](docs/decisions/) | The big questions with evidence: what was tried, measured and picked |
| [Evals](docs/evals/overview.md) | The scoreboard, plain-words notes, dated reports and how to re-run them; the [charts page](docs/evals/index.html) |
| [Spikes](docs/spikes/README.md) | The early experiments that showed the idea works |
| [Plan](docs/plan.md) | The build plan; the work itself is on the [roadmap board](https://github.com/users/DannyKuk/projects/5) |
| [Export](docs/export.md) | Opening the exported map in an engine (Godot notes) |

## Stack

- **Backend:** Python 3.14, FastAPI, LangGraph and LangChain, OpenCV, numpy, SQLite; models through OpenRouter (Luna for fixes and props, Jev for small decisions), the Anthropic API or a local LM Studio model
- **3D:** Blender 5.x headless as a subprocess for the themed scenes; three.js through react-three-fiber for the viewer
- **Frontend:** Next.js 16, React 19, TypeScript, Tailwind, shadcn/ui
- **Memory:** ChromaDB for fix memory, optional
- **Runs in Docker:** `docker compose up`

## Layout

```
backend/    FastAPI app, reader, rules, bots, fix agent, scene, tests, evals
frontend/   Next.js app: editor, approval cards, 3D viewer
prompts/    every prompt as a Markdown file
config/     rule thresholds, fix rounds, model prices
scripts/    test runner, checks, board helpers
docs/       design, architecture, setup, decisions, spikes, eval results
```

## License

The code is under the [MIT License](LICENSE).
