// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Replay } from "../replay/data.ts";
import { motionFor } from "../replay/motion.ts";
import { createPanel, describeView, type Panel, type PanelOptions } from "../replay/panel.ts";
import type { Clock } from "../replay/player.ts";
import type { View } from "../replay/steps.ts";
import type { Viewer } from "../replay/viewer.ts";

const replay = JSON.parse(readFileSync(resolve(import.meta.dirname, "../../public/replay/whiteboard.json"), "utf8")) as Replay;

// Steps move only when the test says so.
const stillClock: Clock = { set: () => 0, clear: () => undefined, now: () => 0 };

function mount(createViewer: PanelOptions["createViewer"] = null) {
  const root = document.createElement("div");
  document.body.append(root);
  const panel = createPanel(root, replay, { base: "replay/", createViewer, clock: stillClock });
  const button = (name: string) => [...root.querySelectorAll("button")].find((b) => b.textContent === name);
  const toCard = () => {
    while (root.dataset.step !== "round-2") panel.player.next();
  };
  return { root, panel, button, toCard };
}

let open: Panel | null = null;
afterEach(() => {
  open?.dispose();
  open = null;
  document.body.replaceChildren();
});

describe("replay panel", () => {
  it("offers Approve and Skip as real buttons only at the card", () => {
    const { root, panel, button, toCard } = mount();
    open = panel;
    expect(root.dataset.step).toBe("photo");
    expect(button("Approve")).toBeUndefined();
    toCard();
    expect(button("Approve")?.type).toBe("button");
    expect(button("Skip this round")?.type).toBe("button");
    expect(button("Next step")?.disabled).toBe(true);
    expect(root.textContent).toContain("Move X 1.7 m right and 2.2 m up");
  });

  it("moves focus to Approve when the card comes, and to the step after the click", () => {
    const { root, panel, button, toCard } = mount();
    open = panel;
    button("Next step")!.focus();
    toCard();
    expect(document.activeElement?.textContent).toBe("Approve");
    button("Approve")!.click();
    expect(root.dataset.step).toBe("retest-2");
    expect(document.activeElement?.tagName).toBe("H3");
    expect(document.activeElement?.textContent).toBe("Fair (borderline)");
  });

  it("keeps focus on Next step while it steps, and hands it to the step when Next turns off", () => {
    const { root, panel, button } = mount();
    open = panel;
    const next = button("Next step")!;
    next.focus();
    next.click();
    next.click();
    expect(root.dataset.step).toBe("check");
    expect(document.activeElement).toBe(next);
    while (root.dataset.step !== "round-1") next.click();
    next.click();
    expect(document.activeElement?.textContent).toBe("Approve");
    button("Skip this round")!.click();
    while ((root.dataset.step as string) !== "scene") button("Next step")!.click();
    expect(button("Next step")?.disabled).toBe(true);
    expect(document.activeElement?.tagName).toBe("H3");
  });

  describe("when the card comes on its timer with the panel on screen", () => {
    // jsdom lays nothing out: put the panel in the middle of the screen.
    const onScreen = (root: HTMLElement) =>
      vi.spyOn(root, "getBoundingClientRect").mockReturnValue({ top: 100, bottom: 700, left: 0, right: 800, width: 800, height: 600, x: 0, y: 100 } as DOMRect);

    it("moves focus to Approve when focus is inside the panel", () => {
      const { root, panel, toCard } = mount();
      open = panel;
      onScreen(root);
      root.querySelector<HTMLElement>(".replay-picture")!.focus();
      toCard();
      expect(document.activeElement?.textContent).toBe("Approve");
    });

    it("leaves focus alone when nothing is focused, so Space or Enter can't choose by accident", () => {
      const { root, panel, button, toCard } = mount();
      open = panel;
      onScreen(root);
      (document.activeElement as HTMLElement | null)?.blur();
      expect(document.activeElement === null || document.activeElement === document.body).toBe(true);
      toCard();
      expect(button("Approve")).toBeDefined();
      expect(document.activeElement === null || document.activeElement === document.body).toBe(true);
    });
  });

  it("names the pause button by what it does next, with no pressed state", () => {
    const { root, panel } = mount();
    open = panel;
    const toggle = root.querySelector<HTMLButtonElement>(".replay-controls button")!;
    expect(toggle.textContent).toBe("Pause");
    expect(toggle.hasAttribute("aria-pressed")).toBe(false);
    toggle.click();
    expect(panel.player.state().paused).toBe(true);
    expect(toggle.textContent).toBe("Play");
    expect(toggle.hasAttribute("aria-pressed")).toBe(false);
    toggle.click();
    expect(panel.player.state().paused).toBe(false);
    expect(toggle.textContent).toBe("Pause");
  });

  it("does not take focus from elsewhere on the page", () => {
    const outside = document.createElement("a");
    outside.href = "#evals";
    document.body.append(outside);
    const { panel, toCard } = mount();
    open = panel;
    outside.focus();
    toCard();
    expect(document.activeElement).toBe(outside);
  });

  it("plays Skip's own path and starts over on Play again", () => {
    const { root, panel, button, toCard } = mount();
    open = panel;
    toCard();
    button("Skip this round")!.click();
    expect(root.dataset.step).toBe("round-3");
    expect(root.textContent).toContain("You skipped round 2");
    while (root.dataset.step !== "scene") button("Next step")!.click();
    expect(root.textContent).toContain("Leans A");
    expect(root.textContent).toContain("A wins 61.0% over both arrangements");
    button("Play again")!.click();
    expect(root.dataset.step).toBe("photo");
  });

  it("tells the 3D view each step's view, and still plays without one", () => {
    const shown: View[] = [];
    const fake: Viewer = {
      show: (v) => void shown.push(v),
      preload: vi.fn(),
      setVisible: () => undefined,
      setReducedMotion: () => undefined,
      turn: () => undefined,
      repaint: () => undefined,
      watch: () => undefined,
      redraw: () => undefined,
      dispose: () => undefined,
    };
    const { root, panel, button, toCard } = mount(() => fake);
    open = panel;
    expect(root.dataset.viewer).toBe("3d");
    toCard();
    button("Approve")!.click();
    expect(fake.preload).toHaveBeenCalledWith("approve-industrial.glb");
    expect(shown.at(-1)).toEqual({ kind: "ink", map: "approve_round2_move_x", before: "as_read" });

    const plain = mount(() => {
      throw new Error("no WebGL");
    });
    expect(plain.root.dataset.viewer).toBe("none");
    plain.toCard();
    expect(plain.button("Approve")).toBeDefined();
    plain.panel.dispose();
  });

  it("gives the 3D view a text alternative per step, naming the change", () => {
    const view = document.body.querySelector(".replay-picture");
    expect(view).toBeNull();
    expect(describeView({ kind: "ink", map: "approve_round2_move_x", before: "as_read" }, replay.maps)).toContain("Marked in pink: X moved.");
    expect(describeView({ kind: "ink", map: "skip_round3_add_cover", before: "as_read" }, replay.maps)).toContain("a low cover added");
    const { root, panel } = mount();
    open = panel;
    expect(root.querySelector(".replay-picture")?.getAttribute("role")).toBe("img");
    expect(root.querySelector(".replay-picture")?.getAttribute("aria-label")).toContain("whiteboard photo");
  });
});

describe("reduced motion", () => {
  it("turns off auto-rotate and gliding", () => {
    expect(motionFor(true)).toMatchObject({ autoRotate: false, damping: false });
    expect(motionFor(false)).toMatchObject({ autoRotate: true, damping: true });
  });
});
