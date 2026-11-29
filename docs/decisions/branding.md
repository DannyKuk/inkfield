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

# Branding: logo and icon

Decided in #361 (part of #84).

- **Idea:** a sketch of a map becomes the mark: a slightly crooked outline (the drawn arena), one L-shaped wall and an X (the objective), in paper colour on an ink-indigo tile. It is what the user draws, so it says "your ink becomes the field" without words. It stays readable at 16 px.
- **Files:** `frontend/public/logo-light.svg` and `logo-dark.svg` (literal palette colours, for README, showcase and video); `frontend/src/app/icon.svg` is the favicon and switches colours with the browser theme; `favicon.ico` (16, 32 and 48 px, light) is the fallback for browsers that ask for it.
- **In the app:** `LogoMark` in `frontend/src/components/logo.tsx` is an inline copy that uses the theme tokens (`primary`, `primary-foreground`), so it follows the light/dark switch. The header shows the mark and the word Inkfield in the heading font.
- **Keep in sync:** the path data is in four places (the two logo files, `icon.svg`, `logo.tsx`); change all of them together.
