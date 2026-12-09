# Showcase: product video plus a recorded sandbox, no hosted live app

**Replaced (2026-12-09):** the public page is the [landing page](landing.md), with the film and a replay of a saved run; the showcase site below was not shipped. The reason for not hosting the live app still holds.

**Decision (2026-11-25):** the showcase is a product video and a small static sandbox that replays saved real runs. The live app runs locally (and in the review).

**Why**
- A hosted live app spends model money on every visitor, exposes the key to abuse and needs Blender on a server.
- A replay can't break in review week (no outage, no rate limit).
- Model: molecula.dkwebsite.de: a real live 3D view, a walkthrough labelled "Recorded with …", a stats row.

**Rules**
- What looks interactive is interactive (3D, theme switch, dragging spawns/X with the real rule checks in JavaScript). What is recorded (model decisions, bot results) says so. Nothing pretends to be a live model call.
- The showcase must match the current project: it is generated from saved runs with one command and updated when the project changes.

## Where it lives (2026-12-07)

**Decision:** the showcase is a second build of the frontend, not its own app. `scripts/showcase.sh` builds it to plain static files in `frontend/out/showcase`: no server, no API routes, relative asset paths (`./_next/...`), so the folder works from any static host and any sub-folder.

**How:** `SHOWCASE=1` switches `next.config.ts` to `output: "export"` with `pageExtensions: ["showcase.tsx"]`, so only `src/app/*.showcase.tsx` are routes and the app's pages stay out. Showcase pages import the app's components and libraries directly (`Map2d`, later the 3D viewer, `scene-look`, `walker`, `theme`, `globals.css`, the fonts). Pages read the bundles at build time; nothing calls the backend (`lib/api.ts` is used for types only). The 3D viewer still builds its file URLs with the API client (`sceneFileUrl`, `sketchUrl`), so the 3D ticket makes it take the `.glb` and sketch URLs as props.

**Why not the others**
- A separate app in `showcase/` importing `frontend/src` gets a second `node_modules` (two copies of React and three) and its own Tailwind, font and lint setup to keep in step.
- A Vite entry needs a replacement for `next/font` and a second build tool.
- Checked: the export served from `/a/b/` loads every script, style and font with no 404 and hydrates (a rule marker can be picked). Known gap: Next writes the tab icon's link root-absolute, so only the favicon is missing on a sub-folder host.

**One page:** `assetPrefix: "./"` is relative to the page's folder, so the showcase is a single `index.html`; stages, runs and themes are page state, not routes. The export also ships `public/` (logos, the sample sketches the presets use).

**The command:** `scripts/showcase.sh` writes the sample bundle, then `npm run showcase` checks every bundle, exports the site, copies each bundle's files to `bundles/<id>/` and fails if the output holds a local path.

## Saved-run bundle (format 1)

One folder per run, `frontend/showcase/bundles/<id>/`: `bundle.json` plus the files it names. Field shapes are the run API's (`frontend/src/lib/showcase/bundle.ts`), so the generator can copy API output as it is.

| Field | What |
|---|---|
| `format`, `version` | `"inkfield-showcase-run"`, `1`; a breaking change bumps the version |
| `id`, `title`, `recorded`, `source` | folder name, display name, day saved (`YYYY-MM-DD`), where it came from in plain words |
| `sketch` | the sketch image in the folder, metadata stripped; `null` for a drawn map |
| `cost_usd` | model spend of the real run |
| `steps[]` | one per layout version, oldest first: a `RunVersion` (version, stage, note, round, option, cost, tested) plus the `layout` and the `check` and `playtest` (with kill zones) measured on it, or `null` |
| `decisions[]` | each fix round: `round`, the recorded `question` (cards with their bot results) and the `answer` (option id or `skip`) |
| `scene` | a `Scene` whose themes name files in the folder, one `.glb` and one preview per theme (`scenes/<theme>.glb`); `null` when none was saved |

**What a bundle may hold:** only relative file names inside its folder; no absolute or home paths, keys, emails, links or fields named like a secret or a person; PNGs without text or EXIF chunks; a `.glb`'s JSON is scanned the same way. Only the files a bundle names are copied. The build and a test check this and print rule, file and JSON path only.

**The first bundle** (`digital-sample`) comes from committed fixtures, not a saved app run: the digital sample's layout, its rule check (the real rules, run on the layout) and its first playtest (from the fixture) (`backend/scripts/make_showcase_bundle.py`). It has one step, no decisions (the fix-round fixture is stub data, never checked against this map, so it can't be called recorded) and no scene (no `.glb` is committed; the scene stage needs Blender). The generator from saved runs replaces it.
