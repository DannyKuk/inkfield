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

**Inkfield** (the user, 2026-11-29). It is the product's name in the app, README, showcase, video and logo (#361). The repo keeps its name `map-prototyper`: a rename touches the board script and doc links for no gain to users, and GitHub would redirect the old URLs anyway.

# Branding: colour and type

Decided in #362 (part of #84). All tokens live in `frontend/src/app/globals.css`.

## Palette

- **Paper and ink.** The background is a warm off-white (like a sketch pad), text is a very dark blue-violet ink. Dark mode is the same ink, deep, with paper-coloured text.
- **One accent: ink indigo** (hue 275). Buttons, focus rings and the logo use it. It sits away from the colours that carry meaning in the map: red (must-rule broken), amber (should-rule), sky (spawn A), orange (spawn B), emerald (objective). No brand colour is red, amber, green or orange, so a status never looks like decoration.
- **On the map**, two more tokens carry the app's own overlays, so they never share the wall ink's hue (275): `--zone` (purple, hue 312) for kill zones and `--change` (magenta, hue 340) for the change highlight on the fix-round cards. Contrast, checked by the test: a wall over the busiest zone cell (opacity 0.8) 4.7 light, 4.9 dark; the change stroke against the wall ink 3.9 / 3.6, the map 4.2 / 3.9, the page 4.3 / 4.5. The wall stays drawn on top of a highlighted wall, and the highlight is at least twice the wall's width on any map size.
- **Letters on the map:** the must-rule number is `background` on `destructive` (5.9 light, 6.6 dark); the A, B, X letters are `background` on spawn A/B and objective fills: the 700 shades in light mode, the 500 shades in dark (all 5.0 to 7.5). The ground tint in the outside question uses `should`.
- **3D hints** sit on a `background/90` chip, since the sky follows the scene, not the theme.
- The status colours themselves are unchanged. `--destructive` is darker in light mode so red text passes AA on paper.

| Token | Light | Dark |
|---|---|---|
| background | `#fcfaf6` | `#11131d` |
| foreground | `#16192b` | `#f1eee9` |
| card | `#fffdfa` | `#191c29` |
| primary | `#33379b` | `#a3b2fe` |
| muted-foreground | `#595d6c` | `#a6aabb` |
| destructive | `#c2181d` | `#ff696d` |
| ring | `#5965cd` | `#6977d3` |

## Contrast (WCAG 2.x, AA = 4.5 for text, 3 for UI parts)

| Pair | Light | Dark |
|---|---|---|
| foreground on background | 16.7 | 16.0 |
| foreground on card | 17.1 | 14.6 |
| muted-foreground on background | 6.3 | 8.0 |
| muted-foreground on muted | 5.8 | 6.3 |
| primary-foreground on primary (button) | 9.3 | 9.0 |
| accent-foreground on accent | 13.3 | 11.1 |
| destructive on background (text) | 5.9 | 6.6 |
| primary on background (links, icons) | 9.3 | 9.1 |
| ring on background (focus, needs 3) | 4.8 | 4.6 |
| should-rule mark on background (needs 3) | 3.1 | 8.7 |

The should-rule mark on the map (outline, badge, legend) uses the `should` token: Tailwind's amber-600 in light mode (3.1 on paper; amber-500 was 2.1) and amber-500 in dark mode (8.7). It stays amber and distinct from the must-rule red and spawn B's orange (700 in light, 500 in dark). Card and input borders are quiet (1.4 to 1.6), like the shadcn defaults.

## Type

- **Headings: Bricolage Grotesque** (Google font via `next/font`). It has some character at heading sizes without being loud, and is free and variable. It is used for `h1` to `h3` and shadcn's `font-heading` (card and dialog titles).
- **Body: Geist Sans, code: Geist Mono**, kept from the template: they read well at the small sizes the editor and rule badges need.

`src/app/globals.contrast.test.ts` reads these tokens and fails if a key pair drops below AA, so the table cannot go stale silently.

# Branding: logo and icon

Decided in #361 (part of #84).

- **Idea:** a sketch of a map becomes the mark: a slightly crooked outline (the drawn arena), one L-shaped wall and an X (the objective), in paper colour on an ink-indigo tile. It is what the user draws, so it says "your ink becomes the field" without words. It stays readable at 16 px.
- **Files:** `frontend/public/logo-light.svg` and `logo-dark.svg` (literal palette colours, for README, showcase and video); `frontend/src/app/icon.svg` is the favicon and switches colours with the browser theme; `favicon.ico` (16, 32 and 48 px, light) is the fallback for browsers that ask for it.
- **In the app:** `LogoMark` in `frontend/src/components/logo.tsx` is an inline copy that uses the theme tokens (`primary`, `primary-foreground`), so it follows the light/dark switch. The header shows the mark and the word Inkfield in the heading font.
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
