import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import ThreeViewer from "./three-viewer";
import type { RuleResult } from "@/lib/api";
import type { Layout } from "@/lib/layout";

vi.mock("@/lib/use-sketch-floor", async (original) => ({
  ...(await original<typeof import("@/lib/use-sketch-floor")>()),
  useSketchTexture: () => null,
}));
vi.mock("@/components/three-scene", () => ({
  default: ({ notes, dots }: { notes: unknown[]; dots: unknown[] }) => (
    <div data-testid="scene" data-tracked={notes.length} data-dots={dots.length} />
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

const chips = () => screen.queryAllByRole("button", { name: /^Rule \d+:/ });

test("each failed rule with a place gets a note on the model, and no other rule does; the scene keeps them on their spots", () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} />);
  expect(chips()).toHaveLength(1);
  expect(screen.getByRole("button", { name: "Rule 1: Name 1 (must)" })).toHaveTextContent("1. Name 1");
  expect(screen.getByTestId("scene")).toHaveAttribute("data-tracked", "1");
});

test("a click on a note picks its rule, and the picked one shows as picked", () => {
  const onPickRule = vi.fn();
  const { rerender } = render(<ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} onPickRule={onPickRule} />);
  const line = screen.getByRole("button", { name: /^Rule 1:/ });
  expect(line).toHaveAttribute("aria-pressed", "false");
  fireEvent.click(line);
  expect(onPickRule).toHaveBeenCalledWith(1);
  rerender(<ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} pickedRule={1} onPickRule={onPickRule} />);
  expect(screen.getByRole("button", { name: /^Rule 1:/ })).toHaveAttribute("aria-pressed", "true");
});

test("rules close together share a note with a line each, and each line picks its own rule", () => {
  const onPickRule = vi.fn();
  const near = [rule(1, { location: [[10, 10]] }), rule(4, { kind: "suggest", location: [[12, 10]] })];
  render(<ThreeViewer runId="r1" layout={LAYOUT} rules={near} onPickRule={onPickRule} />);
  expect(chips()).toHaveLength(2);
  expect(screen.getByTestId("scene")).toHaveAttribute("data-tracked", "1");
  fireEvent.click(screen.getByRole("button", { name: /^Rule 4:/ }));
  expect(onPickRule).toHaveBeenCalledWith(4);
});

test("the Notes switch hides and shows them; with nothing to say there is no switch", () => {
  const { rerender } = render(<ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} />);
  const toggle = screen.getByRole("button", { name: "Notes" });
  expect(toggle).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(toggle);
  expect(chips()).toHaveLength(0);
  expect(screen.getByTestId("scene")).toHaveAttribute("data-tracked", "0");
  fireEvent.click(toggle);
  expect(chips()).toHaveLength(1);

  rerender(<ThreeViewer runId="r1" layout={LAYOUT} rules={[rule(2, { passed: true })]} />);
  expect(screen.queryByRole("button", { name: "Notes" })).not.toBeInTheDocument();
});

test("while walking there are no notes in the way", () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} />);
  fireEvent.click(screen.getByRole("button", { name: "Walk" }));
  expect(chips()).toHaveLength(0);
  fireEvent.click(screen.getByRole("button", { name: "Orbit" }));
  expect(chips()).toHaveLength(1);
});

test("without rule results there are no notes", () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} />);
  expect(chips()).toHaveLength(0);
  expect(screen.queryByRole("button", { name: "Notes" })).not.toBeInTheDocument();
});

const dotButtons = () => screen.queryAllByRole("button", { name: /is here/ });

test("every failed rule has a dot at its own spot, apart from the chip, and a click on it picks the rule", () => {
  const onPickRule = vi.fn();
  const far = [rule(1, { location: [[5, 5]] }), rule(4, { kind: "suggest", location: [[6, 5], [60, 40]] })];
  const { rerender } = render(<ThreeViewer runId="r1" layout={LAYOUT} rules={far} onPickRule={onPickRule} />);
  expect(dotButtons().map((d) => d.textContent)).toEqual(["1", "4"]); // rule 4 has two points: one dot between them
  expect(screen.getByTestId("scene")).toHaveAttribute("data-dots", "2");
  fireEvent.click(screen.getByRole("button", { name: "Rule 1 is here (must)" }));
  expect(onPickRule).toHaveBeenCalledWith(1);
  rerender(<ThreeViewer runId="r1" layout={LAYOUT} rules={far} pickedRule={1} onPickRule={onPickRule} />);
  expect(screen.getByRole("button", { name: "Rule 1 is here (must)" })).toHaveAttribute("aria-pressed", "true");
});

test("dots go with the notes: hidden by the Notes switch and while walking", () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} />);
  expect(dotButtons()).toHaveLength(1);
  fireEvent.click(screen.getByRole("button", { name: "Notes" }));
  expect(dotButtons()).toHaveLength(0);
  expect(screen.getByTestId("scene")).toHaveAttribute("data-dots", "0");
  fireEvent.click(screen.getByRole("button", { name: "Notes" }));
  fireEvent.click(screen.getByRole("button", { name: "Walk" }));
  expect(dotButtons()).toHaveLength(0);
  fireEvent.click(screen.getByRole("button", { name: "Orbit" }));
  expect(dotButtons()).toHaveLength(1);
});
