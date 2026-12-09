// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import type { LineSegments2 } from "three/addons/lines/LineSegments2.js";
import { afterEach, describe, expect, it } from "vitest";
import type { Point, Replay, RuleRow, Step } from "../replay/data.ts";
import { buildMarkLines, type InkPalette } from "../replay/ink.ts";
import { dotRadiusM, planMarks, type Marks } from "../replay/marks.ts";
import { createPanel, describeView, type Panel } from "../replay/panel.ts";
import type { Clock } from "../replay/player.ts";
import { beatsFor, type Beat } from "../replay/steps.ts";
import type { Viewer } from "../replay/viewer.ts";

const replay = JSON.parse(readFileSync(resolve(import.meta.dirname, "../../public/replay/whiteboard.json"), "utf8")) as Replay;
const stillClock: Clock = { set: () => 0, clear: () => undefined, now: () => 0 };

const PALETTE = { must: "#c2181d", should: "#c97006" } as InkPalette;

/** Each path's beats next to the saved step they came from. */
function pairs(): { choice: string; beat: Beat; step: Step }[] {
  return replay.choices.flatMap((c) => {
    const steps = [...replay.steps, ...c.steps].filter((s) => s.kind !== "read_question");
    return beatsFor(replay, c.id).map((beat, i) => ({ choice: c.id, beat, step: steps[i] }));
  });
}

/** The saved rows a step shows as failing: the rules, and the bots' rule where the step has it. */
const rowsOf = (step: Step): RuleRow[] => (step.kind === "check" ? step.rules : step.kind === "retest" ? [...step.rules, step.bots] : []);
const near = (a: Point, b: Point) => Math.hypot(a[0] - b[0], a[1] - b[1]);

describe("rule marks per step", () => {
  it("mark every failing rule with a saved place, at each step that lists failing rules, and nowhere else", () => {
    const seen = new Set<string>();
    for (const { choice, beat, step } of pairs()) {
      // Straight from the saved rows: failing, with a place; musts first, then by number.
      const want = rowsOf(step)
        .filter((r) => !r.passed && r.location?.length)
        .sort((a, b) => Number(b.kind === "must") - Number(a.kind === "must") || a.id - b.id)
        .map((r) => ({ id: r.id, name: r.name, kind: r.kind, location: r.location }));
      if (!want.length) {
        expect(beat.marks, `${choice} ${beat.id}`).toBeUndefined();
        continue;
      }
      seen.add(beat.id);
      expect(beat.marks!.rules, `${choice} ${beat.id}`).toEqual(want);
      // The marks are on the map this step shows: after a change, the changed map's own check.
      expect(beat.view).toMatchObject({ kind: "ink", map: (step as { map: string }).map });
    }
    expect([...seen].sort()).toEqual(["check", "retest-2", "retest-3"]);
  });

  it("put each dot on its saved place, or as close as the dots around it allow", () => {
    for (const { choice, beat } of pairs()) {
      const marks = beat.marks;
      if (!marks || beat.view.kind === "photo") continue;
      const room = dotRadiusM(replay.maps[beat.view.map].size_m) * 2.1;
      const lines = marks.lines.map((l) => [l.id, l.from, l.to]);
      const anchors: { id: number; at: Point }[] = [];
      for (const rule of marks.rules) {
        const points = rule.location;
        if (points.length === 2) {
          // Two points: a dashed line between exactly those points, the dot on its middle.
          expect(lines, `${choice} ${beat.id} rule ${rule.id}`).toContainEqual([rule.id, points[0], points[1]]);
          anchors.push({ id: rule.id, at: [(points[0][0] + points[1][0]) / 2, (points[0][1] + points[1][1]) / 2] });
        } else anchors.push(...points.map((at) => ({ id: rule.id, at })));
      }
      expect(marks.dots.map((d) => d.id)).toEqual(anchors.map((a) => a.id));
      marks.dots.forEach((dot, i) => {
        expect(near(dot.at, anchors[i].at), `${choice} ${beat.id} rule ${dot.id}`).toBeLessThanOrEqual(room * 1.5);
        for (const other of marks.dots.slice(0, i)) expect(near(dot.at, other.at)).toBeGreaterThan(room * 0.9);
      });
    }
  });

  it("match the saved places of the Check step: rule 8 two ends, rule 9 one spot, rule 11 three", () => {
    const check = beatsFor(replay, null).find((b) => b.id === "check")!;
    const saved = Object.fromEntries((replay.steps.find((s) => s.kind === "check") as Extract<Step, { kind: "check" }>).rules.map((r) => [r.id, r.location]));
    expect(check.marks!.rules.map((r) => [r.id, r.location])).toEqual([
      [9, saved[9]],
      [8, saved[8]],
      [11, saved[11]],
    ]);
    expect(check.marks!.lines).toEqual([{ id: 8, kind: "suggest", from: saved[8]![0], to: saved[8]![1] }]);
    expect(check.marks!.dots.map((d) => d.id)).toEqual([9, 8, 11, 11, 11]);
  });

  it("draw a two-point rule's line on the floor between its saved points", () => {
    const marks = planMarks([{ id: 8, name: "No extreme sightlines", kind: "suggest", passed: false, explanation: "", location: [[1, 2], [30, 40]] }], [80, 60]);
    const group = buildMarkLines(marks, PALETTE);
    const line = group.getObjectByName("rule_line_suggest") as LineSegments2;
    const flat = [...(line.geometry.attributes.instanceStart as unknown as { data: { array: Float32Array } }).data.array];
    expect(flat.map((n) => +n.toFixed(3))).toEqual([1, 0.1, 2, 30, 0.1, 40]);
    expect(group.getObjectByName("rule_line_must")).toBeUndefined();
  });
});

describe("rule marks in the panel", () => {
  let open: Panel | null = null;
  afterEach(() => {
    open?.dispose();
    open = null;
    document.body.replaceChildren();
  });

  function mount() {
    const given: (Marks | null)[] = [];
    const viewer: Viewer = {
      show: () => undefined,
      preload: () => undefined,
      setVisible: () => undefined,
      setReducedMotion: () => undefined,
      turn: () => undefined,
      repaint: () => undefined,
      watch: () => undefined,
      marks: (m) => void given.push(m),
      dispose: () => undefined,
    };
    const root = document.createElement("div");
    document.body.append(root);
    open = createPanel(root, replay, { base: "replay/", createViewer: () => viewer, clock: stillClock });
    const to = (id: string) => {
      while (root.dataset.step !== id) open!.player.next();
    };
    return { root, given, to, panel: open };
  }

  it("hands the 3D view each step's marks, and takes them off at a step without", () => {
    const { root, given, to, panel } = mount();
    expect(given.at(-1)).toBeNull();
    to("check");
    expect(given.at(-1)).toBe(panel.player.state().beat.marks);
    expect([...root.querySelectorAll(".replay-rules .replay-mark")].map((m) => m.textContent)).toEqual(["8", "9", "11"]);
    expect(root.querySelector(".replay-picture")?.getAttribute("aria-label")).toContain(
      "Numbered dots mark the failing rules: rule 9, Passages wide enough (must), at one spot; rule 8, No extreme sightlines (suggestion), at a dashed line between two spots; rule 11, Similar timing to X (suggestion), at three spots.",
    );
    to("playtest");
    expect(given.at(-1)).toBeNull();
    expect(root.querySelector(".replay-picture")?.getAttribute("aria-label")).not.toContain("Numbered dots");
  });

  it("keys the dots at a re-test, whose text names the rules in a sentence", () => {
    const { root, given, to, panel } = mount();
    to("round-2");
    [...root.querySelectorAll("button")].find((b) => b.textContent === "Approve")!.click();
    expect(root.dataset.step).toBe("retest-2");
    expect(given.at(-1)?.rules.map((r) => r.id)).toEqual([9, 8]);
    expect(root.querySelector(".replay-mark-key")?.textContent).toBe("Marked on the model: 9Passages wide enough, 8No extreme sightlines");
    panel.player.next();
    expect(given.at(-1)).toBeNull();
  });

  it("names no marks in the text alternative when nothing draws them", () => {
    const check = beatsFor(replay, null).find((b) => b.id === "check")!;
    expect(describeView(check.view, replay.maps)).not.toContain("Numbered dots");
    const root = document.createElement("div");
    document.body.append(root);
    open = createPanel(root, replay, { base: "replay/", createViewer: null, clock: stillClock });
    while (root.dataset.step !== "check") open.player.next();
    expect(root.querySelector(".replay-mark")).toBeNull();
    expect(root.querySelector(".replay-picture")?.getAttribute("aria-label")).not.toContain("Numbered dots");
  });
});
