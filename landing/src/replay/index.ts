// The replay panel: its files and three.js load only when the panel comes near the screen.
import type { Replay } from "./data.ts";
import { createPanel } from "./panel.ts";

async function start(root: HTMLElement): Promise<void> {
  root.dataset.replay = "loading";
  const base = new URL("replay/", document.baseURI).href;
  try {
    const [replay, viewer] = await Promise.all([
      fetch(`${base}whiteboard.json`).then((r) => {
        if (!r.ok) throw new Error(`replay data: ${r.status}`);
        return r.json() as Promise<Replay>;
      }),
      import("./viewer.ts").then(
        (m) => m.createViewer,
        () => null,
      ),
    ]);
    createPanel(root, replay, { base, createViewer: viewer });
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
