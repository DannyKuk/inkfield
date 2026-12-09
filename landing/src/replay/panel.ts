// The replay panel's page part: steps, text, numbers, the card and its buttons; the 3D view is plugged in.
import type { Replay, TeamA } from "./data.ts";
import { diffLayouts } from "./diff.ts";
import { prefersReducedMotion, REDUCED_MOTION } from "./motion.ts";
import { createPlayer, realClock, type Clock, type PlayerState } from "./player.ts";
import { STAGES, type Beat, type View } from "./steps.ts";
import type { SceneStatus, Viewer, ViewerOptions } from "./viewer.ts";

export interface PanelOptions {
  /** Where the replay files are, ending in a slash. */
  base: string;
  /** Null when three.js could not load; the steps still play. */
  createViewer: ((host: HTMLElement, options: ViewerOptions) => Viewer) | null;
  clock?: Clock;
}

export interface Panel {
  player: ReturnType<typeof createPlayer>;
  dispose(): void;
}

type Attrs = Record<string, string | boolean | undefined>;

function h<K extends keyof HTMLElementTagNameMap>(tag: K, attrs: Attrs = {}, ...children: (Node | string | null | false)[]): HTMLElementTagNameMap[K] {
  const el = document.createElement(tag);
  for (const [name, value] of Object.entries(attrs)) {
    if (value === undefined || value === false) continue;
    el.setAttribute(name, value === true ? "" : value);
  }
  for (const child of children) if (child) el.append(child);
  return el;
}

const percent = (n: number) => `${n.toFixed(1)}%`;
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const LETTERS = { spawn_a: "spawn A", spawn_b: "spawn B", objective: "X" } as const;

/** The 3D view's text alternative for a step. */
export function describeView(view: View, maps: Replay["maps"]): string {
  if (view.kind === "photo") return "The whiteboard photo: a map drawn in blue marker, with glare and half-erased notes.";
  if (view.kind === "scene") return `The final map as a 3D scene in the ${cap(view.theme)} theme. Drag or use the arrow keys to turn it.`;
  let text = "The map as an ink 3D model: walls, cover, spawns A and B and the objective X.";
  if (view.before) {
    const change = diffLayouts(maps[view.before], maps[view.map]);
    const parts = [
      ...change.moved.map((m) => `${LETTERS[m.key]} moved`),
      ...change.addedCovers.map((c) => `a ${c.height} cover added`),
      ...change.addedWalls.map(() => "a wall added"),
    ];
    if (parts.length) text += ` Marked in pink: ${parts.join(", ")}.`;
  }
  return `${text} Drag or use the arrow keys to turn it.`;
}

function bar(label: string, value: number, before: number | undefined, band: [number, number]): HTMLElement {
  const track = h("span", { class: "replay-track", "aria-hidden": "true", style: `--lo:${band[0]}%;--hi:${band[1]}%;--v:${value}%` });
  if (before !== undefined && before !== value) track.append(h("span", { class: "replay-was", style: `--v:${before}%` }));
  track.append(h("span", { class: "replay-tick" }));
  return h(
    "div",
    { class: "replay-row" },
    h("dt", {}, label),
    h("dd", {}, track, h("b", {}, percent(value)), before !== undefined && before !== value ? h("span", { class: "muted" }, ` was ${percent(before)}`) : null),
  );
}

function numbers(now: TeamA, before: TeamA | undefined, band: [number, number]): HTMLElement {
  return h(
    "div",
    { class: "replay-numbers" },
    h("p", { class: "replay-both" }, "A wins ", h("b", {}, percent(now.both)), " over both arrangements"),
    h(
      "dl",
      {},
      bar("Over both arrangements", now.both, before?.both, band),
      bar("Team A wins", now.normal, before?.normal, band),
      bar("Sides swapped", now.swapped, before?.swapped, band),
    ),
    h("p", { class: "replay-small muted" }, `Fair is ${band[0]}-${band[1]}%: the shaded band.`),
  );
}

export function createPanel(root: HTMLElement, replay: Replay, options: PanelOptions): Panel {
  root.dataset.replay = "ready";
  root.replaceChildren();
  const reduced = typeof matchMedia === "function" ? matchMedia(REDUCED_MOTION) : null;
  const scheme = typeof matchMedia === "function" ? matchMedia("(prefers-color-scheme: dark)") : null;

  const stages = h("ol", { class: "replay-stages", "aria-label": "Stages" });
  const pause = h("button", { type: "button", class: "btn btn-small", "aria-pressed": "false" }, "Pause");
  const next = h("button", { type: "button", class: "btn btn-small" }, "Next step");
  const again = h("button", { type: "button", class: "btn btn-small" }, "Play again");
  const canvasHost = h("div", { class: "replay-canvas" });
  const photo = h("img", {
    class: "replay-photo",
    src: `${options.base}${replay.photo}`,
    alt: "",
    width: "1500",
    height: "1125",
    decoding: "async",
  });
  const hint = h("span", { class: "replay-hint", "aria-hidden": "true" });
  const status = h("span", { class: "replay-status", role: "status" });
  // The picture is one image to a screen reader; the loading note stays outside it, so it is read out.
  const picture = h("div", { class: "replay-picture", role: "img", tabindex: "0" }, canvasHost, photo);
  const view = h("div", { class: "replay-view" }, picture, hint, status);
  const text = h("div", { class: "replay-text" });
  const live = h("p", { class: "visually-hidden", "aria-live": "polite" });
  root.append(
    h(
      "div",
      { class: "replay" },
      h("div", { class: "replay-bar" }, stages, h("div", { class: "replay-controls" }, pause, next, again)),
      h("div", { class: "replay-body" }, view, text),
      live,
    ),
  );

  let viewer: Viewer | null = null;
  const scenes = new Map<string, SceneStatus>();
  try {
    viewer =
      options.createViewer?.(canvasHost, {
        maps: replay.maps,
        base: options.base,
        reducedMotion: reduced?.matches ?? prefersReducedMotion(),
        dark: () => scheme?.matches ?? false,
        onScene: (glb, state) => {
          scenes.set(glb, state);
          sceneStatus();
        },
      }) ?? null;
  } catch {
    viewer = null; // no WebGL: the text and numbers still play
  }
  root.dataset.viewer = viewer ? "3d" : "none";

  let current: Beat | null = null;
  function sceneStatus() {
    const v = current?.view;
    let message = "";
    if (v && v.kind !== "photo" && !viewer) message = "The 3D model needs WebGL, which this browser has off. The steps still play.";
    else if (v?.kind === "scene") {
      const state = scenes.get(v.glb);
      if (state === "loading") message = "Loading the scene…";
      if (state === "failed") message = "The scene didn't load. Play again to retry.";
    }
    status.textContent = message;
    status.hidden = !message;
  }

  function renderStages(beat: Beat) {
    stages.replaceChildren(
      ...STAGES.map((label, i) =>
        h(
          "li",
          { "data-state": i < beat.stage ? "done" : i === beat.stage ? "now" : "todo", "aria-current": i === beat.stage ? "step" : undefined },
          h("span", { class: "replay-dot", "aria-hidden": "true" }),
          label,
        ),
      ),
    );
  }

  function renderText(state: PlayerState, beat: Beat) {
    const heading = h("h3", { tabindex: "-1" }, beat.headline);
    const parts: (Node | null)[] = [h("p", { class: "eyebrow" }, beat.eyebrow), heading, ...beat.lines.map((line) => h("p", {}, line))];
    if (beat.rules?.length) {
      parts.push(h("ul", { class: "replay-rules" }, ...beat.rules.map((r) => h("li", { "data-kind": r.kind }, h("b", {}, r.name), h("span", {}, r.explanation)))));
    }
    if (beat.numbers) parts.push(numbers(beat.numbers.now, beat.numbers.before, replay.fair_band));
    let approve: HTMLButtonElement | null = null;
    if (beat.card) {
      const c = beat.card;
      const card = h(
        "div",
        { class: "replay-card", role: "group", "aria-label": `${c.title}: ${c.label}` },
        h("p", { class: "replay-card-label" }, c.label),
        h("p", { class: "replay-card-note" }, c.note),
        h(
          "p",
          {},
          h("span", { class: "muted" }, "Over both arrangements "),
          h("b", {}, percent(c.today)),
          " → ",
          h("b", {}, percent(c.after)),
          c.borderline ? h("span", { class: "muted" }, " (borderline)") : null,
        ),
      );
      if (c.ask && !state.choice) {
        approve = h("button", { type: "button", class: "btn btn-primary" }, "Approve");
        const skip = h("button", { type: "button", class: "btn" }, "Skip this round");
        approve.addEventListener("click", () => choose("approve"));
        skip.addEventListener("click", () => choose("skip"));
        card.append(h("div", { class: "replay-card-actions" }, approve, skip), h("p", { class: "replay-small muted" }, "Nothing on the map changes until you approve."));
      } else if (!c.ask) {
        card.append(h("p", { class: "replay-stamp hand" }, "approved in the saved run"));
      }
      parts.push(card);
    }
    text.replaceChildren(...parts.filter((p): p is Node => p !== null));
    return { heading, approve };
  }

  const focusIn = () => {
    const active = document.activeElement;
    return !!active && active !== document.body && root.contains(active);
  };
  // Focus follows the run only when the visitor is with the panel, so autoplay never pulls the page.
  const withPanel = (hadFocus: boolean) => {
    if (hadFocus) return true;
    const active = document.activeElement;
    if (active && active !== document.body) return false;
    const box = root.getBoundingClientRect();
    return box.bottom > 0 && box.top < (window.innerHeight || 0);
  };
  let focusHeading = false;

  function render(state: PlayerState) {
    const beat = state.beat;
    current = beat;
    const hadFocus = focusIn();
    renderStages(beat);
    const { heading, approve } = renderText(state, beat);
    const showsPhoto = beat.view.kind === "photo";
    photo.hidden = !showsPhoto;
    canvasHost.hidden = showsPhoto;
    picture.setAttribute("aria-label", describeView(beat.view, replay.maps));
    const v = beat.view;
    hint.textContent = v.kind === "photo" ? "The photo" : v.kind === "scene" ? `${cap(v.theme)} theme · drag to turn` : "Ink model · drag to turn";
    hint.hidden = !viewer && !showsPhoto;
    viewer?.show(beat.view);
    sceneStatus();
    const waiting = !!beat.stop && !state.choice;
    pause.disabled = next.disabled = waiting || state.done;
    pause.textContent = state.paused ? "Play" : "Pause";
    pause.setAttribute("aria-pressed", String(state.paused));
    live.textContent = `${beat.eyebrow}. ${beat.headline}.`;
    root.dataset.step = beat.id;
    // A control that went away or turned off (Approve, Next at the end) hands focus to the new step.
    const lost = hadFocus && (!focusIn() || (document.activeElement as HTMLButtonElement).disabled === true);
    if (approve && withPanel(hadFocus)) approve.focus({ preventScroll: true });
    else if (focusHeading || lost) heading.focus({ preventScroll: true });
    focusHeading = false;
  }

  const player = createPlayer(replay, render, options.clock ?? realClock);
  function choose(choice: "approve" | "skip") {
    const path = replay.choices.find((c) => c.id === choice);
    const scene = path?.steps.find((s) => s.kind === "scene");
    if (scene?.kind === "scene") viewer?.preload(scene.glb);
    focusHeading = true;
    player.choose(choice);
  }
  pause.addEventListener("click", () => player.setPaused(!player.state().paused));
  next.addEventListener("click", () => player.next());
  again.addEventListener("click", () => player.again());
  picture.addEventListener("keydown", (event) => {
    const step = event.key === "ArrowLeft" ? -15 : event.key === "ArrowRight" ? 15 : 0;
    if (!step || !viewer) return;
    event.preventDefault();
    viewer.turn(step);
  });

  const onMotion = () => viewer?.setReducedMotion(reduced?.matches ?? false);
  const onScheme = () => viewer?.repaint();
  reduced?.addEventListener("change", onMotion);
  scheme?.addEventListener("change", onScheme);

  // Plays and draws only while part of the panel is above the lower third of the screen and the tab is open.
  let onScreen = typeof IntersectionObserver === "undefined";
  const seen = () => {
    const visible = onScreen && document.visibilityState !== "hidden";
    player.setVisible(visible);
    viewer?.setVisible(visible);
  };
  const watcher =
    typeof IntersectionObserver === "undefined"
      ? null
      : new IntersectionObserver(
          (entries) => {
            onScreen = entries.some((e) => e.isIntersecting);
            seen();
          },
          { rootMargin: "0px 0px -35% 0px" },
        );
  watcher?.observe(root);
  document.addEventListener("visibilitychange", seen);

  render(player.state());
  seen();

  return {
    player,
    dispose() {
      player.dispose();
      watcher?.disconnect();
      document.removeEventListener("visibilitychange", seen);
      reduced?.removeEventListener("change", onMotion);
      scheme?.removeEventListener("change", onScheme);
      viewer?.dispose();
    },
  };
}
