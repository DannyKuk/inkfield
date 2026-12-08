# Branding: the name

Decided in #360 (part of #84). Names checked 2026-11-28 and 2026-11-29 with `gh search repos` and a web search; domains were not looked up.

## Candidates

| Name | Why | Clashes found |
|---|---|---|
| Inkfield | Your ink becomes the field; short, easy to say | 2026-11-29: an unrelated 168-star generative ink-painting repo (`ileivoivm/inkField`) and tiny repos; no game, game tool or level editor found |
| Map prototyper (keep) | Says what it does; already used everywhere | None, but generic and not memorable |
| Napkin Arena | Paper sketch in, shooter arena out; easy to say | None (0 repos, no game found) |
| Sketchground | Sketch plus playground (bots playtest it) | Small unrelated repos (a drawing board, a Danish site); no game or tool found |
| Greyline | Grey-box map stage plus a drawn line | A 98-star unrelated clock app and a few tiny repos; no game or editor found |
| Mapsmith | Forges maps; short | Clashes: a GIS AI tool (`mapsmith-ai/MapSmith`), a game-area tool (`MapSmithEE`) |
| Blockout | Level-design word for the rough 3D stage | Clashes: `wassermanproductions/blockout` (221 stars, previs tool), itch.io tools; also a generic term |

Cleanest: Napkin Arena, Sketchground, Greyline. Mapsmith and Blockout are listed to show why they were dropped.

## Choice

**Inkfield** (the user, 2026-11-29). It is the product's name in the app, README, showcase, video and logo (#361). The repo was renamed from `map-prototyper` to `inkfield` on 2026-12-08 (the user), so the launch film and the README point at a repo with the product's name. GitHub redirects the old URLs. Local names keep `map-prototyper`: the app's data folder (renaming it would hide existing runs), the test lock and the backend package.

# Branding: colour and type

Decided in #362 (part of #84); updated in #467 for the Ink studio direction (below). All tokens live in `frontend/src/app/globals.css`, written as the mockups' hex values.

## Palette

- **Ink on paper over a drafting table.** The page (`background`) is a plain cool grey table; graph-paper (`bg-graph`: `grid` every 20 px, `grid-strong` every 100 px) is only on map panels. Panels are paper sheets (`card`) with an ink edge (`foreground`) and a hard offset shadow (`shadow-sheet`, `-sm`, `-lg`), corners square (`--radius` 2 px). Text is a dark blue-violet ink; secondary text is pencil (`muted-foreground`). Dark mode is a blueprint lightbox: light ink on deep blue.
- **One accent: ink indigo** (`primary`). Buttons, focus rings, the logo and handwritten notes use it; `accent` is its pale tint for hover and selection. It sits away from the colours that carry meaning: red (must-rule broken), amber (should-rule), sky (spawn A), orange (spawn B), emerald (objective). No brand colour is red, amber, green or orange, so a status never looks like decoration.
- **Meaning tokens:** `destructive` (must), `should`, `ok` (a passing check), and their alert tints `tint-must`, `tint-should`. On the map, `--zone` (purple) for kill zones and `--change` (magenta) for the change highlight on the fix-round cards, so neither shares the wall ink's hue. `on-mark` is the letter on a spawn, objective or must badge.
- **Two shades off the mockups**, so the checks below still pass: light `should` is `#c97006` (mockup `#d97706`: 2.76 on the new grey table, 2.89 on the map), and `change` is `#c72c82` light, `#e04a92` dark (mockup `#c0267a` / `#f0559c`: 2.97 / 2.71 against the wall ink). Same hues, slightly darker or lighter.
- **The table is not paper any more.** On the 2D map, the marker halos and the should badge now fill with `card`, not `background`; other `fill-background` uses (editor handles, the ghost marker on change maps) move with their screens.
- **Should badge:** dashed amber edge with ink text, since amber text is under 4.5 on paper.
- **3D hints** sit on a paper chip (`card`, ink edge), like every sheet; the ink model itself takes its colours from the tokens (#472).

| Token | Light | Dark |
|---|---|---|
| background (table) | `#eceff3` | `#0d111c` |
| foreground (ink) | `#1a1d3a` | `#e7ebf5` |
| card, popover (sheet) | `#fbfcfd` | `#131a29` |
| muted, secondary, grid | `#e2e8ef` | `#1a2234` |
| grid-strong | `#c9d3df` | `#27324b` |
| muted-foreground (pencil) | `#5f6779` | `#9aa3ba` |
| primary, ring | `#33379b` | `#a3b2fe` |
| primary-foreground | `#ffffff` | `#10132a` |
| accent (tint) | `#e8eafb` | `#1d2546` |
| border, input (quiet line) | `#cfd6df` | `#28324a` |
| destructive | `#c2181d` | `#ff696d` |
| should | `#c97006` | `#f59e0b` |
| ok | `#047857` | `#10b981` |
| zone | `#a3329b` | `#d55bd0` |
| change | `#c72c82` | `#e04a92` |
| on-mark | `#ffffff` | `#0c0d11` |
| tint-must | `#fbe9e9` | `#33161d` |
| tint-should | `#fdf3e2` | `#2f2414` |
| scrim (dialog backdrop) | ink at 34 % | `#04060e` at 62 % |

## Contrast (WCAG 2.x, AA = 4.5 for text, 3 for UI parts)

| Pair | Light | Dark |
|---|---|---|
| foreground on background | 14.2 | 15.8 |
| foreground on card | 16.0 | 14.6 |
| foreground on muted | 13.3 | 13.3 |
| foreground on accent (hover, pressed) | 13.7 | 12.5 |
| popover-foreground on popover (dialog) | 16.0 | 14.6 |
| foreground on grid-strong (progress, needs 3) | 10.8 | 10.7 |
| card on foreground (tooltip) | 16.0 | 14.6 |
| muted-foreground on background | 4.9 | 7.5 |
| muted-foreground on card | 5.5 | 6.9 |
| muted-foreground on muted | 4.6 | 6.3 |
| muted-foreground on accent | 4.8 | 5.9 |
| primary-foreground on primary (button) | 9.7 | 9.0 |
| primary on background (links, notes) | 8.4 | 9.3 |
| primary on card | 9.5 | 8.6 |
| secondary-foreground on secondary | 13.3 | 13.3 |
| accent-foreground on accent | 13.7 | 12.5 |
| destructive on background | 5.3 | 6.7 |
| destructive on card | 5.9 | 6.2 |
| destructive on tint-must (button) | 5.2 | 5.9 |
| foreground on tint-must (alert) | 14.0 | 13.8 |
| muted-foreground on tint-must | 4.8 | 6.5 |
| foreground on tint-should (alert) | 14.9 | 12.7 |
| muted-foreground on tint-should | 5.2 | 6.0 |
| ok on card | 5.3 | 6.9 |
| ok on background | 4.8 | 7.4 |
| primary on accent (selected choice) | 8.1 | 7.4 |
| ring on background (focus, needs 3) | 8.4 | 9.3 |
| ring on card (needs 3) | 9.5 | 8.6 |
| should on background (needs 3) | 3.1 | 8.8 |
| should on card (needs 3) | 3.5 | 8.1 |
| should on tint-should (needs 3) | 3.3 | 7.1 |
| on-mark on destructive (must number) | 6.1 | 6.9 |
| on-mark on spawn A / B / objective | 5.9 / 5.2 / 5.5 | 7.0 / 6.9 / 7.7 |

**On the map** (`bg-muted/40` on a card, needs 3): a wall over the busiest kill-zone cell (opacity 0.8) 3.9 light, 3.9 dark; the zone on the map 5.5 / 5.0; the should mark on the map 3.3 / 7.8; the change stroke against the wall ink 3.2 / 3.2, the map 4.6 / 4.5, the page 4.4 / 5.0. The wall stays drawn on top of a highlighted wall, and the highlight is at least twice the wall's width on any map size. Marker fills are the 700 shades in light mode and the 500 shades in dark. Quiet borders (`border`) are 1.4 on paper, like the shadcn defaults; sheet edges use the ink.

## Type

- **Headings: Bricolage Grotesque** (Google font via `next/font`), for `h1` to `h3` and `font-heading` (card and dialog titles).
- **Body: Geist Sans, code and labels: Geist Mono**: they read well at the small sizes the editor and rule badges need. `eyebrow` is the small mono capital label (dialog eyebrows, tags).
- **Notes: Kalam** (#467), a handwriting face for the notes written over the drawings (problem notes, "you changed it", the fairness word). `hand-note` is the style: Kalam bold in the accent.

`src/app/globals.contrast.test.ts` reads these tokens and fails if a pair drops below AA, so the tables cannot go stale silently.

# Branding: logo and icon

Decided in #361 (part of #84).

- **Idea:** a sketch of a map becomes the mark: a slightly crooked outline (the drawn arena), one L-shaped wall and an X (the objective), in paper colour on an ink-indigo tile. It is what the user draws, so it says "your ink becomes the field" without words. It stays readable at 16 px.
- **Files:** `frontend/public/logo-light.svg` and `logo-dark.svg` (literal palette colours, for README, showcase and video); `frontend/src/app/icon.svg` is the favicon and switches colours with the browser theme; `favicon.ico` (16, 32 and 48 px, light) is the fallback for browsers that ask for it.
- **In the app:** `LogoMark` in `frontend/src/components/logo.tsx` is an inline copy that uses the theme tokens (`primary`, `primary-foreground`), so it follows the light/dark switch. The header shows the mark and the word Inkfield in the heading font, on the table with no rule under it.
- **Keep in sync:** the path data is in four places (the two logo files, `icon.svg`, `logo.tsx`); change all of them together.

# Branding: design direction

Decided in #465 (part of #463). Four directions were mocked (start page and run view, light and dark): A Drafting film, C Model studio, and two blends of them. B (a night-ops HUD) was dropped after the first look. The mockups are in [`docs/mockups/465-directions.html`](../mockups/465-directions.html) (open it in a browser).

## Choice

**Ink studio, the C-led blend of A and C** (the user, 2026-12-03). The 3D model fills the screen as a pen drawing on a drafting table; the plan, rules, bots and stages float over it as paper sheets. The model is the app; the ink is the style.

- **Ink on paper goes all the way**, in 3D too: the model is a line drawing with handwritten notes over the problems, the table is graph paper, panels are paper sheets with ink borders, the stages are a ruled line. Dark mode is a lightbox: light ink on deep blue, like a blueprint.
- **The themed scene** at the end switches from ink to full materials.
- **Kept:** the palette, the name and logo, and Bricolage Grotesque from the sections above.
- **shadcn/ui fit:** cards, popovers and toggles with square corners, ink borders and an offset shadow; the canvas-behind layout is custom.

## Cost and risks (L)

- A line-drawing (outline) render in three.js that stays clean while orbiting and walking.
- Handwritten notes anchored in 3D, and the bot replay on the model (#535).
- A grey-box model from the start of the run, before the Scene stage; this overlaps the live preview (#531).
- Panels that never cover what matters, and a phone layout.

The paper-model blend (A-led, cost M) was the lower-cost option; the user picked the bolder one.

## Shared parts (#467)

The shadcn/ui parts in `frontend/src/components/ui/` carry the look, so screens get it without new classes. Props and variants stay as they were; new ones are additive.

- **Card:** `variant="sheet"` (default: ink edge, offset shadow) or `"plain"` (quiet line, no shadow) for a card inside a sheet. The fix-round option cards in the dialog are plain; on hover their edge turns ink and lifts with a small shadow.
- **Button:** square; `default` solid indigo, `outline` ink edge on paper, `secondary` quiet line on paper, `ghost` tint on hover, `destructive` red edge on paper, must tint on hover. Focus is a 2 px indigo outline.
- **Badge:** square tags; adds `should` (dashed amber edge) and `ok`.
- **Alert:** ink-edged sheet; `destructive` and the new `warning` use the must and should tints with a coloured icon.
- **Dialog:** a sheet over the scrim (no blur), bold heading. **Tooltip:** ink with paper text. **Toggle:** pressed is inverted ink.
- **Header:** sits on the table; the theme button shows "Dark" or "Light".
