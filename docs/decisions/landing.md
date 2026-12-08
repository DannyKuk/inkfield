# Landing page

Decided in #849 (part of #848). A static page that shows what Inkfield does, in the app's look ([branding](branding.md)).

## Setup

- **Own folder, `landing/`.** Vite + TypeScript, plain DOM, no React. It does not share code with `frontend/`, so the page and the demo image stay small. three.js is added by the replay ticket (#852); `landing/src/replay/` is the seam (`mountReplay(root)`, a stub that leaves `#replay-root` empty).
- **One command:** `cd landing && npm run build` writes plain files to `landing/dist/` (any static host serves them; links are relative). `npm run dev` for a local server, `npm test` for the tests.
- **Checked like the frontend:** `scripts/check.sh landing`, a `landing` job in CI, and the pre-push hook when `landing/`, `docs/README.md` or `docs/evals/` changed (the number tests read those docs). Node 26 (`landing/.nvmrc`).
- **Page = `landing/index.html` + `src/style.css`.** `{{name}}` markers in the HTML are filled at build time from `src/config.ts` (links) and `src/content.ts` (numbers); an unknown marker fails the build.
- **Look:** the app's tokens (table, ink, paper, indigo, 2 px corners, hard offset shadows). Dark mode is the blueprint palette and follows the visitor's system setting (`prefers-color-scheme`); there is no toggle, so nothing needs saving. Smooth scrolling is off under reduced motion.
- **Fonts are self-hosted:** Bricolage Grotesque (headings), Geist (text), Geist Mono (labels), Kalam (handwriting), Latin subsets only, from the `@fontsource` packages, bundled into `dist/assets/`. All four are SIL Open Font Licence 1.1; each package ships its licence file, copied to `landing/public/licenses/` (one `.txt` per family), so the repo and the built site (`dist/licenses/`) both carry the licence text. A test checks all four are in the build.
- **Film:** `landing/public/inkfield.mp4` is a web copy of the launch film (1280 wide, H.264, `faststart`, about 3 MB), with `film-poster.webp`. `<video controls preload="none">`: nothing downloads until the visitor presses play, and it plays in the page. The 1920-wide original is not in the repo.
- **Hero picture:** `hero.webp`, a screenshot of the app with a map open.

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

## Not in this ticket

The replay panel itself (#852) and its recorded files (`landing/public/replay/`, #850), and the old demo mode (#851).
