// The replay panel: its files and three.js load only when the panel comes near the screen.
import type { BotRound, Replay } from "./data.ts";

const json = <T>(url: string): Promise<T> =>
  fetch(url).then((r) => {
    if (!r.ok) throw new Error(`replay data: ${r.status}`);
    return r.json() as Promise<T>;
  });

/** The bot rounds the steps name; one that fails to load is left out, and its step plays without it. */
async function loadRounds(replay: Replay, base: string): Promise<Record<string, BotRound>> {
  const files = [...new Set([...replay.steps, ...replay.choices.flatMap((c) => c.steps)].flatMap((s) => (s.kind === "playtest" && s.watch ? [s.watch] : [])))];
  const loaded = await Promise.all(files.map((file) => json<BotRound>(base + file).then((round) => [[file, round] as const], () => [])));
  return Object.fromEntries(loaded.flat());
}

async function start(root: HTMLElement): Promise<void> {
  root.dataset.replay = "loading";
  const base = new URL("replay/", document.baseURI).href;
  try {
    const [[replay, rounds], viewer, { createPanel }] = await Promise.all([
      json<Replay>(`${base}whiteboard.json`).then(async (replay) => [replay, await loadRounds(replay, base)] as const),
      import("./viewer.ts").then(
        (m) => m.createViewer,
        () => null,
      ),
      // The panel's own code, the round playback included, stays out of the first script too.
      import("./panel.ts"),
    ]);
    createPanel(root, replay, { base, createViewer: viewer, rounds });
  } catch {
    root.dataset.replay = "failed";
    root.textContent = "The saved run didn't load. Reload the page to try again.";
  }
}

export function mountReplay(root: HTMLElement): void {
  root.dataset.replay = "waiting";
  if (typeof IntersectionObserver === "undefined") {
    void start(root);
    return;
  }
  const near = new IntersectionObserver(
    (entries) => {
      if (!entries.some((e) => e.isIntersecting)) return;
      near.disconnect();
      void start(root);
    },
    { rootMargin: "200px 0px" },
  );
  near.observe(root);
}
