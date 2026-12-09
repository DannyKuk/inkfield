# Docker: one command to run the app

**Decided 2026-12-08.** `docker compose up` starts the backend (with headless Blender inside) and the frontend. Nothing else to install but Docker.

- **Two services.** `backend` (FastAPI on :8000) and `frontend` (Next.js production build on :3000). Blender is inside the backend image, not a separate worker: the app starts Blender as a local process (`runner.py`), so a worker would need a second code path.
- **Blender source.** The official Blender.org 5.3.1 Linux tarball, pinned by version and checked against its published sha256 in the Dockerfile. Blender.org ships no Linux arm64 build (only x64; macOS and Windows have arm64), and the `bpy` wheel on PyPI is x86-64 only too.
- **Architecture: amd64 everywhere in the backend image** (`FROM --platform=linux/amd64`). On an Apple Silicon Mac it runs under Docker Desktop's emulation; on an x86 machine it is native. The whole backend is amd64, not just Blender: one image, and the app calls Blender as a child process, so a mixed image would need x86 libraries inside an arm64 one. The frontend image is native.
- **Speed under emulation** (14-core M-series Mac, paper sketch): Blender builds one theme in about 25 s (1.5 s on the Mac itself, so about 17x slower; mostly the EEVEE preview in Mesa's software GL, there is no GPU in the container). A full replayed run from approval to the finished scene took about 55 s, including the bot games. On x86 Linux expect close to native speed.
- **Alternative that was measured and not taken:** Debian's own arm64 `blender` package (5.2.3, one minor version behind the app's 5.3): native, 10 s per theme, 1.4 GB. Not used: a distro package at a different version than the one the scenes are developed against.
- **Replay by default.** The backend runs with `MODEL_MODE=replay` and `FIX_ROUNDS=stub`, so no model call leaves the machine and nothing costs money; recorded answers and the stub fix cards come from `backend/tests/fixtures` (copied into the image). Fix memory is off (it needs a 2.3 GB model). To run live on purpose, set `DOCKER_MODEL_MODE=live` (and `DOCKER_FIX_ROUNDS=luna`) in `.env`: this spends money.
- **Secrets.** `.env` and `.env.*` are in `.dockerignore` (also `*.pem`, `*.key`, `secrets/`, `certificates/`) in both `.dockerignore` files. The backend image copies only named folders; the frontend build stage copies its own folder (minus the ignored files) and the final stage only `.next`, `public` and `next.config.ts`. So no key is in any image layer. Compose reads `.env` at runtime with `env_file` (optional: the app starts without it); the replay settings are set in `environment`, which wins over `.env`.
- **Data.** Runs and files live in the named volume `app-data` (`/data`), outside the image. `docker compose down -v` deletes them.
- **Ports.** Both are published on `127.0.0.1` only, so the app is not reachable from the network.
- **Evals page.** `docs/evals` is mounted read-only into the frontend container (`EVALS_PAGE_PATH=/evals/index.html`), so the top-bar Evals link works and shows the committed page.
- **API address.** The browser calls the backend at `http://localhost:8000`, baked into the frontend at build time (`NEXT_PUBLIC_API_URL` build arg). Opening the app from another machine needs a rebuild with that arg.
- **Image sizes** (uncompressed): backend 3.5 GB (Blender 1.5 GB), frontend 1.4 GB. First build about 2 minutes on a warm connection, rebuilds a few seconds when only code changed.
- **Not in CI.** The workflow is untouched; Blender and long runs stay out of it.

## No hosted demo

**Decided 2026-12-08.** The read-only hosted demo of the app (#819) was dropped for a static landing page (#848). A visitor's run starts bots and Blender on a small shared server, and the interactive step-through felt meh next to a page that shows the result. The app runs only locally with `docker compose up`; the landing page links to the repository.
