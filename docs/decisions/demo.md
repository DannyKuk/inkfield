# The demo: a saved run, step by step

**Decided 2026-12-08 (#822), with the user.** The public demo steps through a saved run the way the app works: the photo, the reader's questions, Check, Playtest, the fix rounds and the scene. In fix round 1 the visitor picks any card or Skip, and each choice leads to its own saved path. Deployment: [docker.md](docker.md#the-public-demo).

## What it shows

- **Two sketches, both from the photo** with a real Read step: the paper sketch (`docs/samples/paper-sketch.png`) and the whiteboard photo. The planted "X near B" map and the whiteboard run with canned sample cards are gone.
- **Every round-1 choice is a path.** One path per card plus Skip. A round with one card gives two paths; the run is not asked again for more cards.
- **After round 1 the path is fixed.** Later rounds show all their cards, but only the saved card's Approve works; the others say "In the full app you could choose here too." Openings has one path (the openings stay open).
- **The reader's questions.** The saved answer is picked; another one can be clicked and says "In the full app this changes the map. The demo goes on with …". Send goes on either way.
- **Buttons.** Next and Back in a bar under the stage strip (on top of the dialog while one is open). Next waits at round 1 until a card or Skip is picked; Back to round 1 undoes the choice. Stop fixing is hidden, Edit map is disabled with its reason in visible text, and Watch a round plays saved frames. The header's link back is "Saved runs", not "New map". The end of a path offers the other choices and another sketch.

## How it works

- **Static files, no backend.** `backend/scripts/make_demo_paths.py` writes `demo/seed/<sketch>/<choice>.json`: the run's events, its stage rows and versions, a cut point per step with the map version, check and playtest current then, the saved answer of each question, every version's check, playtest and watchable rounds with their frames, each card's preview barriers, and the scene. The `.glb` files sit beside it; the sketch picture once per sketch. The scene previews are not shipped: the app never shows them.
- **The app's own run page.** In the demo `createApi()` reads these files and `useRunEvents` takes the step's events from a small store, so the timeline, Plan, Bots, Round history and the cards are the live components. A write is refused in the browser before any request. Going back remounts the run view, since its hooks only ever add events.
- **Tests.** `frontend/src/lib/demo-steps.test.ts` covers path selection (Next stops at round 1, each choice opens its path, Back undoes it, later answers follow the saved path); `components/demo.test.tsx` clicks a path through and checks that nothing but `GET /demo/…` is fetched; `backend/tests/test_demo_seed.py` checks that every round-1 choice of both sketches has a path, that each ends in its scene with its `.glb` files, that a sketch's paths share their round-1 question, and that every recording the demo was made with is still kept (`demo/seed/keys.txt`). `scripts/walk_demo.py` clicks every path in the built image and fails on any write or request off the demo's origin.

## How the paths were recorded

One run per path, each from the photo, in `record_missing` mode with real bots and Blender. The run up to round 1 is deterministic, so round 1 is paid once per sketch and the forks replay it; the script stops if a fork's round-1 question differs. The script sums the new recordings' cost in `demo/seed/spend.json` and stops its server before the total passes $0.50 (the user's cap). The reader's answers: "Just the letter" for every letter, and "Outside the map" on the paper sketch. Later rounds take the first card, or Skip when a round has none; Openings is skipped.

**What it cost: $0.0586 of live Luna calls, 75 new recordings, no Jev call** (`demo/seed/spend.json`; the estimate was about $0.06):

| Path | Round 1 | New recordings | Cost |
|---|---|---|---|
| Paper sketch, card 1 (move both spawns) | recorded here | 33 | $0.0256 |
| Paper sketch, Skip | replayed | 30 | $0.0255 |
| Whiteboard photo, Skip | recorded here | 12 | $0.0075 |

**Fewer choices than hoped.** The paper sketch's round 1 offers one card, so it has two paths. The whiteboard photo's round 1 finds no safe change (no card), so it has one path and Skip is its only way on; its later rounds still bring a card each. The runs were not asked again for more cards: that costs money and shows something the app would not.

The recordings stay in `backend/tests/fixtures/recorded`. A change to the prompts, rules or bots makes the paths stale; recording them again costs about the same.
