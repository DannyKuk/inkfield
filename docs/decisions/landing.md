# Landing page

Decided in #849 (part of #848). A static page that shows what Inkfield does, in the app's look ([branding](branding.md)).

## Setup

- **Own folder, `landing/`.** Vite + TypeScript, plain DOM, no React. It does not share code with `frontend/`, so the page and the demo image stay small. The replay panel (`landing/src/replay/`, [below](#replay-panel)) is the only part with three.js, in a chunk that loads when the panel comes near.
- **One command:** `cd landing && npm run build` writes plain files to `landing/dist/` (any static host serves them; links are relative). `npm run dev` for a local server, `npm test` for the tests.
- **Checked like the frontend:** `scripts/check.sh landing`, a `landing` job in CI, and the pre-push hook when `landing/`, `docs/README.md` or `docs/evals/` changed (the number tests read those docs). Node 26 (`landing/.nvmrc`).
- **Page = `landing/index.html` + `src/style.css`.** `{{name}}` markers in the HTML are filled at build time from `src/config.ts` (links) and `src/content.ts` (numbers); an unknown marker fails the build.
- **Look:** the app's tokens (table, ink, paper, indigo, 2 px corners, hard offset shadows). Dark mode is the blueprint palette and follows the visitor's system setting (`prefers-color-scheme`); there is no toggle, so nothing needs saving. Smooth scrolling is off under reduced motion.
- **Fonts are self-hosted:** Bricolage Grotesque (headings), Geist (text), Geist Mono (labels), Kalam (handwriting), Latin subsets only, from the `@fontsource` packages, bundled into `dist/assets/`. All four are SIL Open Font Licence 1.1; each package ships its licence file, copied to `landing/public/licenses/` (one `.txt` per family), so the repo and the built site (`dist/licenses/`) both carry the licence text. A test checks all four are in the build.
- **Film:** `landing/public/inkfield.mp4` is a web copy of the launch film (1280 wide, H.264, `faststart`, about 3 MB), with `film-poster.webp`. `<video controls preload="none">`: nothing downloads until the visitor presses play, and it plays in the page. The 1920-wide original is not in the repo. It comes right after the hero, before the replay: a minute of film explains the most, fastest.
- **Hero picture:** `hero.webp`, a screenshot of the app with a map open.

## Evals page

The landing serves the evals page at `/evals/` (#875); the "evals overview" link in "Measured, not promised" opens it in the same tab. The report links on that page still go to GitHub.

- **Where it comes from.** `docs/evals/index.html` is the one generated page (also shown in the app's iframe). Coolify builds the image from `landing/` alone, so `docs/` is not there at build time: the landing keeps a copy, `landing/evals/index.html`, built as a second Vite page (`dist/evals/index.html`, which nginx serves at `/evals/`).
- **The copy is generated, not edited.** `cd landing && npm run sync-evals` rewrites it from `docs/evals/index.html` (`src/evals-copy.ts`): the two Google Fonts links become `src/fonts.css` (the self-hosted fonts, shared with `style.css`), a small "Inkfield" link back to the landing is added at the top, and the GitHub report links get `target="_blank"` like the landing's. Commit the copy with the change to the source.
- **A test keeps it in step.** `src/test/evals-copy.test.ts` fails with "run npm run sync-evals" when the copy differs from what the sync would write, so a regenerated page can't ship stale; it also fails when the source page changes shape and the sync no longer finds what it rewrites. The pre-push hook and the CI `landing` job already run it when `docs/evals/` changes.
- **Privacy.** The page loads nothing from another origin: `build.test.ts` checks the built `evals/index.html` like the rest of the site. The report links are data in that page's script (`"href":"https://github.com/DannyKuk/inkfield/blob/main/..."`) written out as `<a href>`; the test allows exactly those values, as it does for the `href` of any link.
- **Dark mode.** The page's colours use `light-dark()` with `color-scheme: light dark`, so it follows the system setting; the app's `data-theme` attribute only overrides it and the landing never sets it. The build rewrites these for older browsers and keeps a `prefers-color-scheme` rule; a test checks that rule is in the built page.
- **nginx** answers `/evals` with a redirect to `/evals/` and `absolute_redirect off`, so the redirect carries no host or scheme and stays on https behind the host's proxy.

## Numbers

Every figure on the page is in `src/content.ts`, next to the sentence in the docs that backs it: eval cards against `docs/evals/overview.md`, the rule and round counts against `docs/README.md`. `src/test/numbers.test.ts` fails when a sentence is no longer in the docs, or when the figures on a card are not the figures of its sentences, in the same order. `src/test/build.test.ts` reads the built page and fails when it carries a number of its own, in its text or in an `alt`, `aria-label`, `title` or meta description; only the step labels 01 to 05, `3D` and each fact as often as the template places it are allowed. When the overview is regenerated and a number moves, the test says which card to change.

The "Measured, not promised" section also names the bars the overview says are missed (the rule cases, and Luna's change cost), so it is not only good news.

## Privacy

The privacy page at dkwebsite.de says this page is static files only, sets no cookies, stores nothing in the browser, loads nothing from other servers and keeps no access logs. The page keeps to that, and `src/test/build.test.ts` builds it and fails when:

- a built file (HTML, CSS, JS, SVG) names another origin, except the `href` value of an `<a>` link the visitor clicks (GitHub, the author's site); any other attribute, even on a link (`ping`, `style`), counts;
- the built JS or HTML touches `localStorage`, `sessionStorage`, `indexedDB`, `document.cookie`, `cookieStore`, the Cache API (`caches`) or `serviceWorker`.

No analytics, no CDN, no embeds. The film is a local file, not a player from another site. Access logs are a setting of the host, outside this repo: the host has to keep them off for the privacy page to be true.

## Links

Footer, as on the Bleep page: "Built by" Danny Kukic (https://dkwebsite.de), Legal notice (https://dkwebsite.de/imprint) and Privacy (https://dkwebsite.de/privacy). All three are constants in `landing/src/config.ts`.

Links to GitHub (repo, docs, eval reports) open in a new tab, so the page stays open; the author's site links open in the same tab. The header is sticky (#869): jump links land below it, and the logo scrolls to the top without a `#` in the address bar. On a phone it is one row for logo and GitHub, one for the page links.

## Not in this ticket

The replay panel (#852, [below](#replay-panel)) and its recorded files (`landing/public/replay/`, #850), and the old demo mode (#851), came in their own tickets.

## Hero

The hero shows the whiteboard photo small (17% of the app image's width, 100 to 220 px, tilted, overlapping its bottom-left corner) with a "your sketch -> Inkfield" caption (on a phone the caption wraps beside the photo and the photo sits 14 px in, so they never overlap down to 320 px), so the sketch-to-app idea reads at a glance. `landing/public/hero-photo.webp` is 480x360, 7.6 kB, made from the metadata-free `docs/samples/whiteboard-sketch.png` (the source stays untouched). To redo it:

```
cwebp -q 75 -resize 480 360 -metadata none -m 6 docs/samples/whiteboard-sketch.png -o landing/public/hero-photo.webp
```

## Replay data

The replay panel plays the whiteboard photo's saved run from static files in `landing/public/replay/` (2.6 MB, limit 3 MB). No backend, no model call. The files come from the two saved paths of the closed demo (#822: Approve and Skip in fix round 2).

| File | What |
|---|---|
| `whiteboard.json` | the whole run: maps, steps shared by both choices, then each choice's own steps and its final numbers (19 KB) |
| `bot-round.json` | the frames of one recorded bot round, the shape of the app's round frames plus `map`, `arrangement`, `team_at_spawn_a`, `team_at_spawn_b`, `winner_team` (23 KB) |
| `whiteboard.webp` | the photo as WebP (quality 82, 52 KB; the PNG was 1.4 MB, three quarters of a first visit), no metadata chunks, lazy-loaded |
| `approve-industrial.glb`, `skip-industrial.glb` | the Industrial scene of each choice's final map |

**Source and script.** `landing/replay-source/whiteboard/{option_1,skip}.json` are the saved paths cut down to what the replay reads (the run's events, stage rows, kill maps, the other rounds' frames and the photo crops inside the reader question are dropped; no number is changed). `landing/replay-source/manifest.json` pins the photo and scenes by size and hash and records the commit they came from. `backend/scripts/make_replay_data.py` has two commands:

- `cd backend && uv run python -m scripts.make_replay_data` builds `landing/public/replay/*.json` from the source. Works without the demo branch.
- `... make_replay_data import <git ref>` re-cuts the source and copies the photo and scenes from a ref that holds `demo/seed/whiteboard/`. The ref this data came from, `issue-822-interactive-demo`, was deleted on 2026-12-09, so the current files can't be re-cut; a re-import needs the paths recorded again under `demo/seed/whiteboard/`. `manifest.json` still names that branch and commit as where the files came from.

`backend/tests/test_replay_data.py` rebuilds the files and compares them byte for byte, checks each number against the source, pins the headline numbers, checks size, host paths, keys, embedded images and the photo's WebP chunks and size (under 200 KB).

**Numbers.** All are shares of decided rounds in percent, one decimal (the app's rounding). `normal` is team A's share with team A at spawn A, as drawn. `swapped` is team A's share with the sides swapped (team A at spawn B). `both` is not team A's share: it is spawn A's side over both arrangements, whichever team stood there (`spawn_a_win_rate`). A map "leans A" when `both` is above 55 and "leans B" when it is below 45. "Fair" needs all three inside 45-55 (`is_fair`). Wording follows the app: rule 12 reads "Bots: leans A, 64.2%" and the verdict "Leans A"; both get " (borderline)" when the playtest says another run could flip the result. A card's `after` is the fix search's own test of the change; a `retest` is the full playtest after Approve, so the two differ a little.

| Step | Approve path | Skip path |
|---|---|---|
| As read, playtest | leans A, 64.2% over both arrangements (normal 64.5, swapped 36.2) | same |
| Round 1 (spawns) | no safe change, skipped | same |
| Round 2 card, Move X 1.7 m right and 2.2 m up | 64.2 to 52.9 (fixes rule 12) | Skip |
| Re-test after Approve | fair (borderline): both 52.5, normal 51.8, swapped 46.8; rules 8 and 9 fail | none |
| Round 3 card, low cover 0.5 x 2.2 m | 52.5 to 50.3 (fixes rule 9) | 64.2 to 60.2 (fixes rule 9), 7.6 m from X |
| Final | fair: both 50.5, normal 50.9, swapped 50.0; 1 needs work (rule 8) | leans A: both 61.0, normal 61.3, swapped 39.3; 3 need work (rules 8, 11, 12) |
| Round 4 (structure) | none | no safe change, skipped |
| Scene | Industrial on the map with X moved and the low cover | Industrial on the map with the low cover only |

**Schema** (`schema: 1`; the TypeScript types are in `landing/src/replay/data.ts`):

- `maps`: map id to a layout as in [design.md §5](../design.md#5-layout-contract), unchanged. Ids: `as_read`, `approve_round2_move_x`, `approve_round3_add_cover`, `skip_round3_add_cover`.
- `steps` and each choice's `steps` are lists with a `kind`:
  - `photo`
  - `read_question` (`text`, `letters`, `answer`)
  - `read` (`map`)
  - `check` (`map`, `rules`, `failing`, `need_work`)
  - `playtest` (`map`, `team_a`, `verdict`, `verdict_text`, `bots`, `watch` = the round file, on the as-read map only)
  - `fix_round` (`round`, `title`, `text`, `failing`, `today`, then `card` or `no_safe_change` with `tried`; `answer` is `approve` or `skip`)
  - `retest` (`map`, `rules`, `bots`, `team_a`, `verdict`, `failing`, `need_work`)
  - `scene` (`map`, `glb`, `theme`, `sky`, `note`)
- `steps` ends at round 2's fix card, with no `answer`; the card's `map` is the map Approve gives. Each of `choices` (`approve`, `skip`) continues from there and has a `final` summary.
- A rule row is `id`, `name`, `kind` (`must` or `suggest`), `passed`, the check's own `explanation` and, when it fails, the `location` points. Rule 12 ("Bots say fair") is not a check rule: it comes as `bots` next to the numbers and counts in `failing` and `need_work`, as in the app.

**Decisions.**

- *One bot round: the as-read map's `swapped-1` round* (sides swapped, so team B stands at spawn A; 15.5 s, 6 kills; spawn A wins by elimination, so team B wins). The verdict on this map is "leans A": spawn A's side wins 64.2% of the decided rounds. The round shown should be one that side wins, so the story and the clip agree. Of the four saved rounds on the as-read map (normal-0, normal-1, swapped-0, swapped-1) spawn A wins the two swapped ones; this is the shorter. The as-read map is shared by both paths, so one round serves both. The JSON labels it: `arrangement`, `team_at_spawn_a`, `team_at_spawn_b`, `winner` (the spawn) and `winner_team`.
- *The photo and scenes are committed once*, in `public/replay/`; the source only pins their hashes. The source JSON is committed because the test must pass in CI after the demo branch is deleted.
- *Later rounds follow the saved path.* After the branch round the visitor makes no choice; round 3 on the Skip path shows its card and the saved Approve, as the demo did.
- *The reader question* keeps its text and the letters it asked about, without the photo crops.

## Replay panel

Decided in #852. The "One saved run. You make the call." section plays the whiteboard run from `public/replay/` in real 3D. The visitor's only click is the round 2 card.

**Steps** (one per saved step; the reader's question is told in the Read step, with its text, the letters it asked about and the answer):

| Shared | then Approve | then Skip |
|---|---|---|
| photo, read, check, playtest, round 1 (no safe change), round 2 card (waits) | re-test of the moved X, round 3 (low cover, approved as saved), re-test, scene | round 3 (low cover), re-test, round 4 (no safe change), scene |

Each step shows the ink model of the map its saved step names (`map`); the card shows the map as it is, and the change appears only on the step after Approve. A change (round 2's moved X, round 3's cover) is marked in the app's change colour (`--change`, magenta): a faded marker where X stood, a dashed line, a ring and a faint disc where it is now, the added cover outlined and ringed. The marks draw over the walls, so a cover behind one still shows. The `.glb` is only the last step's themed scene.

**Files.** `steps.ts` turns the JSON and a choice into steps (text, numbers, view); `player.ts` runs them on a timer; `panel.ts` is the page part (stages, text, numbers, card, buttons); `diff.ts` finds the change between two maps. `viewer.ts` and `ink.ts` hold all three.js code (a port of the app's ink model) and are only reached by a dynamic `import()`. The tests run on the first four in node and jsdom, and on `ink.ts`'s geometry (node boxes and marker positions per saved map, and the change marks per marked step); jsdom has no WebGL, so the viewer is a fake there.

**Decisions.**

- *Lazy:* the JSON, the photo and the three.js chunk (about 700 kB, 177 kB gzipped) load when the panel is within 200 px of the screen; a `.glb` loads after the choice, only the chosen one. The first load stays at the page's own script (about 2 kB gzipped; the panel's code loads with the rest since #853). On a tall window the panel sits right under the hero, so it loads at once there.
- *When it plays:* the step timer runs only while part of the panel is above the lower third of the screen and the tab is open, so a visitor still reading the hero (the panel peeking in under it) does not miss the start. Drawing stops while the panel is off screen.
- *Pace:* 5 to 14 s a step, longer for longer text. Pause and Next step for everyone (auto-advancing content needs a pause), both off at the card. Pause's label turns to Play while paused, with no `aria-pressed`, so a screen reader never says "Play, pressed".
- *Reduced motion:* no auto-rotate and no gliding after a drag; the camera never moves on its own (there are no camera tweens at all). The steps still advance: changing text is not motion, and Pause and Next step are there.
- *Focus:* when the card comes, focus goes to Approve only if focus is already inside the panel, without scrolling; with nothing focused it stays put, so a stray Space or Enter can't make the choice. After the click, or when Next step turns off at the end, it goes to the step's heading; otherwise it stays on Next step. The loading note sits outside the picture, so it is read out. The 3D view is `role="img"` with a text alternative per step that names the change; the step text and numbers are real text, and a polite live line reads each step's title. The left and right arrow keys turn the focused model.
- *Phone:* a vertical swipe on the model scrolls the page (`touch-action: pan-y`); a sideways drag turns it. Zoom and pan are off. The camera fits the drawn part of the map at every turn, so auto-rotate never cuts it off.
- *Numbers in the app's words:* "A wins 52.5% over both arrangements", then bars for "Over both arrangements", "Team A wins" and "Sides swapped" with the fair band shaded and the value before the change; headlines and bot lines are the JSON's `verdict_text` and `bots.explanation`.
- *No WebGL:* the steps, text and card still play; the view says the model needs WebGL.
- *Dark mode:* the scene uses the run's `sky` only in light mode; on the blueprint page it gets a night horizon and the app's dark industrial lights.
- *Build:* three.js tests URLs with regex literals such as `/^https?:\/\//`; a small build step writes them `\/{2}` (same match) so they don't look like links to the origin test. The test skips the XHTML namespace in three's `createElementNS` call: a name, not a request. A new test checks the first script has no three.js and no replay file.
- *Bot round:* the playtest step carries `watch` (`bot-round.json`); see below.

### Bot round on the map

Decided in #853. The Playtest step plays one recorded round on the ink model by itself, so "bots playtest it" is seen, not only told. It plays from the saved frames (the app's "Watch a round" data); nothing is simulated.

- *Which round:* round 1 with the sides swapped, on the as-read map (from `make_replay_data.py`, unchanged). Team B starts at spawn A and wins by elimination at 0:15. The round shows only on the map it was played on.
- *How it looks,* ported from the app's `round-overlay.ts`: a puck per bot in its spawn's colour (the A and B pin colours), a fading trail of the last 2 s, sight lines for 0.5 s after each shot (hits in the kill colour, misses grey), and a cross where a bot fell. The kill colour is the app's `--zone` (purple, lighter in dark mode), not the change magenta, which marks fixes. Pucks are larger than the app's (radius 1.9 m and 2.6 m tall, not 1.1 by 1.8) because the panel is a fraction of the app's fullscreen view, and a phone's even less.
- *Bots on one spot:* the recording often has several bots on the same point, so the model showed fewer pucks than the line counted. Pucks that would overlap are pushed apart for drawing only, until they barely overlap: each stays countable, and the group stays close to where it stands, so a spawn's five don't spill past its wall. A puck slides into its spread place at up to 3 m per round second, so it never jumps when bots meet or part. A seek or a reduced-motion key moment places it at once. Trails follow the drawn puck. The frames stay as saved.
- *The end:* the winners still standing get a ring in their colour. This round ends by elimination with three of the four winners on X, so most rings sit at X. A round won by holding X would also get a ring around X. Neither the text nor the model says "took X" for this round, because it didn't.
- *Words,* the app's but with the team named: "Team B, from spawn A, wins this one at 0:15: the other side is out." A setup line says which team started where ("sides swapped: team B starts at spawn A, team A at spawn B"), and a key gives each colour its spawn and team. While the round plays, the line counts bots left per spawn and changes at each kill. The numbers stay spawn A's side ("A wins N% over both arrangements").
- *Timing:* the bots stand at their spawns for 1.5 s, the round plays at 1× (15.5 s), and the outcome stays for 6 s, so the step lasts 23 s instead of its usual reading time. A round shorter than 10 s or longer than 20 s would be slowed or sped up to fit.
- *One clock:* the round's time is the time the step has played. It stops while paused, off screen or in a hidden tab, and goes on from there. This step's timer also picks up where it stopped (a text step still gets its full reading time again after a pause), so the step can't move on mid-round or wait long after the end. Next step and Play again take the round off the model and free it. Coming back starts the round from 0.
- *Reduced motion:* the bots don't glide. They jump between key moments: the start, first contact, each kill and the end, at the round's own times, with the trails and the shots of that moment. The round is the content, so it still plays, but nothing moves continuously. The camera stays still as before.
- *No WebGL:* nothing plays. The step keeps its usual reading time, and the line says at once who won and how.
- *Text alternative:* the 3D view's label adds the round in words: bots per spawn and team, losses per side, and the outcome. The outcome is read out once, in the live line, when the round ends. Kills are not announced.
- *Loading:* `bot-round.json` (23 kB) loads right after `whiteboard.json` while the three.js chunk downloads. If it fails, the step plays as before. The panel's own code is now a lazy chunk as well, so the first script is only the page and the loader.

### Failing rules marked on the map

Decided in #862. The model shows where each failing rule's problem is, as the app's 3D view does.

- *Where:* at each step that lists failing rules on the ink model. That is the Check step (its rule list) and each re-test (its "N rules need work" line). Each step uses its own saved rows, so after a change the marks are the changed map's own: after Approve, round 2's re-test has rules 9 and 8 and round 3's re-test has rule 8. After Skip, round 3's re-test has rules 8 and 11. The bots' rule has no place, so it gets no mark. Other steps have no marks. The scene is the themed `.glb`, not the ink model, so it has none either.
- *How,* the app's: a numbered dot per place (solid red ring for a must, dashed amber for a suggestion), placed by the app's rule. One point gets a dot on it. Two points get a dashed line between them with the dot on its middle; the line is the 2D map's, added here because rule 8's two points are a sightline. Three or more points get a dot each. Dots that would overlap are moved apart inside the map, by the room a dot takes in the app's view. The dots are page elements over the canvas, moved with the model every frame, as in the app. The lines draw over the walls, like the change marks.
- *Key:* the Check list puts the same numbered dot before each rule's name. A re-test, which names its rules only in a sentence, gets a line "Marked on the model:" with the dots and names.
- *Text alternative:* the 3D view's label names each marked rule, its kind and how many places it has. Without WebGL there are no dots, so neither the label nor the text mentions them.
- *From the data only:* the places are the `location` points on the saved rule rows; nothing is worked out again on the page.

## Deploy

The page ships as one nginx image (`landing/Dockerfile`), built by Coolify from `main`, like Bleep's site. Deploys are by hand (Redeploy in Coolify), not on every push, since the page rarely changes. It has no compose file, since there is nothing else to run. nginx keeps no access log and hides its version, and answers `/healthz` for the image's health check (#871). Hashed `/assets/` files are cached for a year, and text, JSON and `.glb` are gzipped (the Industrial scene goes from about 600 kB to 63 kB). Steps: `docs/setup.md`, "Landing page (deploy)".
