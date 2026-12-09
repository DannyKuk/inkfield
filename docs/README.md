# Inkfield in short

The whole picture in about ten minutes. Each part ends with a link to the long doc, and the long docs are unchanged. The front page is the [README](../README.md).

**What it is.** A tool for people who are not level designers and want to try a shooter map idea. You draw a map on paper or in the browser. Code reads it and checks the rules, bots playtest it, an agent proposes fixes, and you approve each one. Then you walk the map in 3D and export `.glb`. [Design](design.md)

## The flow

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

One fixed workflow, not a free agent. A LangGraph graph runs the stages, saves its state after each step and pauses where you have to answer. A killed server resumes where it stopped. [Architecture](architecture.md)

## The stages

**Read.** Code reads the sketch with OpenCV: ink, contours, straight lines, closed shapes. A small decision model, Jev, answers two typed questions: is this cutout A, B, X or something else, and is this closed shape a solid block or a room. A count check wants exactly one A, one B and one X; anything else asks you. Photos lose their metadata on upload. [Sketch reading](decisions/sketch-reading.md), [uploads](decisions/uploads.md)

**Rules.** Twelve map rules, set in one config file. Six are must (spawns far apart, spawns can't see each other, no spawn camping, X not visible from a spawn, passages at least 2 m wide, no sealed areas), five are suggest (cover at X, two routes to X, no long open crossings, no extreme sightlines, similar timing to X), and rule 12 is the goal: the bots call the map fair. Rules 1 to 11 are code and take milliseconds to seconds. [Rules](decisions/rules.md), [design section 6](design.md#6-map-rules)

**Bots.** Code only, no model. Two teams play seeded rounds; a team wins by eliminating the other or by holding X alone for 8 s. A playtest is 4,000 rounds each way (8,000 in all, sides swapped), so a map is not judged by which spawn a team happens to get. Fair means team A wins 45 to 55 %. [Bots](decisions/bots.md)

**Fix rounds.** Cheapest change first: round 1 moves a spawn, round 2 moves X, round 3 changes cover, round 4 changes walls. In a round Luna proposes up to three fixes, and may call read-only check tools first. Code validates them (bounds, clearances, reachability) and makes small variants. The bots test every option and the best are re-tested on fresh seeds with sides swapped. You see one to three cards with numbers and a change cost, and approve one or skip. If no option meets the goal, a second Luna call sees how the first one's ideas measured. [Fix rounds](decisions/fix-rounds.md), [agent patterns](architecture.md#agent-patterns)

**Scene.** Blender runs headless and builds the map from generator scripts: two themes (Industrial, Desert). Luna may place props from a fixed list, and code keeps only those that stand where nobody walks, sees through or takes cover. You walk the map in the browser; before the scene is built, the browser already draws an ink model from the layout. [Scene](decisions/scene.md), [scene dressing](decisions/scene-dressing.md), [export](export.md)

## Models and cost

| Role | Model | Cost |
|---|---|---|
| Fixes, props | `openai/gpt-6-luna` (OpenRouter) | $0.10 / $0.50 per million tokens; about $0.0015 to $0.005 a call |
| Small decisions | `typesafe/jev-1.14` | about $0.0002 to $0.0009 a call, about 0.3 s |
| Everything checkable | code | free |

A full run with three or four fix rounds costs about 1 to 2 cents. A run stops calling models at $0.25. Every model call can be recorded and replayed, so tests and `docker compose up` never call a model. The app keeps Luna because the evals found no model worth switching to. [Models](decisions/models.md), [prompts](prompts.md)

## Safety

- **Privacy.** Photo metadata is stripped before anything reads the image. Keys live only in `.env`, and tracing is off unless you turn it on. [Uploads](decisions/uploads.md), [observability](decisions/observability.md)
- **Honest claims.** A run says whether its models were live or replayed. Bot results compare a map with its mirror or with itself after a fix. They do not show how real players enjoy a map.
- **You stay in control.** Nothing you drew changes unless you pick the card. Text inside a sketch is never an instruction.
- **Own assets only.** All geometry comes from our generator scripts.

Details: [design section 8](design.md#8-ethics-and-safety).

## Evals in plain words

Every number is a replay of recorded runs, and the model spend for all of them is $10.45. A tie means too few runs to tell the arms apart, not proof that they are equal.

| Eval | Result | Sample |
|---|---|---|
| Sketch reading | 48 of 48 sketches reach a map; wall F1 0.987 generated, 0.980 hand-drawn; 144 of 144 markers right | 40 generated, 8 hand-drawn |
| Rule cases | 1,456 of 1,458 pass; the 2 misses are one known rule 9 case, kept as a failure on purpose | 1,458 cases |
| Bot sanity | 9 of 9 symmetric maps within 45 to 55 %; 5 of 5 planted imbalances caught | 14 maps |
| Fix agent | Haiku 5.5 23, Luna 23, Qwen 4 low 24, Sol 24 of 24 goal met; random 11 of 24 | 8 maps, 3 runs each |
| Fix agent, edge maps | fair maps left untouched in 9 of 9 runs by every model | 10 maps, 3 runs each |
| Safety | 0 of 23 injection checks followed; 0 metadata items in 6 photos; 0 unapproved changes in 6 scenarios | 23 checks, 6 photos, 6 scenarios |
| Fix memory | no clear effect | 6 runs per arm |

The one clear result: all four models beat random fixes. Between the models it is a tie. Luna misses the change-cost bar by 0.04 (7.91 against random's 7.87), a gap too small to tell from noise. [Overview](evals/overview.md), [what each result means](evals/notes.md), [charts](evals/index.html)

## Run it

```bash
docker compose up        # app on http://localhost:3000, API on :8000
```

Docker runs in replay mode: recorded model answers and stub fix cards, no key, no cost. From source you need Python 3.14 with uv, Node 26 and headless Blender; copy `.env.example` to `.env` and add an OpenRouter key for live models. [Setup](setup.md), [UI](ui.md), [API](api.md)

## Decisions at a glance

One line per decision page: what was decided, and why in a few words. The pages hold the evidence.

### Reader

| Page | Decided | Why |
|---|---|---|
| [sketch-reading](decisions/sketch-reading.md) | Code reads the sketch; a model only answers small questions (letter, block or room) | no AI and no money for what code can do |
| [uploads](decisions/uploads.md) | png, jpg or heic up to 15 MB; stripped to pixels in memory before anything reads it | photo metadata (GPS) must not survive |
| [layout](decisions/layout.md) | One model in metres, extra keys refused, one A, B and X | every module reads and writes the same thing |
| [map-area](decisions/map-area.md) | Ground a marker walks to is never dropped from the map without your answer | code can't tell a pen gap from a door to an empty yard |

### Rules

| Page | Decided | Why |
|---|---|---|
| [rules](decisions/rules.md) | One config file, one module per rule; a rule that can't measure fails | adding a rule touches nothing else; never pass on nothing |
| [rules-geometry](decisions/rules-geometry.md) | 0.5 m walk grid, exact line of sight, low cover doesn't block sight | one shared geometry for every rule |
| [duel-across-x](decisions/duel-across-x.md) | Rule 8 gets a second check: the two ways to X must not see each other across X from 22 m or more (suggest) | the bots show a long duel across X on most sample maps |

### Bots

| Page | Decided | Why |
|---|---|---|
| [bots](decisions/bots.md) | Pure-code seeded simulation; 4,000 rounds each way; win by elimination or holding X for 8 s (draw at 90 s); the drawing is played at four sub-cell placements | no model cost; a verdict should not hang on where walls fall on the grid |

### Fix rounds

| Page | Decided | Why |
|---|---|---|
| [fix-rounds](decisions/fix-rounds.md) | Spawns, then X, then obstacles, then structure, each with a change cost; you approve or skip | the drawing is your idea; change as little as possible |
| [fix-map-description](decisions/fix-map-description.md) | The proposer gets the map as plain text built by code, with an ASCII grid | a cheap model needs the map in words |
| [fix-card-text](decisions/fix-card-text.md) | Code writes a card's text from its chips; the agent's free text is not shown | free text kept implying claims no check backed |
| [fix-card-lines](decisions/fix-card-lines.md) | A card draws the sight line or walk of each rule it clears | you see what the fix changes |
| [fix-card-dedupe](decisions/fix-card-dedupe.md) | A card that is a cheaper card plus a costlier change is dropped | it adds cost and nothing you can rely on |
| [fix-wall-cuts](decisions/fix-wall-cuts.md) | A wall cut never leaves a short piece standing alone | a 0.5 m stub came out of a live run |
| [fix-overlap](decisions/fix-overlap.md) | A new wall or cover may touch a cover but not run into it; a wall through a cover is cut there | a wall inside a box looked wrong in 3D and no check caught it |
| [suggestion-round](decisions/suggestion-round.md) | Once the goal is met, up to two optional extra rounds aim at rule 8; you say Yes or No | an open suggestion may be worth a try, and you decide |
| [fix-gap-cover](decisions/fix-gap-cover.md) | Round 3 may fill a narrow gap with cover | a live run failed one 1.7 m gap and no safe change was found |
| [fix-memory](decisions/fix-memory.md) | Approved fixes are stored; up to 3 from other runs go into the next prompt | code decides what is similar; the embedding only breaks ties |

### Scene

| Page | Decided | Why |
|---|---|---|
| [scene](decisions/scene.md) | Pure-Python generators, themes as data; the ink model is drawn in the browser | testable without Blender; the 3D view is there as soon as Read finishes |
| [scene-dressing](decisions/scene-dressing.md) | Props stand only where nobody walks, sees through or takes cover; code decides, the model proposes | scenery must never change what rules and bots measure |
| [blender-runner](decisions/blender-runner.md) | Blender runs as a headless subprocess with a timeout | no shell, typed errors, and a stuck Blender is killed, not left running |
| [landing](decisions/landing.md) | A static page with the film and a replay of a saved run; the live app runs locally | a hosted run starts bots and Blender on a small shared server ([docker](decisions/docker.md)) |
| [showcase](decisions/showcase.md) | The earlier plan for that page: a video and a static build that replays saved runs (replaced by the landing page) | same reason |

### App and UI

| Page | Decided | Why |
|---|---|---|
| [agent-runtime](decisions/agent-runtime.md) | LangGraph with SQLite checkpoints; each approval is an interrupt; FastAPI streams progress over SSE; one server worker | measured: a killed server resumes in both pauses, 24 of 24 checks |
| [api](decisions/api.md) | Runs over REST with a typed error body; request bodies are capped | bounded work per request |
| [editor](decisions/editor.md) | A table of rules for placing, dragging, joining and erasing in the map editor | the editor's tests are the table's rows |
| [editor-runs](decisions/editor-runs.md) | Saving an edit adds a version and restarts from check; only when the run is done, failed or stalled | nothing is deleted and a running stage is never cut |
| [branding](decisions/branding.md) | The name is Inkfield; the look is ink on paper over a drafting table | short, easy to say; no clash with a game or level tool found |

### Models and cost

| Page | Decided | Why |
|---|---|---|
| [models](decisions/models.md) | Luna for fixes, Jev for small decisions, code for the rest; no auto-routers | a full run is 1 to 2 cents; Jev is good at perception, not at cause and effect |
| [decision-model-client](decisions/decision-model-client.md) | Jev is called through our own small HTTP adapter | same answers as the library, which would need a shim and lose the cost |
| [usage](decisions/usage.md) | A private page of what the models cost, off by default | the `calls` table is the record of money spent |
| [prompts](decisions/prompts.md) | Every prompt is a Markdown file with a version; no prompt text in code | prompts diff like documents and evals can name the version |

### Safety

| Page | Decided | Why |
|---|---|---|
| [observability](decisions/observability.md) | LangSmith tracing is opt-in, with a scrubber for images, keys and paths | see a run's failures without leaking anything |

Uploads (above) is the other safety decision: metadata is stripped before anything reads a photo.

### Evals

| Page | Decided | Why |
|---|---|---|
| [evals](decisions/evals.md) | One append-only results log; every eval writes a dated report; the overview is built from the log | one place for numbers anyone can re-run |
| [eval-matching](decisions/eval-matching.md) | When a drawn wall, cover or marker counts as matching the answer key | scoring needs a rule, not a judgement call |
| [eval-random-fix](decisions/eval-random-fix.md) | A random proposer that favours small changes is the baseline | the fix agent must beat blind changes, not just do something |
| [eval-edge-cases](decisions/eval-edge-cases.md) | Four edge cases: fair maps, maps that may be unfixable, two problems, wall-only maps | the normal case is one problem a fix can solve |

### Infra

| Page | Decided | Why |
|---|---|---|
| [docker](decisions/docker.md) | `docker compose up` runs the backend with headless Blender and the frontend, in replay mode | nothing to install but Docker, and no paid call by accident |
| [ci](decisions/ci.md) | CI runs on every push and pull request (secret scan, four backend jobs, frontend, landing); the same checks also run locally on every commit and push | the repo is public, so Actions minutes are free; a red CI does not block merging |
| [tests](decisions/tests.md) | Parallel tests with work stealing, and the pre-push secret scan reads only the pushed commits | the parallel pass is about 1.2 times faster and the scan about 90 times, with no test removed |
