# The demo: a saved run, step by step

**Decided 2026-12-08 (#822), with the user.** The public demo steps through a saved run the way the app works: the photo, the reader's questions, Check, Playtest, the fix rounds and the scene. In one fix round, the branch round, the visitor picks any card or Skip, and each choice leads to its own saved path. Deployment: [docker.md](docker.md#the-public-demo).

## What it shows

- **Two sketches, both from the photo** with a real Read step: the paper sketch (`docs/samples/paper-sketch.png`) and the whiteboard photo. The planted "X near B" map and the whiteboard run with canned sample cards are gone.
- **The branch round is set per sketch:** the first round with a card. The paper sketch branches in round 1. The whiteboard photo's round 1 finds no safe change (no card), so it branches in round 2 (user, 2026-12-08); its round 1 is skipped on every path and says "You choose in round 2." The round is `branch_round` in `demo/seed/index.json`, and the texts name it.
- **Every choice in the branch round is a path.** One path per card plus Skip. A round with one card gives two paths; the run is not asked again for more cards.
- **After the branch round the path is fixed.** Later rounds show all their cards, but only the saved card's Approve works; the others say "In the full app you could choose here too." Openings has one path (the openings stay open).
- **The reader's questions.** The saved answer is picked; another one can be clicked and says "In the full app this changes the map. The demo goes on with …". Send goes on either way.
- **Buttons.** Next and Back in a bar under the stage strip (on top of the dialog while one is open). Next waits at the branch round until a card or Skip is picked; Back to it undoes the choice. A link to a step at or before the branch starts without a choice. If a choice's saved path can't be loaded, the bar says so and the visitor stays on the step. Stop fixing is hidden, Edit map is disabled with its reason in visible text, and Watch a round plays saved frames. The header's link back is "Saved runs", not "New map". The end of a path offers the other choices and another sketch.

## How it works

- **Static files, no backend.** `backend/scripts/make_demo_paths.py` writes `demo/seed/<sketch>/<choice>.json`: the run's events, its stage rows and versions, a cut point per step with the map version, check and playtest current then, the saved answer of each question, every version's check, playtest and watchable rounds with their frames, each card's preview barriers, and the scene. The `.glb` files sit beside it; the sketch picture once per sketch. The scene previews are not shipped: the app never shows them.
- **The app's own run page.** In the demo `createApi()` reads these files and `useRunEvents` takes the step's events from a small store, so the timeline, Plan, Bots, Round history and the cards are the live components. A write is refused in the browser before any request. Going back remounts the run view, since its hooks only ever add events.
- **Tests.** `frontend/src/lib/demo-steps.test.ts` covers path selection (Next stops at the branch round, in round 1 or 2, each choice opens its path, Back undoes it, later answers follow the saved path, the texts name the round); `components/demo.test.tsx` clicks a path through, checks a path that fails to load and a link before the branch, and that nothing but `GET /demo/…` is fetched; `backend/tests/test_demo_seed.py` checks that every branch-round choice of both sketches has a path, that each ends in its scene with its `.glb` files, that a sketch's paths share every step up to their branch question, and that every recording the demo was made with is still kept (`demo/seed/keys.txt`). `scripts/walk_demo.py` clicks every path in the built image and fails on any write or request off the demo's origin.

## How the paths were recorded

One run per path, each from the photo, in `record_missing` mode with real bots and Blender. The run up to the branch round is deterministic, so it is paid once per sketch and the forks replay it; the script stops a fork before its choice is paid for if its branch question differs or it needed a new recording on the way there. The script sums the new recordings' cost in `demo/seed/spend.json` and stops its server before the total passes $0.50 (the user's cap). The reader's answers: "Just the letter" for every letter, and "Outside the map" on the paper sketch. Rounds other than the branch take the first card, or Skip when a round has none; Openings is skipped.

**What it cost: $0.0744 of live Luna calls, 89 new recordings, no Jev call** (`demo/seed/spend.json`, cap $0.50). The first three paths were estimated at about $0.06 and cost $0.0586; round-2 Skip was estimated at about $0.01 and cost $0.0158, more than estimated because its rounds 3 and 4 asked Luna afresh.

| Path | Branch round | New recordings | Cost |
|---|---|---|---|
| Paper sketch, round 1 card 1 (move both spawns) | recorded here | 33 | $0.0256 |
| Paper sketch, round 1 Skip | replayed | 30 | $0.0255 |
| Whiteboard photo, round 2 card 1 (move X 1.7 m right and 2.2 m up) | recorded here | 12 | $0.0075 |
| Whiteboard photo, round 2 Skip | replayed | 14 | $0.0158 |

The whiteboard's card-1 path was first recorded as its "round 1 Skip" path; when the branch moved to round 2 it was exported again from its recordings at $0 (replay mode), so only round-2 Skip cost money.

**Fewer choices than hoped.** Each branch round offers one card, so each sketch has two paths. The runs were not asked again for more cards: that costs money and shows something the app would not. With four paths the seed is about 10 MB.

The recordings stay in `backend/tests/fixtures/recorded`. A change to the prompts, rules or bots makes the paths stale; recording them again costs about the same.
