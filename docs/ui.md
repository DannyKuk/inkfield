# UI wireframes (low-fi)

Low-fi wireframes of the main flow that the app tickets (#76–#80) build against. shadcn/ui defaults, no branding yet (#84). Fix-round approval cards and the editor come in #83.

## Flow

```mermaid
flowchart LR
  S[Start<br/>upload or sample] --> R[Run view<br/>stages run live]
  R -->|graph asks| Q[Question dialog<br/>letter or block/room]
  Q -->|answer| R
  R --> M[2D map<br/>rule results, playtest]
  M -.-> F[Fix rounds<br/>approval cards, later]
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

**Decisions**
- Two routes only: a start page and one run view per run. The run view fills in as stages finish (no page per stage); the run id in the URL makes it safe to reload.
- Questions are a modal dialog, because the run is paused until the user answers.
- 2D and 3D sit side by side on wide screens and become Tabs below `md`.
- No free-text field anywhere (design §8): letters, themes and answers are buttons.

**Components:** #35 installs Button, Card, Dialog, Tabs, Tooltip. The app tickets add as needed: Badge, Progress, Alert, Skeleton, Separator, ScrollArea, Toggle, ToggleGroup, Input, Sonner. shadcn has no stepper or dropzone; both are built from the parts named below.

## Run view (where screens 2–5 sit)

The app shell from #36, filled in.

```
+--------------------------------------------------------------------+
| Map prototyper                         [ New map ]  [ Light/Dark ] |
+--------------------------------------------------------------------+
| (2) Stage timeline                                                 |
+---------------------------------+----------------------------------+
| (4) 2D map + rule results       | (5) 3D viewer                    |
|                                 |                                  |
+---------------------------------+----------------------------------+
| [ Fix rounds: approval cards go here, #83 ]                        |
+--------------------------------------------------------------------+
  (3) Question dialog opens on top when the graph asks.
```

**How the shell is built (#36)**
- `AppShell` (`frontend/src/components/app-shell.tsx`) holds header, `StageTimeline` placeholder, the 2D and 3D panels and the fix-rounds strip. Later tickets fill the panels; the page route stays `/` until #76 adds the run route.
- Each panel exists once. From `md` up they sit side by side; below `md` Tabs choose which one is shown (the other is hidden with CSS, so a 3D canvas is never mounted twice).
- **Dark mode:** a `dark` class on `<html>`, the shadcn convention. A tiny script in `<head>` (`src/lib/theme.ts`) sets it before first paint from the saved choice, else the system setting; the header button toggles it and saves the choice in `localStorage`. No theme library: it is about 20 lines and avoids React 19 script warnings.
- **3D loading (#37):** `three-panel.tsx` is a client component that loads `three-scene.tsx` (react-three-fiber `Canvas` + drei `OrbitControls`) with `next/dynamic` and `ssr: false`, so three.js never runs on the server and stays out of the first bundle. The scene is a test scene (ground, a wall box, a cover box, a light) until #80; it renders on demand (`frameloop="demand"`), not every frame. An error boundary shows "3D view unavailable" in this panel only if WebGL cannot start. jsdom has no WebGL: tests mock `Canvas` and only check that the panel loads and mounts it.

## 1. Upload and sample picker (#76)

Purpose: start a run from a photo of a sketch or one of the two samples.

```
+--------------------------------------------------------------------+
| Map prototyper                                      [ Light/Dark ] |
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
|  | [thumb: paper-sketch.png] |   | [thumb: digital-sketch]   |     |
|  | Paper sketch              |   | Digital sketch            |     |
|  | [ Use this sample ]       |   | [ Use this sample ]       |     |
|  +---------------------------+   +---------------------------+     |
|                                                                    |
|  Draw in the browser: comes with the editor (#17).                 |
+--------------------------------------------------------------------+
```

- **Components:** Card (drop zone with a dashed border, sample cards), Input `type=file` (hidden, opened by the Button), Button, Alert, Progress.
- **Empty:** the page above (nothing chosen yet).
- **Loading:** the chosen card shows Progress "Uploading…", all buttons disabled; on success it opens `/runs/[id]`.
- **Error:** Alert under the drop zone: "This file type isn't supported (PNG, JPG or HEIC)", "The file is larger than 15 MB", or "Upload failed. Check the connection and try again." with [ Try again ].

## 2. Stage timeline (#77)

Purpose: watch each stage happen, live from the SSE events.

```
+--------------------------------------------------------------------+
| (v) Read     (v) Check     (*) Playtest     ( ) Fix      ( ) Scene |
| 12 walls,    4 of 12       [=====>    ]     rounds                 |
| 3 covers     rules need    380 of 600       coming                 |
| 0.4 s        work, 0.1 s   rounds           in M2                  |
+--------------------------------------------------------------------+
 (v) done  (*) running  ( ) not started  (?) needs you  (x) failed
```

- **Components:** Badge (status per stage), Progress (running stage), Separator (connectors), Tooltip (full note and duration on hover), Button, Alert, Skeleton, Sonner. A horizontal row of these acts as the stepper; on narrow screens it scrolls sideways.
- Stages: Read, Check, Playtest, Fix rounds (greyed with "coming in M2" until #16), Scene.
- **Waiting for you:** the stage shows (?) and a [ Answer question ] button that reopens the dialog. A pending question comes back after a reload.
- **Empty:** all five stages "not started" (the run was just created).
- **Loading:** first connect shows Skeleton blocks in place of the stages; a lost connection shows a Sonner toast "Connection lost, reconnecting…".
- **Error:** the stage shows (x), and an Alert below the timeline gives the stage's error message in plain words, with [ New map ].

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

- **Components:** Dialog (no close on outside click), ToggleGroup (A / B / X / Other per crop, single choice), Button, Badge ("we read: A"), Alert, Skeleton.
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
| Later: [Sketch]  [Kill zones]   | Rules               4 need work  |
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
- **Components:** Card (panel), Tooltip, Badge (must / suggest, pass / fail), ScrollArea (rule list), Skeleton, Alert. Later: Toggle for the sketch underneath and kill zones (not in #79; needs the stored photo and kill-zone data from the API).
- **Empty:** before Read finishes: "The map appears here once the sketch is read."
- **Loading:** Skeleton map while Read runs; after Read the map shows with "Checking rules…" in the list; the bots line shows Skeleton until Playtest finishes.
- **Error:** Alert in the panel: "The map couldn't be drawn" (bad layout) or "Rule check failed"; the rest of the run view keeps working.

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
- Theme names come from the scene stage (#11); "Theme 1 / 2" are placeholders.
- **Empty:** before Scene finishes: "The 3D map appears when the scene is built."
- **Loading:** Skeleton with "Building the 3D scene…" while Scene runs; then "Loading model…" with Progress while the `.glb` downloads.
- **Error:** Alert: "The 3D scene couldn't be built" (Scene stage failed) or "The model didn't load" with [ Try again ]; the 2D map still works.

## Fix-round approval cards

Placeholder: wireframes come in #83.

## Editor

Placeholder: wireframes come in #83.
