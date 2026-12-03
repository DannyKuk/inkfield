import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import ThreeViewer from "./three-viewer";
import type { RuleResult } from "@/lib/api";
import type { Layout } from "@/lib/layout";
import { ClearanceContext } from "@/lib/model-clearance";
import { RuleItem } from "./rule-list";
import { RuleLightProvider } from "@/lib/rule-light";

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

const dotButtons = () => screen.queryAllByRole("button", { name: /is here/ });
const scene = () => screen.getByTestId("scene");

test("no notes list is docked on the model, and only failed rules with a place get a dot", () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} />);
  expect(screen.queryByTestId("note-list")).not.toBeInTheDocument();
  expect(screen.queryByRole("list", { name: "Failed rules on the model" })).not.toBeInTheDocument();
  expect(dotButtons().map((d) => d.textContent)).toEqual(["1"]);
  expect(scene()).toHaveAttribute("data-shown", "true");
  expect(scene()).toHaveAttribute("data-column", "true");
});

test("it tells the shell where the toolbar ends, so the sheets start below it", () => {
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({ height: 40 } as DOMRect);
  const report = vi.fn();
  render(
    <ClearanceContext.Provider value={report}>
      <ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} />
    </ClearanceContext.Provider>,
  );
  expect(report).toHaveBeenLastCalledWith({ left: 56, right: 56 });
});

test("a dot lights its rule in the shared light, and a lit rule lights its dots", () => {
  const several = [rule(1, { location: [[5, 5]] }), rule(5, { location: [[5, 50], [20, 50], [35, 50]] })];
  render(
    <RuleLightProvider>
      <ThreeViewer runId="r1" layout={LAYOUT} rules={several} />
      <RuleItem rule={several[1]} picked={false} onPick={() => {}} />
    </RuleLightProvider>,
  );
  const litDots = () => dotButtons().filter((d) => d.dataset.lit === "true").map((d) => d.textContent);
  const row = screen.getByRole("button", { name: /^Rule 5:/ });
  fireEvent.pointerEnter(row);
  expect(litDots()).toEqual(["5", "5", "5"]);
  fireEvent.pointerLeave(row);
  expect(litDots()).toEqual([]);
  fireEvent.focus(row);
  expect(litDots()).toEqual(["5", "5", "5"]);
  fireEvent.blur(row);

  fireEvent.pointerEnter(screen.getAllByRole("button", { name: "Rule 5 is here (must)" })[0]);
  expect(row).toHaveAttribute("data-lit", "true");
  fireEvent.pointerLeave(screen.getAllByRole("button", { name: "Rule 5 is here (must)" })[0]);
  expect(row).toHaveAttribute("data-lit", "false");
});

test("the Notes switch hides and shows the dots; with nothing to say there is no switch", () => {
  const { rerender } = render(<ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} />);
  const toggle = screen.getByRole("button", { name: "Notes" });
  expect(toggle).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(toggle);
  expect(dotButtons()).toHaveLength(0);
  expect(scene()).toHaveAttribute("data-dots", "0");
  expect(scene()).toHaveAttribute("data-shown", "false");
  expect(scene()).toHaveAttribute("data-column", "true"); // the camera keeps its framing
  fireEvent.click(toggle);
  expect(dotButtons()).toHaveLength(1);

  rerender(<ThreeViewer runId="r1" layout={LAYOUT} rules={[rule(2, { passed: true })]} />);
  expect(screen.queryByRole("button", { name: "Notes" })).not.toBeInTheDocument();
});

test("while walking there are no dots in the way", () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} />);
  fireEvent.click(screen.getByRole("button", { name: "Walk" }));
  expect(dotButtons()).toHaveLength(0);
  fireEvent.click(screen.getByRole("button", { name: "Orbit" }));
  expect(dotButtons()).toHaveLength(1);
});

test("without rule results there are no dots, but the camera still keeps the column, so it does not jump when they come", () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} />);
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
  } finally {
    vi.unstubAllGlobals();
  }
});
