import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import ThreeViewer from "./three-viewer";
import type { RuleResult } from "@/lib/api";
import type { Layout } from "@/lib/layout";
import { ClearanceContext } from "@/lib/model-clearance";

vi.mock("@/lib/use-sketch-floor", async (original) => ({
  ...(await original<typeof import("@/lib/use-sketch-floor")>()),
  useSketchTexture: () => null,
}));
vi.mock("@/components/three-scene", () => ({
  default: ({ dots, frame, notesShown }: { dots: unknown[]; frame?: { top: number; bottom: number }; notesShown?: boolean }) => (
    <div
      data-testid="scene"
      data-dots={dots.length}
      data-column={String(!!frame)}
      data-frame={frame ? `${frame.top},${frame.bottom}` : ""}
      data-shown={String(!!notesShown)}
    />
  ),
}));

const LAYOUT: Layout = JSON.parse(
  readFileSync(resolve(process.cwd(), "../backend/tests/fixtures/digital-sketch.layout.json"), "utf8"),
);

const rule = (id: number, over: Partial<RuleResult>): RuleResult => ({
  id,
  name: `Name ${id}`,
  kind: "must",
  passed: false,
  value: null,
  threshold: null,
  unit: "",
  explanation: "",
  location: [[10, 10]],
  ...over,
});
const RULES = [rule(1, {}), rule(2, { passed: true }), rule(3, { location: [] })];

beforeEach(() => {
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
});
afterEach(() => vi.restoreAllMocks());

const lines = () => screen.queryAllByRole("button", { name: /^Rule \d+:/ });
const dotButtons = () => screen.queryAllByRole("button", { name: /is here/ });
const scene = () => screen.getByTestId("scene");

test("each failed rule with a place gets a line on one docked list, and no other rule does", () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} />);
  expect(screen.getAllByRole("list", { name: "Failed rules on the model" })).toHaveLength(1);
  expect(lines()).toHaveLength(1);
  expect(screen.getByRole("button", { name: "Rule 1: Name 1 (must)" })).toHaveTextContent("1. Name 1");
  expect(scene()).toHaveAttribute("data-shown", "true");
});

test("the list docks top-left under the toolbar, above the dots and clear of the hint, and the camera keeps its column free", () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} />);
  const dock = screen.getByTestId("note-list").parentElement!;
  expect(dock).toHaveClass("absolute", "left-2", "bottom-11", "z-20");
  expect(Number.parseFloat(dock.style.top)).toBeGreaterThan(32); // under the toolbar's first row
  expect(screen.getByTestId("ink-dots")).toHaveClass("z-10");
  expect(scene()).toHaveAttribute("data-column", "true");
});

test("it tells the shell where the toolbar and the notes list end, so the sheets start below them", () => {
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({ height: 40 } as DOMRect);
  const report = vi.fn();
  const { rerender } = render(
    <ClearanceContext.Provider value={report}>
      <ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} />
    </ClearanceContext.Provider>,
  );
  // Toolbar 40 + 16: the right side clears it; the left side also clears the 40 px list and a gap.
  expect(report).toHaveBeenLastCalledWith({ left: 104, right: 56 });

  // Rules gone for a moment (a card preview): the list's room is kept, so the sheet below it stays put.
  rerender(
    <ClearanceContext.Provider value={report}>
      <ThreeViewer runId="r1" layout={LAYOUT} rules={null} />
    </ClearanceContext.Provider>,
  );
  expect(report).toHaveBeenLastCalledWith({ left: 104, right: 56 });

  // Notes switched off: the room is given back.
  rerender(
    <ClearanceContext.Provider value={report}>
      <ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} />
    </ClearanceContext.Provider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Notes" }));
  expect(report).toHaveBeenLastCalledWith({ left: 56, right: 56 });
});

test("musts come first on the list, whatever order the rules came in", () => {
  const mixed = [rule(7, { kind: "suggest" }), rule(3, {}), rule(1, { kind: "suggest" })];
  render(<ThreeViewer runId="r1" layout={LAYOUT} rules={mixed} />);
  expect(lines().map((l) => l.textContent)).toEqual(["3. Name 3", "1. Name 1", "7. Name 7"]);
});

test("a click on a line picks its rule, and the picked one shows as picked", () => {
  const onPickRule = vi.fn();
  const { rerender } = render(<ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} onPickRule={onPickRule} />);
  const line = screen.getByRole("button", { name: /^Rule 1:/ });
  expect(line).toHaveAttribute("aria-pressed", "false");
  fireEvent.click(line);
  expect(onPickRule).toHaveBeenCalledWith(1);
  rerender(<ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} pickedRule={1} onPickRule={onPickRule} />);
  expect(screen.getByRole("button", { name: /^Rule 1:/ })).toHaveAttribute("aria-pressed", "true");
});

test("pointing at or focusing a line lights its dots, and a dot lights its line", () => {
  const several = [rule(1, { location: [[5, 5]] }), rule(5, { location: [[5, 50], [20, 50], [35, 50]] })];
  render(<ThreeViewer runId="r1" layout={LAYOUT} rules={several} />);
  const litDots = () => dotButtons().filter((d) => d.dataset.lit === "true").map((d) => d.textContent);
  const line5 = screen.getByRole("button", { name: /^Rule 5:/ });
  fireEvent.pointerEnter(line5);
  expect(litDots()).toEqual(["5", "5", "5"]);
  fireEvent.pointerLeave(line5);
  expect(litDots()).toEqual([]);
  fireEvent.focus(screen.getByRole("button", { name: /^Rule 1:/ }));
  expect(litDots()).toEqual(["1"]);
  fireEvent.blur(screen.getByRole("button", { name: /^Rule 1:/ }));

  fireEvent.pointerEnter(screen.getByRole("button", { name: "Rule 1 is here (must)" }));
  expect(screen.getByRole("button", { name: /^Rule 1:/ })).toHaveAttribute("data-lit", "true");
  expect(line5).toHaveAttribute("data-lit", "false");
});

test("the Notes switch hides and shows the list and the dots; with nothing to say there is no switch", () => {
  const { rerender } = render(<ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} />);
  const toggle = screen.getByRole("button", { name: "Notes" });
  expect(toggle).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(toggle);
  expect(lines()).toHaveLength(0);
  expect(dotButtons()).toHaveLength(0);
  expect(scene()).toHaveAttribute("data-dots", "0");
  expect(scene()).toHaveAttribute("data-shown", "false");
  expect(scene()).toHaveAttribute("data-column", "true"); // the camera keeps its framing
  fireEvent.click(toggle);
  expect(lines()).toHaveLength(1);
  expect(dotButtons()).toHaveLength(1);

  rerender(<ThreeViewer runId="r1" layout={LAYOUT} rules={[rule(2, { passed: true })]} />);
  expect(screen.queryByRole("button", { name: "Notes" })).not.toBeInTheDocument();
});

test("while walking there is no list and no dots in the way", () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} />);
  fireEvent.click(screen.getByRole("button", { name: "Walk" }));
  expect(lines()).toHaveLength(0);
  expect(dotButtons()).toHaveLength(0);
  fireEvent.click(screen.getByRole("button", { name: "Orbit" }));
  expect(lines()).toHaveLength(1);
  expect(dotButtons()).toHaveLength(1);
});

test("without rule results there are no notes, but the camera still keeps the column, so it does not jump when they come", () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} />);
  expect(lines()).toHaveLength(0);
  expect(screen.queryByRole("button", { name: "Notes" })).not.toBeInTheDocument();
  expect(scene()).toHaveAttribute("data-column", "true");
  expect(scene()).toHaveAttribute("data-shown", "false");
});

test("every failed rule has a dot at its own spot, and a click on it picks the rule", () => {
  const onPickRule = vi.fn();
  const far = [rule(1, { location: [[5, 5]] }), rule(4, { kind: "suggest", location: [[6, 5], [60, 40]] })];
  const { rerender } = render(<ThreeViewer runId="r1" layout={LAYOUT} rules={far} onPickRule={onPickRule} />);
  expect(dotButtons().map((d) => d.textContent)).toEqual(["1", "4"]); // rule 4 has two points: one dot between them
  expect(scene()).toHaveAttribute("data-dots", "2");
  fireEvent.click(screen.getByRole("button", { name: "Rule 1 is here (must)" }));
  expect(onPickRule).toHaveBeenCalledWith(1);
  rerender(<ThreeViewer runId="r1" layout={LAYOUT} rules={far} pickedRule={1} onPickRule={onPickRule} />);
  expect(screen.getByRole("button", { name: "Rule 1 is here (must)" })).toHaveAttribute("aria-pressed", "true");
});

test("the camera keeps the toolbar's band (under its measured height) and the hint's band free", () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} />);
  expect(scene()).toHaveAttribute("data-frame", "48,44"); // jsdom measures nothing: one 32 px toolbar row
});

test("the model stays put while rules are away for a moment: a card's After preview, or a check pending after an edit", () => {
  const { rerender } = render(<ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} />);
  expect(scene()).toHaveAttribute("data-shown", "true");
  rerender(<ThreeViewer runId="r1" layout={LAYOUT} rules={null} />); // hovering a fix card
  expect(lines()).toHaveLength(0);
  expect(scene()).toHaveAttribute("data-shown", "true");
  const edited: Layout = { ...LAYOUT, walls: LAYOUT.walls.slice(1) };
  rerender(<ThreeViewer runId="r1" layout={edited} rules={null} />); // edited, its check not back yet
  expect(scene()).toHaveAttribute("data-shown", "true");
  rerender(<ThreeViewer runId="r1" layout={edited} rules={[rule(2, { passed: true })]} />); // the check: all passing
  expect(scene()).toHaveAttribute("data-shown", "false");
  rerender(<ThreeViewer runId="r1" layout={edited} rules={null} />);
  expect(scene()).toHaveAttribute("data-shown", "false");
});

test("before any rules have come there is no column shift; the Notes switch and walking take it away", () => {
  const { rerender } = render(<ThreeViewer runId="r1" layout={LAYOUT} rules={null} />);
  expect(scene()).toHaveAttribute("data-shown", "false");
  rerender(<ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} />);
  expect(scene()).toHaveAttribute("data-shown", "true");
  fireEvent.click(screen.getByRole("button", { name: "Notes" }));
  expect(scene()).toHaveAttribute("data-shown", "false");
  fireEvent.click(screen.getByRole("button", { name: "Notes" }));
  fireEvent.click(screen.getByRole("button", { name: "Walk" }));
  expect(scene()).toHaveAttribute("data-shown", "false");
});

test("the top band keeps the tallest toolbar seen, so the model stays put when a card preview takes the toolbar down a row", () => {
  let toolbarPx = 72; // two rows on a mid-width panel
  const observers: (() => void)[] = [];
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(private readonly callback: () => void) {}
      observe() {
        observers.push(this.callback);
      }
      disconnect() {}
    },
  );
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(
    () => ({ height: toolbarPx, width: 0, top: 0, left: 0, right: 0, bottom: toolbarPx, x: 0, y: 0, toJSON: () => ({}) }) as DOMRect,
  );
  try {
    const { rerender } = render(<ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} />);
    expect(scene()).toHaveAttribute("data-frame", "88,44");
    // hovering a fix card: no rules, so no Notes switch, and the toolbar fits one row
    toolbarPx = 32;
    rerender(<ThreeViewer runId="r1" layout={LAYOUT} rules={null} />);
    act(() => observers.forEach((measure) => measure()));
    expect(scene()).toHaveAttribute("data-frame", "88,44");
    rerender(<ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} />);
    expect(scene()).toHaveAttribute("data-frame", "88,44");
    // the list itself sits right under the toolbar as it is now
    expect(screen.getByTestId("note-list").parentElement!.style.top).toBe("48px");
  } finally {
    vi.unstubAllGlobals();
  }
});
