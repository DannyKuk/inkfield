# UI wireframes (low-fi)

> **Redesign target (#466, 2026-12-03):** every screen in the chosen Ink studio look, light and dark, with its states: [`docs/mockups/466-screens.html`](mockups/466-screens.html) (open in a browser). The low-fi wireframes below still describe the behaviour; where they differ on layout, the mockups and [Redesign decisions](#redesign-decisions-2026-12-03-466) win.

Low-fi wireframes of the main flow that the app tickets (#76–#80) build against. shadcn/ui defaults, no branding yet (#84). Fix-round approval cards (#16) and the editor (#17) are screens 6 and 7 below.

## Flow

```mermaid
flowchart LR
  S[Start<br/>upload or sample] --> R[Run view<br/>stages run live]
  S -->|Draw a map| W[Draw page<br/>blank editor]
  W -->|Save| R
  R -->|graph asks| Q[Question dialog<br/>letter or block/room]
  Q -->|answer| R
  R --> M[2D map<br/>rule results, playtest]
  M -.-> F[Fix rounds<br/>approval cards]
  F -.-> M
  M --> D[3D view<br/>walk, theme]
```

## Screens

| # | Screen | Route | Ticket |
|---|---|---|---|
| 1 | Upload and sample picker | `/` | #76 |
| 2 | Stage timeline | `/runs/[id]`, top strip | #77 |
| 3 | Question dialog | `/runs/[id]`, modal | #78 |
| 4 | 2D map with rule results | `/runs/[id]`, left panel | #79 |
| 5 | 3D viewer | `/runs/[id]`, right panel | #80 |
| 6 | Fix-round approval cards | `/runs/[id]`, bottom strip | #16 |
| 7 | Map editor | `/runs/[id]`, replaces the 2D map panel; `/draw`, a blank map with no run | #17 |

**Decisions**
- Three routes only: a start page, a draw page (the editor on a blank map, no run yet) and one run view per run. The run view fills in as stages finish (no page per stage); the run id in the URL makes it safe to reload.
- Questions are a modal dialog, because the run is paused until the user answers.
- 2D and 3D sit side by side on wide screens and become Tabs below `md`.
- No free-text field anywhere (design §8): letters, themes and answers are buttons.

**Components:** #35 installs Button, Card, Dialog, Tabs, Tooltip. The app tickets add as needed: Badge, Progress, Alert, Skeleton, Separator, ScrollArea, Toggle, ToggleGroup, Input, Sonner. shadcn has no stepper or dropzone; both are built from the parts named below.

## Run view (where screens 2–7 sit)

The app shell from #36, filled in.

```
+--------------------------------------------------------------------+
| Inkfield                               [ New map ]  [ Light/Dark ] |
+--------------------------------------------------------------------+
| (2) Stage timeline                                                 |
+---------------------------------+----------------------------------+
| (4) 2D map + rule results       | (5) 3D viewer                    |
|                                 |                                  |
+---------------------------------+----------------------------------+
| (6) Round history (screen 6; the cards open as a dialog)           |
+--------------------------------------------------------------------+
  (3) Question dialog opens on top when the graph asks.
```

**How the shell is built (#36)**
- `AppShell` (`frontend/src/components/app-shell.tsx`) holds header, `StageTimeline` placeholder, the 2D and 3D panels and the fix-rounds strip. Later tickets fill the panels. `/` is the start page (`StartPage`); `/runs/[id]` renders `RunView`, which follows the run's events and passes the timeline to `AppShell`.
- Each panel exists once. From `md` up they sit side by side; below `md` Tabs choose which one is shown (the other is hidden with CSS, so a 3D canvas is never mounted twice).
- **Dialog titles:** `DialogTitle` uses `leading-snug` instead of shadcn's `leading-none`, so a long question or label that wraps keeps readable line spacing.
- **Dark mode:** a `dark` class on `<html>`, the shadcn convention. A tiny script in `<head>` (`src/lib/theme.ts`) sets it before first paint from the saved choice, else the system setting; the header button toggles it and saves the choice in `localStorage`. No theme library: it is about 20 lines and avoids React 19 script warnings.
- **3D loading (#37):** `three-panel.tsx` is a client component that loads the viewer (`three-viewer.tsx`, with `three-scene.tsx`: react-three-fiber `Canvas` + drei controls) with `next/dynamic` and `ssr: false`, so three.js never runs on the server and stays out of the first bundle. An error boundary shows "3D view unavailable" in this panel only if WebGL cannot start. jsdom has no WebGL: tests mock `Canvas` and only check that the panel loads and mounts it.
- **Redesign (#469), the shell:** the 3D model fills the run view from the header down, in its own layer, and the stage strip, the plan and rules and the bots float over it as paper sheets (`Sheet` in `sheet.tsx`; #651 moved the strip out of its own band). The strip sits in the middle column, top centre; the model's toolbar keeps to the two sides of it (a `--strip-w` gap) and wraps there, and the sheets start below the toolbar. The stage details open under the strip, within the middle column between the sheets. `AppShell` slots: `timeline`, `viewer`, `plan`, `bots`, `history`, `tray` and `takeover`. A `tray` (the working fix round, or the pill of a hidden round) floats at the bottom centre of the model; the model never makes room for it ([#583](#run-view-the-map-stays-big-583-586)). A `takeover` (the editor) replaces everything under the stage strip; the rest stays mounted, hidden, so the picked rule and the model's camera are kept. The editing state lives in `RunView` (the plan's Edit map calls up into it). From 1100 px (`wide:`) the sheets float; below, everything stacks in reading order: stages, model, tray, plan and rules, bots, history. Without WebGL 2 (`lib/webgl.ts`, asked once; three.js refuses WebGL 1) the model is never mounted; the plan takes its place, large, with a note that 3D needs WebGL. This replaces the side-by-side 2D/3D panels and their tabs.

## 1. Upload and sample picker (#76)

Purpose: start a run from a photo of a sketch or one of the two samples. The sketch below is the first version; the current layout is in "Start and draw pages (#468)".

```
+--------------------------------------------------------------------+
| Inkfield                                            [ Light/Dark ] |
+--------------------------------------------------------------------+
|  Turn a sketch of a shooter map into a 3D map, playtested by bots. |
|                                                                    |
|  +- - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - +  |
|  |        Drop a photo of your sketch here, or                  |  |
|  |                [ Choose photo ]                              |  |
|  |        PNG, JPG or HEIC, up to 15 MB                         |  |
|  |        Location and camera data are removed on upload.       |  |
|  +- - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - +  |
|                                                                    |
|  Or try a sample                                                   |
|  +---------------------------+   +---------------------------+     |
|  | [thumb: whiteboard-sketch]|   | [thumb: tablet-sketch]    |     |
|  | Whiteboard sketch         |   | Tablet sketch             |     |
|  | [ Use this sample ]       |   | [ Use this sample ]       |     |
|  +---------------------------+   +---------------------------+     |
|                                                                    |
|  Or draw in the browser: [ Draw a map ]                            |
+--------------------------------------------------------------------+
```

- **Built (#76):** a sample is not a special case for the API: the app fetches `/samples/<name>.png` (byte copies of `docs/samples/`, in `frontend/public/samples/`; the whiteboard and tablet pictures are drawn by `backend/scripts/make_samples.py`, the paper and first digital sketches stay as test fixtures) and posts it like an upload, so there is no sample endpoint. The file is checked in the browser first (type by MIME or file extension, since HEIC often has no MIME type; size). "Uploading…" has a spinner, not a Progress bar: `fetch` reports no upload progress.
- **Draw a map (#347):** a Button that opens `/draw` (screen 7). It calls no server and is disabled while an upload starts.
- **Components:** Card (drop zone with a dashed border, sample cards), Input `type=file` (hidden, opened by the Button), Button, Alert, Progress.
- **Empty:** the page above (nothing chosen yet).
- **Loading:** the chosen card shows Progress "Uploading…", all buttons disabled; on success it opens `/runs/[id]`.
- **Error:** Alert under the drop zone with a bold title and one detail line that names the file and the next step: wrong type ("This file type isn't supported." / "Use a PNG, JPG or HEIC photo of your sketch. sketch.pdf is a PDF file."), over 15 MB, too many pixels, a damaged image, or "The upload didn't go through." with [ Try again ].

## 2. Stage timeline (#77)

Purpose: watch each stage happen, live from the SSE events.

```
+--------------------------------------------------------------------+
| (v) Read     (v) Check     (*) Playtest     ( ) Fix      ( ) Scene |
| 12 walls,    4 of 12       [=====>    ]     rounds                 |
| 3 covers     rules need    380 of 600                              |
| 0.4 s        work, 0.1 s   rounds                                  |
+--------------------------------------------------------------------+
 (v) done  (*) running  ( ) not started  (?) needs you  (x) failed
```

- **Components:** Badge (status per stage), Progress (running stage), Separator (connectors), Tooltip (full note and duration on hover), Button, Alert, Skeleton, Sonner. A horizontal row of these acts as the stepper; on narrow screens it scrolls sideways.
- **Built (#77):** `deriveTimeline` (`src/lib/run-stages.ts`) turns the event list into stage states, so a reload rebuilds it from the replayed stream. Fix rounds covers the graph stages `propose_fixes`, `approve` and `apply`. A question puts the running stage in "Needs you" only while it is the newest event. A stage that runs again (round 2) goes back to Running. `finished` with a status other than `done` shows "stopped", never success. The events carry only a 0 to 1 progress, so a running stage shows a percentage; the notes in the wireframe ("12 walls", "380 of 600 rounds") need data the events don't have yet. "Connection lost, reconnecting…" is a plain status line, not a Sonner toast (no extra dependency for one line).
- Stages: Read, Check, Playtest, Fix rounds, Scene. Fix rounds keeps its state when Check and Playtest run again after a fix: Running until the scene starts (Failed or Stopped if the run ends before), then Done ("2 rounds done"), or Skipped when the scene follows the playtest with no round.
- **A drawn map (#347):** a run started from `/draw` never reads, so Read shows Skipped ("Not needed, you drew the map") as soon as Check starts.
- **Waiting for you:** the stage shows (?) and a [ Answer question ] button that reopens the dialog. A pending question comes back after a reload.
- **Empty:** all five stages "not started" (the run was just created).
- **Loading:** first connect shows Skeleton blocks in place of the stages; a lost connection shows a Sonner toast "Connection lost, reconnecting…".
- **Error:** the stage shows (x), and an Alert below the timeline gives the stage's error message in plain words, with [ New map ].
- **Redesign (#469):** one ruled line in a sheet, top centre: a dot per stage (filled ink when done, a spinning ring while running, "?" when it needs you, red when failed, dashed when not started or skipped), the name, and a short pencil note in mono ("done", "63%", "needs you", "4 rounds", "not needed"). The full sentence is the tooltip and the screen-reader text. The events carry no durations, so the notes have no times. While the run waits: the line "the run waits for one answer" in ink blue and Answer question under the strip. On a phone the strip scrolls sideways. The stages are not buttons yet (#534 adds the details sheet).
- **Stage details (#534):** a finished (or skipped) stage is a button (`aria-expanded`, `aria-controls` while open) and opens a sheet under the strip (`StageDetails`): "How it works" (two lines, `howItWorks`) beside "What it found on this map", details in folds. At 1100 px and up the sheet floats over the plan and bots (the strip's section sits above them); below, it stacks under the strip. Esc or the close button closes it and puts focus back on the stage; opening does not move focus. When its stage runs again the choice is cleared (it does not come back by itself) and focus moves to the strip if it was in the panel. It sits after Fix progress in the strip's column, so it floats below Stop fixing, not over it, and it closes when the editor opens or the tray shows (Stop fixing, the round's cards): the stages stay plain while either is up, and the choice is cleared so the panel does not come back. With no approved round (Stop at round 1) the Fix rounds panel says "No round was approved." once the stage log has loaded. Results wait for the map's layout too: a loading line, or the map's error with Try again, never a verdict on missing data. No new model call: Read, Check, Playtest and Fix rounds use what the run view already fetched; Fix rounds reads the stage log again once (as the round history does) and Scene asks `GET /runs/{id}/scene`, both only when their panel opens. Failed and stopped stages do not open (their message is under the strip).
  - **Read:** wall, cover and mark counts of version 1, the layout as Read found it (`GET /runs/{id}/layout/1`, fetched when the panel opens, so later fixes or edits do not change them; the marks listed are the ones the layout holds), the questions asked while reading, or "No questions asked".
  - **Check:** the headline ("1 must rule fails, 2 suggestions not met; 8 pass."), the failing rules in plain words, the passing ones folded. A result for an older map says so.
  - **Playtest:** the verdict (same call as the Bots sheet), rounds per side and in all, the two fairness bars, kill zones and round length folded. Under the folds, Watch a round (#535, below).
  - **Fix rounds:** one line per answered round from the round history: the kind, the chosen option, its reason and cost, the rules it fixed; a skipped round gets one short line ("Rules 3 and 12 still fail.") and its full escalation folded. Rounds start over after an edit, so each entry takes the next question of its round, in order. The rules still failing at the end are folded.
  - **Scene:** the map version, the themes (the first shown first), the scene's note, and a download per theme.
  - **Kill zones in words** (only what the counts show): each kill is counted for the nearest mark (spawn A, spawn B, X); "Most kills (58%) happen closest to X." is said only for a real majority (over 50%); a plurality reads "Kills are spread out: the biggest share (40%) is closest to X."; marks with equal counts read "Kills are split between spawn A and X (50% each)."; "N% of kills happen within 8 m of X." is the bots' own share; the deadliest 2 m square is named by its centre, or "N squares tie". No kills: "No kills were recorded." Anything about wall ends or lanes needs geometry the numbers do not have, so it is not said.

## 3. Question dialog (#78)

Purpose: answer the graph's questions; the run waits until the user does. Two kinds, same dialog.

**a) Letter check** (count check found not exactly one A, B and X):

```
+------------------------------------------------------------+
| Which mark is which?                                       |
| We need exactly one A, one B and one X. Please check these.|
|                                                            |
|  +--------+   ( A )  ( B )  ( X )  ( Other )               |
|  | [crop] |   we read: A                                   |
|  +--------+                                                |
|  +--------+   ( A )  ( B )  ( X )  ( Other )               |
|  | [crop] |   we read: A                                   |
|  +--------+                                                |
|                                                            |
|  Still missing: B                       [ Send answer ]    |
+------------------------------------------------------------+
```

**b) Block or room** (rule 10: a large wall-enclosed area nobody can reach):

```
+------------------------------------------------------------+
| Is this a room or a solid block?                           |
|                                                            |
|  +------------------------------------------------------+  |
|  |  [crop of the sketch, the area outlined]             |  |
|  +------------------------------------------------------+  |
|  Nobody can walk into this area.                           |
|                                                            |
|  [ Room with a missing door ]        [ Solid block ]       |
+------------------------------------------------------------+
```

- **Built (#78):** `QuestionDialog` reads the question through `src/lib/question.ts`, which is total: a missing or wrong-typed field gives a default, never an error. The form follows the question's top-level `kind` (`letters`, `letter_wall`, `block_or_room`, `outside`); a question without one is inferred from its options, and anything else gets the plain choice form (the fix-round question until #16). The fields are those of the read stage's questions (`docs/api.md`, Question).

| Kind | Fields read | Answer sent |
|---|---|---|
| `letters` | option `id`, `image` (data URL), `read` (`A`, `B`, `X`, `other` or none), `lost`, `position` and `radius`; the question's `size_m` and `walls` for the "on the map" picture | JSON mapping every option id to `A`, `B`, `X` or `other`, exactly one each of A, B and X. The form can't send otherwise; with fewer than three marks only the stop is left. |
| `letter_wall` (#214) | question text; option `id`, `label` (the letter), `image`, `skip_keeps` | JSON mapping every option id to `letter` ([ Just the letter ]) or `keep` ([ Keep the wall ]); each pick starts as skip would leave it |
| `block_or_room` | question text; option `label`s, and `area` (`polygon` in metres, `area_m2`) and `suggestion` on the options | `block`, `room` |
| `outside` (#182) | the question text as the title ("Is the tinted ground outside the map?" if there is none); `area` on the options: `polygon` tinted amber, `walls` drawn for context, `gaps` dashed red in a ring | `outside`, `map` |
| `outside_clash` (#253) | the outside form: the title, the server's `note` under it, the region tinted and the clashing regions (`others`) outlined grey with the server's `label` (else the m² rounded); one button per option, wrapping | `outside`, `map:<i>` |
| `writing` (#722) | the question text as the title ("Is this writing a note, or part of the map?" if there is none); the hint "Everything in a thin blue box is left off the map if you pick note."; the question's `image` (the line boxed, each part a note takes out in a thin blue box, shown at its own shape, not in a fixed-ratio box); one card per option, each drawing what it does (the words greyed, or read as strokes) | `note`, `map` |
| none of these (fix round) | question text, option `label`s | an option id |

- **Skip** is offered only when the question has a `skip` id, and is worded for what it does: on letters [ None of these are right ] with the warning that the run stops; on block or room and on writing [ Leave it as drawn ]; otherwise (also outside, where it keeps the ground) [ Skip ].
- Without an `area` or `image` the block-or-room dialog shows the question text and the buttons only.
- **Reopen:** a pending question always shows an [ Answer question ] button, on the stage that waits or, if no stage owns it, in a line under the timeline. The read stage's pause (`read_question`) counts as Read.
- **Round 2:** when a stage starts again, the stages after it go back to "not started".
- **Components:** Dialog (no close on outside click), ToggleGroup (A / B / X / Other per crop, or Just the letter / Keep the wall, single choice), Button, Badge ("we read: A"), Alert, Skeleton.
- No text field: "Other" is a button, the user's drawing is not changed by an answer.
- [ Send answer ] stays disabled until all marks on the map add up to exactly one A, B and X.
- Closing the dialog (Esc) leaves the run paused; the timeline shows (?) with [ Answer question ].
- **Empty:** none; it only opens on a `question` event.
- **Loading:** after sending, buttons show a spinner and are disabled until the next event; crops load as Skeleton.
- **Error:** Alert inside the dialog: "Couldn't send your answer. Try again." The dialog stays open with the choices kept.

## 4. 2D map with rule results (#79)

Purpose: see the map as it was read and what the rules (and bots) found.

```
+---------------------------------+----------------------------------+
| Later: [Sketch] [Kill zones]    | Rules               4 need work  |
| +-----------------------------+ | +------------------------------+ |
| | ##########   ##########     | | | (!) 2 Spawns can't see       | |
| | # A . . . (2) . . . B #     | | |     each other      [must]   | |
| | #      [::]           #     | | | (!) 5 X not visible from a   | |
| | #   (5)  X      [##]  #     | | |     spawn           [must]   | |
| | ##########   ##########     | | | (i) 7 No long open crossings | |
| +-----------------------------+ | |                  [suggest]   | |
| ### wall  [::] low  [##] full   | | (v) 1 Spawns far apart  ...  | |
| A, B spawns   X objective       | +------------------------------+ |
|                                 | Bots: team A wins 52% (48-56%),  |
|                                 | swapped 49% (45-53%), 600 rounds.|
|                                 | A relative comparison, not a     |
|                                 | prediction about real players.   |
+---------------------------------+----------------------------------+
  . . . sightline   (2) rule marker
```

- Map drawn as SVG from the layout (design §5): walls, low and full cover, A, B, X. Rule markers (numbered circles) sit where the problem is, with a line for sightline rules.
- Hover a marker: Tooltip "Rule 2 (must): Spawn A sees Spawn B along this line, 34 m." Click a rule in the list: its marker is highlighted.
- Rule 12 (bots say fair) shows the win rates with their intervals and the "relative comparison" line, never a bare number.
- **Built (#79):** `MapPanel` (`map-panel.tsx`) fills the 2D panel through one `AppShell` prop; `Map2d` (`map-2d.tsx`) is the SVG, `use-run-results.ts` the fetching, `lib/map-2d.ts` the rules for where marks go.
  - **Data:** the layout comes from `GET /runs/{id}` when Read or Apply finishes (again after every fix), the rule results from `GET /runs/{id}/check` when Check finishes. Markers and the rule list show only when `check.layout_version` equals the newest `versions[].version`; after a fix the map shows the new layout with "Checking rules…" until Check runs again. A run with no layout yet (Read stopped for a question) shows the skeleton, not an error; if the refresh after a fix fails, the old map stays with an alert and Try again.
  - **Where a rule is drawn** (from its `location` points alone, no rule numbers in the app): none, listed only; one point, a badge on it; two, a dashed line with the badge on its middle; three or more, a badge on each. Only failed rules are marked. Badges that would overlap each other, a spawn or X are moved apart. Must failed is a solid red circle, a missed suggestion a dashed amber ring, so colour is not the only cue.
  - **Tooltip and keyboard:** each badge is focusable with the tooltip "Rule 2 (must): name. explanation" (same text as its accessible name). Under the map, the list shows the failing rules (must first), with the passing ones folded away; clicking a list item or a badge picks the rule (ring on its badge, thicker line).
  - **Kill zones and the bots line (#199):** the playtest result comes from `GET /runs/{id}/playtest` when Playtest finishes, and is drawn only when `playtest.layout_version` equals the newest layout version (like the rule results). Each map cell with kills is a square in the `zone` token (purple) under the walls, shaded by kills against the busiest cell (square-root scale, so quiet cells still show); the legend gets "Kill zones (darker: more kills)". Between the legend and the rules, the bots line reads "Team A wins 52.0% (48.0-56.0%), with the sides swapped 49.0% (45.0-53.0%). 600 rounds each way." (one decimal, two for a rate that would read as exactly 45 or 55, so the number never contradicts the badge) with a fair / not fair badge (the backend's `fair`) and the "relative comparison" sentence. Until the newest playtest is in, a skeleton with "Waiting for the bots…"; a failed or out-of-date playtest gets an alert like the rule check. Always on, no toggle yet.
  - **Not built here:** the sketch underlay and the kill-zone toggle; the underlay needs the stored photo.
- **Components:** Card (panel), Tooltip, Badge (must / suggest, pass / fail), ScrollArea (rule list), Skeleton, Alert. Later: Toggle for the sketch underneath and for kill zones (the underlay needs the stored photo).
- **Empty:** before Read finishes: "The map appears here once the sketch is read." A drawn map has no Read: its layout is fetched when Check starts, with "Loading the map…" until it arrives.
- **Loading:** Skeleton map while Read runs; after Read the map shows with "Checking rules…" in the list; the bots line shows Skeleton until Playtest finishes.
- **Error:** Alert in the panel: "The map couldn't be drawn" (bad layout) or "Rule check failed"; the rest of the run view keeps working.
- **Redesign (#469):** the plan is a drafting sheet, walls first and problems quiet.
  - Failed rules are small numbered rings (red for must, dashed amber for a suggestion). Only the picked rule (click a ring or its row) draws its line and a note with its value in ink blue ("rule 8: 47.6 m"); the others draw nothing more. The rule list is the sheet's lower half: a ticked or crossed box, the number in mono, the name, a MUST / SUGGEST badge, the passing rules folded ("8 rules pass").
  - Full cover is solid ink, low cover hatched, an approved fence a rail with posts at most 2.5 m apart (legend "Fence (low)" when there is one).
  - Kill zones are off by default behind a Kill zones toggle in the sheet's title row, and lighter (opacity 0.1 to 0.5, `KILL_OPACITY` in `lib/map-2d.ts`); the contrast test checks walls over the busiest cell with that value, light and dark.
  - The bots get their own sheet: "Bots say: fair / leans A / leans B / not fair" and a `FairnessBar` (`fairness-bar.tsx`) per side: 0 to 100% with the 45-55% fair band, a 50% mark, the likely range as a grey band, a dot and a word. The word follows rule 12 on the rate alone, so 54.2% (52.6-55.7%) is Fair although its range misses 50%, unless the range holds 45% or 55% in a 4000-round play: then the word is Borderline (54.2% above is one), "Bots say" reads "fair (borderline)", and the rule 12 chip on a card is marked borderline ([rule](decisions/fix-rounds.md#a-share-near-the-fair-line-says-borderline-587)). One decimal everywhere; a rate outside the band gets more decimals until the number shown is outside it too (44.999%, never 45.0% next to "Leans B"). The fix cards reuse the bar.
  - The expand button opens the plan large (a dialog: map left, rules and bots right), with Kill zones and Edit map in its title row, sharing the sheet's state.
  - Rule 3 at 0 s reads "An enemy sees spawn A right from spawn B" instead of "in only 0.0 s". The backend says it and the page shows it as sent; the recorded runs that carried the old sentence were re-recorded (#556).

## 5. 3D viewer with walk mode and theme switch (#80)

Purpose: look around and walk through the built map.

```
+--------------------------------------------------------------------+
| [ Orbit | Walk ]            Theme: [ Theme 1 | Theme 2 ]           |
| +----------------------------------------------------------------+ |
| |                                                                | |
| |                 [ three.js canvas, the run's .glb ]            | |
| |                                                                | |
| |    Walk: click to start. WASD to move, mouse to look,          | |
| |    Esc to stop.                                                | |
| +----------------------------------------------------------------+ |
|                                    [ Download .glb ] (#18, later)  |
+--------------------------------------------------------------------+
```

- **Components:** Card (panel), ToggleGroup (Orbit / Walk; theme), Button, Skeleton, Progress, Alert. Canvas from react-three-fiber + drei (#37).
- Theme names come from the scene stage (#11); the buttons show them in plain English (Industrial, Desert).
- **Empty:** before Read finishes, the empty graph-paper table with "The model appears here once the map is read." (#472)
- **Loading:** from Read on the ink model is there; while Scene runs a sheet over it says "Building the 3D scene…"; picking Industrial or Desert shows "Loading the Industrial model…" with Progress while the `.glb` downloads.
- **Error:** "The 3D scene couldn't be built" (with the reason) or "The themed scenes didn't load" with [ Try again ], over the ink model, which keeps working, as does the 2D map. "The map couldn't be loaded." (no model yet) or "The map couldn't be refreshed" (an older model on screen), each with [ Try again ].
- **Out of date:** "The themed scenes are for an earlier version of the map." when the scene was built from an older layout version than the run's newest; the ink model shows the newest.
- **Built (#80):** `ThreePanel` (`three-panel.tsx`) turns the scene stage of the events (`deriveTimeline`) into the empty, building and failed states, fetches `GET /runs/{id}/scene` and `GET /runs/{id}` once the stage is done (on load too, since the stream replays), and hands the scene to `ThreeViewer` only when its `layout_version` is the run's newest `versions[].version` (the viewer is a dynamic import, so three.js stays out of the first bundle). The scene stage builds every theme, so the themed looks come straight from the answer (`themes`) and switching downloads that theme's `.glb` once per layout version; the model on screen stays while the next one loads. The `.glb` downloads with `GLTFLoader` outside the canvas, so the Progress bar is plain DOM; the API exposes `Content-Length` to the browser for the percentage, else the bar is indeterminate. Orbit starts above the map looking in from the bottom edge. Walk starts at spawn A (the node named `spawn_a` in the file) at 1.7 m eye height facing the middle of the map, at 4 m/s, and stops at walls and cover (one ray at 0.5 m, 0.35 m body radius, each axis alone so it slides along walls; the floor and markers are not solid). It moves only while the pointer is locked; Esc unlocks and brings back the "click to start" hint. Orbit renders on demand, Walk every frame. While walking, the plan shows a fuchsia dot with a cone for where the player looks (`walker-marker.tsx`); the scene reports position and facing about 15 times a second through a small store (`lib/walker.tsx`), so only the marker redraws. The model's (x, z) is the plan's (x, y), so there is no flip. Lights are a hemisphere and one sun, and the background is the theme's `sky` colour from `GET /runs/{id}/scene` (the files carry no lights or sky).
- **Scene look (#472, Ink studio):** the look switch is **Ink / Industrial / Desert**; Ink, the default, is drawn in the browser from the layout, so it shows from Read on (decision and shapes: [scene.md](decisions/scene.md#the-ink-model-472)).
  - **Ink look:** flat fills, tops in paper (`card`) and sides a 20 % mix toward `primary`, with ink (`foreground`) edges as 1.4 px fat lines in one draw call. Each marker is a tinted disc, a pin and a lettered badge (A, B, X) that keeps its size on screen, in the 2D map's marker colours (700 light, 500 dark). Ink materials skip tone mapping so the colours are the tokens'. The canvas is transparent over the `bg-graph` table, so light mode is ink on graph paper and dark mode a blueprint; the palette is read from the CSS tokens and redrawn when the `dark` class changes.
  - **Kill zones on the model**, on by default with a Kill zones toggle (the 2D plan keeps them off by default, #469): the playtest's cells as tinted floor squares, opacity as on the 2D map, on every look; only when the playtest is for the newest layout.
  - **Chrome:** the controls float over the model as paper pieces: Orbit / Walk / Top, the look switch (Industrial and Desert shown off until the scene stage has built them), Watch the bots play once the scene is built (#889, below), and on the right Kill zones, Download .glb (themed looks only), Download layout JSON and Fullscreen. Fullscreen puts the viewer itself fullscreen; Esc or Exit fullscreen comes back; there is no button where the browser has no fullscreen (iPhone Safari). A new question leaves fullscreen, since its dialog opens outside the viewer. Top looks straight down. Orbit and Top step back on a narrow view until the map's width fits. Hints and notices are paper chips and sheets (`card`, ink edge), bottom centre and top centre.
  - **Size:** the viewer fills whatever box it gets (`h-full`, with `min-h-64` so it never collapses); the run-view shell (#469) gives it the size.
  - The scene's note ("No more rounds: rule 9 still fails…") is no longer repeated above the view; the rules sheet shows the failing rules.
  - **Left for later:** handwritten notes anchored on the model and "My sketch on the floor" in the mockup are not built here.

## 6. Fix-round approval cards (#16)

Purpose: after each fix round, pick one of 1-3 bot-checked options, skip, or stop. Nothing changes without the user's click.

```
+--------------------------------------------------------------------+
| Fix round 1 of 4: Spawns. Not fair: A wins 71% (67-75%), rule 12   |
| Rules 2 and 5 still fail.                                          |
+--------------------------------------------------------------------+
|+--------------------+ +--------------------+ +--------------------+|
|| Option 1           | | Option 2           | | Option 3           ||
|| Move spawn B       | | Move spawn B       | | Move spawn A       ||
|| [before] [after]   | | [before] [after]   | | [before] [after]   ||
|| mini maps, the     | |                    | |                    ||
|| change outlined    | |                    | |                    ||
|| Win rate           | | Win rate           | | Win rate           ||
||  A side: 52% +-4   | |  A side: 55% +-4   | |  A side: 49% +-4   ||
||  swapped: 49% +-4  | |  swapped: 51% +-4  | |  swapped: 47% +-4  ||
|| Kills near X: 38%  | | Kills near X: 31%  | | Kills near X: 45%  ||
|| Change cost: 3     | | Change cost: 2     | | Change cost: 4     ||
|| Fixes: rule 2,5,12 | | Fixes: rule 5      | | Fixes: rule 2, 12  ||
|| "B moved behind    | | "B moved out of    | | "A moved back      ||
|| the wall, out of   | | X's line of        | | from the middle,   ||
|| A's view."         | | sight."            | | spawns apart."     ||
|| [ Approve ]        | | [ Approve ]        | | [ Approve ]        ||
|+--------------------+ +--------------------+ +--------------------+|
|      [ Skip this round ]   [ Stop fixing ]                         |
+--------------------------------------------------------------------+
```

- **Components:** Card per option (Badge for cost, Tooltip on each rule id and on "change cost"), Button (Approve, Skip, Stop), Dialog (confirm Stop), Alert, Progress, Skeleton. Each option is valid for the round shown (round 1: spawn moves only). Cards sit side by side and stack below `md`.
- **Numbers:** win rate for both sides always with its interval (design §8), then kills near X, then the change cost (design §4 table: move spawn 1 + distance cost, move X 2 + distance cost, cover 3-4, walls 5-6). "Fixes" lists the real rule ids; hover shows the rule name ("Rule 5: X not visible from a spawn").
- **Mini maps:** same SVG as screen 4, small; the changed spawn, X or cover is outlined and the old position is drawn faded. Click a card to enlarge it in a Dialog.
- **Built (#237):** `FixRoundCards` (`fix-round-cards.tsx`) replaces the generic choice buttons for a `fix_round` question that carries `before`, `after`, `normal` and `swapped` on every option; the dialog is wider (`max-w-5xl`). Header "Fix round 1 of 4: Spawns", then "Rules 3 and 12 still fail." (from `failing`) and the `escalation` line in an Alert. Each card shows two maps, "Now" and "After" (`ChangeMap`, the 2D map with an overlay): the changes come from comparing `before` with `after`, not from `actions`. Now: the spot that will change is ringed dashed. After: a faded copy of the old marker, a dashed line to the new one, a solid ring; an added cover or wall is outlined, a removed one stays as a faded ghost. Numbers use the playtest wording ("Team A wins 52.0% (48.0-56.0%)", "Sides swapped ..."), the cost rounded to two decimals (2, 2.25, 2.39). Added walls are outlined at a thin width with flat ends, and the faded ghost of a removed wall is drawn only where no new wall covers it, so an opened gap stays open. A question whose layouts or numbers are missing or malformed falls back to the plain choice buttons. Rule names for the hover come from the run's rule check (one `GET /runs/{id}/check` when the cards show); rule 12 is not a check rule, so its name ("Bots say fair") is the one constant. A click on a card, or on its maps (the keyboard way), opens a Dialog with both maps large, the numbers and Approve. Skip, Stop and the problem screens are #238.
- **Built (#238):** the user decides every round, nothing is sent without a click or key.
  - **Stop fixing** (cards and progress strip) opens the Dialog "Keep the map as it is now?" ("Keep map and stop" / "Cancel", `stop-fixing-dialog.tsx`). From the cards, confirming sends `stop`; from the strip it keeps the click as described below. Cancel changes nothing.
  - **Keys** (not while typing, sending, or while the enlarged card or the Stop Dialog is open): `1`-`3` pick option n (a ring on the card) and move focus to its Approve button, so `Enter` is that button's own click. Picking never approves by itself. `S` skips the round. The hints show under the cards, on `Skip this round` and on the picked card's Approve; they are hidden below `sm`. No key for Stop, on purpose.
  - **Escalation:** the Alert (with an info icon) sits above the cards and, in the two problem states, above the problem Alert.
  - **Problem states** come from `problem`, not from an empty `options` list. "This round couldn't finish" (red Alert): Try again and Skip. "No safe change found in this round": Skip only, no Stop. The header says "The map stays as it was." in both; only `S` works there.
  - **Reload:** a pending approval comes back by itself: the events replay, and a question that is the newest event opens its dialog (cards or problem state), answered with the same `interrupt_id`. Covered by tests in `run-view.events.test.tsx`.
- **Approve:** the layout changes, the rules and the playtest re-run, and the next round starts if the goal (rules met, rule 12) is still missed. **Skip:** the round ends with no change; the agent moves on to the next round. **Stop:** Dialog "Keep the map as it is now?" ends fix rounds.
- **Escalation message** (when the cheaper rounds could not reach the goal), an Alert above the cards: one short line, the numbers behind it in a Details fold (`escalation_details`). The rounds are named Spawns, Objective, Obstacles, Structure everywhere. Rule 12 shows in the Rules list, failing, when the bots find the map unfair:

```
+--------------------------------------------------------------------+
| (i) Moving spawns and X wasn't enough: rules 5 and 12 still fail.  |
|     Round 3 may change cover: add, shrink or move cover.           |
|     > Details  (the numbers behind each rule, folded)              |
+--------------------------------------------------------------------+
```

- **Live progress while bots run:** the strip shows the round while Luna and the bots work (a model call takes 12-70 s):

```
+--------------------------------------------------------------------+
| Fix round 2 of 4: Objective                        1 of 4 rounds done |
| (v) Ideas from the agent   (*) Testing with bots   ( ) Re-test     |
|     3 ideas                    option 2 of 3,                      |
|                                400 of 600 bot rounds               |
| 40% [=========>                                                  ]|
| The options appear together when the round is done.  [Stop fixing] |
+--------------------------------------------------------------------+
```

The strip (`fix-progress.tsx`) shows from the round's first event until its question arrives, then the cards open in one step. One bar covers the whole round.

Stop fixing in the strip first asks the same confirm Dialog. It has no server call, so the app keeps the click and answers the next fix-round question with `stop` at once (its dialog does not open):

- The strip says "Stopping after this round. It still runs to its end." and shows [ Keep fixing ], which undoes the click while the round still runs.
- The click is kept per run in `sessionStorage`, so a reload does not lose it. It is cleared when the server accepts the stop answer, or on Keep fixing.
- While the stop answer is sent, the Fix rounds stage reads "Stopping", not "Needs you".
- If the answer cannot be sent, the question opens as usual. Answering it yourself cancels the kept click, so the next round runs normally.

- **Empty:** no round yet: "Fix rounds start when the rules or the bots find a problem." If the map is fair and all must rules hold: "No fixes needed." (no cards).
- **Loading:** the progress strip above; the cards appear together once the best options are re-tested on fresh seeds with sides swapped (no half-filled cards).
- **Error:** Alert "This round couldn't finish" with [ Try again ] and [ Skip this round ]; if no valid option exists: "No safe change found in this round" with [ Skip this round ]. The map stays as it was.
- A pending approval comes back after a reload (the graph is paused, same as the questions).
- **Round history (#240):** `RoundHistory` (`round-history.tsx`) under the panels lists each answered round, oldest first: "Round 2: Objective", then the chosen option with its change cost, "Skipped" or "Stopped fixing" (no change); a retry is not an entry. It is read from data the app already has: the stage log in `GET /runs/{id}` (`approve` then `apply` with a new layout version is an approval, `apply` with none is a skip, `approve` then `scene` is a stop), the layout version an approval made (its note is the option's label; it also holds the option id and change cost, and a run without them shows "cost unknown") and the round's `question` event (the kind only), so it survives a reload. After an approval the 2D map, rules and bot numbers follow the newest version (a line above the map names it) and the 3D view is built from it.
- **Extra round for rule 8 (#839):** when the goal is met but rule 8 still fails, before the Openings a plain dialog (not the cards sheet) asks "Try another fix round?": the open suggestions as a list (dashed suggestion colour, "this round doesn't aim at it" on the others), a muted line with time, cost and "it may find nothing", and the buttons "No, build the scene" (outline) and "Try another round" (primary). Yes opens the usual cards, titled "Extra round 1: Suggestions"; with no card the sheet says the map stays as it is and its button reads "Continue". The round history reads "Suggestions left open: rule 8" on No ([rule](decisions/suggestion-round.md)).
- **Openings (#260):** after the rounds, an open gap in the outline gets a card on the same component: header "Openings: show the map's edge with a low fence?", one card per gap ("Add a low fence across the 2.9 m opening at ..."), Now and After maps with the fence outlined, the bots' numbers, Approve, and "Keep the openings open" (`S`) instead of Skip; no Stop. A gap without a card is named in the Alert. The round history reads "Openings" with the fence, or "Kept open"; the timeline counts the step under Fix rounds ([rule](decisions/fix-rounds.md#a-low-fence-across-an-opening-260)).

## 7. Map editor (#17)

Purpose: draw or fix walls, cover and the A, B, X markers over the photo, with the rules checked live. Edits go back into the pipeline as a new layout.

**Way in (#17):** an [ Edit map ] button on the 2D map panel (screen 4) swaps the editor in for the panel (the editor has its own live rule list), and [ Draw a map ] on the start page (screen 1), which opens the editor on `/draw`. That page has no run: the blank map (80 × 60 m, [decisions/editor.md](decisions/editor.md#blank-map-and-missing-markers)) lives in the browser, and the first Save creates the run. It posts `POST /runs {layout}` and goes to `/runs/[id]`; a refused map (422) keeps the drawing and shows the reason. The button says [ Save ] there, not [ Save and re-check ], and Cancel goes back to the start page (after asking if there are edits). There is no approval to wait for, so the lock above never applies. The run skips Read: version 1 is the drawn map (stage `drawn`, note "Drawn"), the timeline shows Read as skipped, and the run starts at Check ([decisions/editor-runs.md](decisions/editor-runs.md#drawing-from-scratch)).

**While an approval or a question waits (#390):** [ Edit map ] is disabled and a line beside it says why ("Approve or skip the round first" for a fix round, "Approve or keep the openings open first" for the openings step, "Answer the question first" for any other question). An editor that is already open keeps its edits, but [ Save and re-check ] (and Ctrl+S) is off with the same line beside it until the question is answered; Cancel still works. After the answer, Save stays off while the run is running; if a fix was applied meanwhile, the editor says the map changed and its edits can't be saved: Cancel, then Edit map opens the new map ([editor-runs.md](decisions/editor-runs.md#an-editor-open-while-a-fix-round-is-answered-421)).

```
+--------------------------------------------------------------------+
|[Select][Wall][Cover][A][B][X][Erase] [Full|Low]| [Undo][Redo] |Photo|
|                                           | Zoom [-][100%][+]      |
+-----------------------------------------------+--------------------+
| +-------------------------------------------+ | Rules   3 need work|
| | (faded photo underneath)                  | | (!) 2 Spawns can't |
| | ##########   ##########                   | |     see each other |
| | # A . . . . . . . . B #                   | |     [must]         |
| | #      [::]        X                      | | (!) 5 X not visible|
| | ##########   ##########                   | |     from a spawn   |
| +-------------------------------------------+ | (v) 1 Spawns far.. |
| 12.4 m, 8.0 m   snap 0.5 m   80 x 60 m        | Bots: not run yet  |
+-----------------------------------------------+--------------------+
| [ Cancel ]   [ Keyboard shortcuts ? ]      [ Save and re-check ]   |
+--------------------------------------------------------------------+
```

- **Components:** ToggleGroup (tools, single choice), Button, Toggle (photo underlay on/off), Tooltip (tool name + key), Dialog (shortcuts, discard changes), Badge, ScrollArea (rule list), Alert. Canvas is SVG from the layout (design §5), same as screen 4.
- **Tools (#529):** Select (move or resize a wall end, cover or marker), Wall (click, click), Cover (click corners), A / B / X (click to place; with one already on the map the click moves it), Erase. Wall and Cover each have a **Full / Low** choice, a segmented toggle beside the tools (greyed for the other tools): Wall Full draws walls, Wall Low draws fences (a low cover with `fence`, so a side can be traced as a fence); Cover Full / Low draws a full or low cover. Positions snap to 0.5 m and are shown in metres. Snapping, joins, erasing and what gets refused: [decisions/editor.md](decisions/editor.md).
- **Photo underlay:** the stored photo, faded, lined up with the map, with an on/off switch and an opacity slider. Not shown for samples without a photo or a map drawn from scratch.
- **Left-out ink:** ink the reader did not put on the map is drawn greyed (dashed grey boxes on the canvas, not pickable or erasable), with a label on the first box of each kind: "left out: pen dots", "left out: note". Shown with or without the photo; it only displays, the layout is never changed. Data: `GET /runs/{id}/left-out` ([api](api.md#left-out-ink-get-runsidleft-out)).
- **Live rule results:** same list as screen 4 (rule ids, must / suggest), re-checked a moment after each edit (rules are code and take milliseconds). Bots are not re-run while editing; the bots line says "Not run yet" until [ Save and re-check ].
- **Busy and too big (#385):** a 503 `busy` from `POST /check` shows "The server is busy checking other maps. Trying again in a moment…" in the rules panel (the last rules stay, dimmed). One request at a time: it asks again after 1, 2, 4 and 8 s, an edit drops the waiting retry and starts over, and after the last wait it says "The server is still busy" with [ Try again ]. A map over a size limit (422 `validation_error` on walls, covers, cover corners, outside points or side length, or 413 over 1 MB) names the limit and the next step ("The map has 151 walls, and a map can have at most 150. Remove some.", "Make the map smaller." for the side limit) in the rules panel and in the failed-save alert; no [ Try again ], since only a smaller map helps. Save gets the same 422 and 413, never a 503.
- **Undo:** [ Undo ] and [ Redo ] step through edits one at a time (a drag is one step).
- **Keyboard shortcuts** (listed in a Dialog, also shown in Tooltips):

| Key | Action |
|---|---|
| V / W / C | Select / Wall / Cover |
| L / F | Low / Full for Wall or Cover (from another tool: Cover) |
| A / B / X | Place or move spawn A / spawn B / objective X |
| E | Erase |
| Delete (or Backspace) | Delete the selected item |
| Ctrl or Cmd + Z / Shift + Z | Undo / Redo |
| Space + drag, scroll | Pan, zoom |
| Esc | Cancel the current shape; with nothing in progress, deselect |
| Ctrl or Cmd + S | Save and re-check |
| ? | Show this list |

- **Empty:** a map with no walls: "Pick a tool and click on the map to start." A map from a sketch always has a layout from Read. While A, B or X is missing, Save is off with "Place A, B and X first." beside it.
- **Loading:** Skeleton while the layout and photo load; while saving, the buttons are disabled with a spinner until the re-check starts.
- **Error:** Alert "Couldn't save the map. Your edits are kept, try again." A shape that breaks the layout (wall outside the map, a marker inside a wall) is refused with a Tooltip at the cursor and not added. Cancel with unsaved edits asks "Discard your changes?".
- Saving creates a new layout version; the original reading of the sketch stays available.

**Redesigned layout (#471):** in the run view the editor takes everything under the stage strip (`EditTakeover` in AppShell's `takeover` slot; the plan, 3D model and bots stay mounted but hidden, so Cancel brings them back as they were). Three paper sheets: a tool bar (tools, A / B / X as round markers in the map colours, Full / Low, undo and redo, photo, zoom, shortcuts), the canvas with its status line, and a footer with Cancel and Save. The side panel holds the Rules sheet (its meta says "n need work · checked live", with the bots line under the list) and below it a **3D preview** sheet. **Live 3D preview (#531):** the sheet is the ink model of the draft (`buildInkModel`, same shapes and heights as the scene stage), rebuilt 150 ms after the last edit, orbit only, with the line "A quick preview of your edits. The themed scene is built when you save." Markers not placed yet are left out. The run view viewer is not touched, so Cancel leaves it as it was. `MapEditor` takes the sheet as a `preview` prop (a function gets the draft), so the draw page shows it too. It sits under the rules, so with a long rule list the column scrolls to it. The tool bar is one `role="toolbar"`; A / B / X, Wall, Cover and Erase keep their names, so keys and tests did not change. Handles on the canvas and the ghost marker letter use paper (`card`), not the page colour.

## Decided (2026-11-25, #98)

The user's answers to the open questions of screens 6 and 7. They can change when #16 and #17 are built.

1. **Where the editor lives:** in place of the 2D map panel in the run view (route unchanged), so the timeline and the 3D view stay in sight. No separate `/runs/[id]/edit` page.
2. **Approval placement:** a bottom strip in the run view, not a Dialog, so the map stays visible while choosing.
3. **Kills near X:** the share of kills within **10 m** of X. The radius lives in the rules config so it can be tuned.
4. **Skip:** ends the round and goes on to the next. The agent does not retry the same round (predictable, and it caps Luna spend).
5. **Editing during fix rounds:** not while an approval is pending. Approve or skip first, so a proposal never rests on a map that changed under it.
6. **Shortcut keys:** the editor keys in the table above stand. The approval strip gets a small set: 1–3 pick a card, Enter approves the picked card, S skips the round.
7. **Option count:** 1–3 cards per round (design §4); with only one good option the strip shows one card, not padding.
8. **Way into the editor:** Edit map button, and Draw a map on the start page. A map drawn from scratch skips the Read stage and starts at the rule checks.
9. **Capped bot test:** when an option's bot test stopped at the tick cap, its card says "Tested on only N rounds per side: the rounds ran long, so the bot test stopped early" (without N for older runs), so a short test is not read as a full one.


## Redesign decisions (2026-12-03, #466)

The user's answers on the Ink studio mockups. They replace #98 decisions 1 and 2 where they differ.

1. **Editor:** takes over the whole run view; the 3D model stays as a live preview in a side panel (#531). Replaces #98 decision 1.
2. **Fix-round cards:** a wide dialog over the dimmed model that can be hidden (changed from a docked tray in #583; the plan and rules stay mounted behind it). Each card has one map with a Now/After switch; the click-to-enlarge dialog is dropped. The Openings step leads with "Fence all openings" (#530).
3. **Watch a round (#535):** plays on the 3D ink model, fullscreen, with play, pause and speeds.
4. **Look switch:** Ink / Industrial / Desert. Ink is the model's line-drawing look, separate from the sketch theme (#458).
5. **Without WebGL:** the 2D plan becomes the run view's background, with a short note that 3D needs WebGL.
6. **Kept as drawn:** kill zones off by default on the plan (on for the model), the empty graph-paper table before Read, and the plain failure messages per kind (#532).
7. **Readable notes (#803):** handwriting (Kalam) only for a label of up to about 4 words at 14 px or larger, and for letters drawn to look like a sketch; running text and anything smaller is Geist in ink blue (`ink-text`).

## Question dialogs and the fix tray (#470)

Built from the Ink studio mockups (tabs "Questions" and "Fix rounds"); where this differs from the wireframes of screens 3 and 6 above, this wins.

- **Every question is pick, then Send.** Outside, room or block, and the plain choices show cards; nothing is sent until Send answer, and nothing is preselected (the reader's lean is only a hint). Each card draws what the answer does. The letter questions already worked this way. The skip stays a separate button.
- **Dialog header:** a small eyebrow line, the title, one quiet sentence and a rule under it (`DialogHead`), also on the Stop fixing and shortcuts dialogs. Esc or the close button hides the dialog; the run stays paused and the stage strip shows Answer question.
- **Letter or wall:** two example drawings first (just the letter, keep the wall), then each letter as a wider picture of the sketch with the letter's box drawn on it (thick magenta, white edge), the two buttons, and what the map gets. The picture is a small JPEG the server cuts round each mark (`context_image`); an older server sends only the tight cutout and that is shown instead. "Which mark is which?" shows the same wider picture for each mark. Each mark also gets a small "on the map" picture: the reading's walls with a ring at the mark. Lanes a move changes are #549.
- **Fix rounds open in a dialog over the model** ([#583](#run-view-the-map-stays-big-583-586); first built as a tray docked under the model, which shrank it). The dialog holds a sheet: title, the rules that still fail as chips (red solid for a must rule, amber dashed for a suggestion; hover for the rule's name and the check's words), the escalation line, the cards, then "Nothing on your map changes until you approve" with Skip and Stop fixing. The working round (progress) is a small card floating over the map before the cards.
- **A card** has the option's name, a Now/After switch over one map (After first), the reason in ink blue text, the rules it fixes as green chips, the win rate over both arrangements now → after ("A wins 67.2% → A wins 62.5%", counted as the rule 12 chip), the two win rates as fairness bars, then Kills near X and Change cost, each with a hover. Now shows the bots on the map as it is, After the card's re-test ([decision](decisions/fix-rounds.md#a-card-shows-now--after-over-both-arrangements-639)). The Now map draws the line of each rule the option clears (rules 2, 5 and 8: the sight line, dashed; rule 11: the two walks to X, dotted, also on a card that moves rule 11's percentage by 0.5 points without clearing the rule, with an effect line that says which walk got shorter or longer), with a caption ([decision](decisions/fix-card-lines.md)). The failing rule 12 chip says today's share ("Bots: leans A, 69.0%") and the Kills hover today's kills ("Today: 31%."). Hovering or focusing a card shows its After on the ink model above, with "After: <name>"; leaving shows Now. Clicking a card does nothing; keys stay: 1-4 pick, Enter approves the picked card, S skips.
- **The keys are global while the cards are open**, so they pause while the model has the pointer (S is walk back); a hidden dialog has no cards, so S and 1-3 do nothing then. A round's question that arrives while the editor is open opens over it, as before.
- **Nothing is drawn while no round is running:** the mockup's "not started" and "no fixes needed" lines are not drawn.
- **Round history** is a sheet: round, what it did, cost, one dashed row each.
- **Hover facts:** Kills near X is the share of kills within 8 m of X (the bot test's `NEAR_X_M`); the cost line quotes the base costs in `config/fix_rounds.toml` (a test pins the text to them). Change both texts if those numbers change.

### Watch a round (#535)

- **Entry:** under the Playtest folds, "Watch a round". It is off, with a line saying why, when the map has changed since the bots played it (the frames are of the played version) or the browser has no WebGL.
- **Fullscreen:** the button opens a layer over the page (and asks the browser for fullscreen where there is any). Esc (only the layer: the Playtest sheet under it stays), Exit fullscreen, or a question dialog opening closes it, and focus goes back to Watch a round. While it is open focus moves in (to Play), the page behind is inert and the layer is a modal dialog. The ink model fills the screen; Orbit and Top are the cameras (Walk is left out here: a round is watched, not walked; to walk among the bots, use Watch the bots play on the scene, #889, below).
- **On the model:** a puck per bot in its spawn's colour, moving between frames; a sight line for each shot, for half a second after it (a hit in the kill-zone magenta and thicker, a miss thin grey); a magenta cross where a bot fell; the fallen bot's puck goes; a trail behind each live bot (its last 2 seconds, fading into the paper). A Kill zones toggle (off at first, shown when the playtest had kills) puts the same zones as the model under the bots.
- **Sheet at the bottom:** play or pause (play at the end starts again), a timeline you can drag or move with the arrow keys (a focus ring shows on the track) with a tick per kill in the colour of the side that scored, the time, a chip per round on offer ("Seed 0 · A won", "Seed 1 swapped · B won"), the bots left per side while playing and the outcome in words at the end, and the speeds ½×, 1×, 2×, 4×. "A" and "B" are the spawn markers; in a swapped round team A starts at spawn B.
- **Log:** "This round" at the top right, a line per event up to the clock: first contact, each kill with who took it out, the end. Names are A1 to A5 and B1 to B5 in their side's colour.
- **Rounds on offer:** the first rounds of the playtest's seed won by each side (two each when the first 24 have them). The frames come from one call (`GET /runs/{id}/rounds/{round}/frames`), once per round picked; the playtest is not run again. The round is replayed from its seed, so it is one the numbers counted.
- **Long rounds:** the answer has at most 200 frames; a longer round is sampled and the player eases between frames, so the motion stays smooth.

### Watch the bots play on the scene (#889)

The same rounds, on the finished map in 3D, so they can be watched from any camera, Walk included.

- **Entry:** "Watch the bots play" in the 3D viewer's toolbar, next to the look switch, once the Scene step is done. It shows only when the bots played the version the scene was built from (and that is the newest), and not over a fix card's preview. Nothing is fetched until it is pressed. It turns into "Stop watching".
- **On the model, any look (Ink, Industrial, Desert):** a capsule per bot (0.9 m wide, 1.8 m tall, so to scale in Walk) in its spawn's colour with a dark nose for where it faces: at its target while it shoots, else along its latest move. A tinted disc under each figure makes it easy to find from Orbit and Top. A shot is a line at chest height for half a second (a hit in the kill-zone magenta and thicker, a miss thin grey); a fallen bot lies down, faded, over a magenta cross. No trails: in 3D they clutter the floor. The figures are not part of the model, so the walker walks through them and the camera framing ignores them.
- **Kill zones** are off at the start of each watch (their tint hides the figures and shots); the toggle still works then, and the map keeps its own setting for after.
- **Sheet at the bottom centre:** play or pause (play at the end starts again), a timeline to drag, the time, Next round (cycles the rounds on offer), the round's label ("Seed 2 swapped · A won", "1 of 4 · map v5"), the bots left per side and the outcome at the end, and the speeds ½×–4×. It sits above Walk's "click to start" layer, so the round can be paused or moved on before walking in; the round keeps playing while walking, and through camera and look switches.
- **Errors:** rounds of another version say so and show no figures; a round that won't load offers Try again and Next round.
- **Rendering:** the scene draws every frame while the round plays (Orbit and Top otherwise draw on demand); paused or at the end it draws only when something changes, and a seek while paused draws once.

### Start and draw pages (#468)

- **Start:** a headline and the ink model of the whiteboard sample with the photo it was drawn from (`hero-model.tsx`, the same 80 × 60 m map as the sample), then one row of ways in: drop or choose a photo, the two samples, Draw a map. On a 1440 × 900 laptop all three ways, and Draw a map in the header and the hero, are above the fold. The whole page takes a dropped file and shows a dashed frame while one is dragged over. Upload and samples start a run as before.
- **Theme button:** a click before the page has loaded its code did nothing (seen as a "first click lost", most often in dev, where the first compile reloads the page). A small listener in the theme script serves the button until it marks itself ready (`data-ready`); the two never both toggle.
- **Draw:** a new map starts with four outline walls along its edge, so the Openings step offers fences only for the sides the user erases (before, it offered a low fence along the whole edge). The editor canvas is capped to the window height (`100dvh` minus the chrome) so the 80 × 60 m map fits a 1440 × 900 window without scrolling. The header says "new map · not saved" and has Back to start, which asks first when there are edits (the same dialog as Cancel).

## Run view: the map stays big (#583, #586)

The 3D map fills the run view from the header down in every stage, and its size never changes. The stage strip (#651), the Plan, Bots and Round history sheets float over it; nothing docks beside or under it. The strip's steps card is measured (`StripContext`, its tallest height kept so a progress bar doesn't move the map) and the camera's fit keeps the map's top edge below it. The fit also keeps the whole map between the Plan and the Bots / Round history sheets: it measures their inner edges (`SidesContext`, `sideBands`), plus a gap, and centres the map in the free rectangle; stacked, fullscreen or with a sheet collapsed there is no side band. The lines under the steps (a connection note, a question) are not counted: they come and go, and can cover the map's top edge for a moment; the sheets start below the toolbar, not below the strip. Only the cards take clicks, so a drag beside or between them still orbits. From 1100 px the middle column is never narrower than the strip (30 rem), so all five steps show.

- **Waiting for a round:** a small card (`FixProgress`, 40 rem at most) floats at the bottom centre of the map, above the model's hint, with the round, the steps, a progress bar and Stop fixing. A chevron button (`aria-expanded`) minimises it to one line, "Round 2 · Testing with bots", with Stop fixing and the open button; the choice is kept per run in `sessionStorage` (default open). Below 1100 px it stacks under the map.
- **Options:** the cards open in a wide dialog (70 rem at most, 5.5 rem from the top, under the header) over the dimmed map. Header: the round, "Hide to see the map" (Esc does the same); then the failing rules, the cards in a grid, and the footer with Skip this round and Stop fixing. Hiding leaves a pill at the bottom centre ("Fix round 2 of 4: Objective, 3 options", Show options), so the user can orbit the whole map; hiding unmounts the cards, so 1-3, Enter and S do nothing meanwhile and the hover preview ends. Hovering a card still shows its After on the map behind, but the dialog covers most of the map, so each card also has Show on map: it hides the dialog and keeps that card's After on the map, and the pill then reads "Showing option N on the map" with Back to options. When the dialog hides, focus moves to the pill's button; the dialog is named by its title row. There is no separate close button: the way out of a dialog is Hide, and Skip is a footer button, so a stray click can't skip a round. The strip's "Answer question" line is not shown for a round (the pill does that job and the strip keeps its height); it stays while the editor covers the pill.
- **Sheets never cover the toolbar (#586, #603):** the toolbar wraps to more rows on narrow windows, so a fixed offset can't work. The model measures it and tells the shell (`useReportClearance`): the sheets (Plan, Bots, Round history) start below it. The Rules list in the Plan sheet is the one list beside the model, and it lights with the dots; the notes list on the model stays only in fullscreen and under 1100 px, where the sheet is not beside it. Below 1100 px nothing floats, so nothing overlaps.

## Layout scales with the screen (#584)

From 1280 px wide the root font size grows with the window, but never past what the height allows (#884). It is the smaller of a width term (16 px at 1280 wide, +0.6 px per 100 px) and a height term (15 px at 760 px tall, +0.75 px per 100 px), kept between 15 and 19 px: 1280×720 gets 15 px, a 1512×860 MacBook viewport 15.75 px, 1920×1080 about 17.4 px, and 2560×1300 the full 19 px (19 px needs a window about 1294 px tall). A wide but short window stays small. Below 1280 px wide it stays 16 px. Sizes in rem follow it: type, the start page, the dialogs, the side sheets and their widths. Type that was set in px (11 to 15.5 px in the start page, question dialogs and sheets) is now in rem so it follows. From 1280 px the question dialogs also open a step wider (42 rem) with larger crops and a larger "map gets" preview.

**Laptop dialogs (#884, #895).** "Short" means a window under 72 rem tall (1152 px at the default size: laptops and 1080p screens); the 2560×1300 monitor is tall and keeps its sizes. The "Which mark is which?" rows use smaller crops (8 rem, 9 rem from 1280 px wide; 13 rem needs a tall window and at least 1280 px of width, so a tall window narrower than that keeps 9 rem), so four marks and Send fit at 1725×996 and 1512×860; with more marks the dialog scrolls and the Send bar stays pinned. The fix-round dialog with one option lays its card out in two columns on a short window: the map (at most about half the window high) on the left, the effect line, reason (body size), numbers and bars on the right, Approve across the bottom, so it shows without scrolling. With two or more options the cards stay in columns and the dialog scrolls; Approve is reached by scrolling. On a short window the area question's picture is capped at 34% of the window height. One global rule gives buttons, toggles, choice cards and `role=button` the hand pointer (arrow when disabled) because Tailwind v4 no longer does (#885).
