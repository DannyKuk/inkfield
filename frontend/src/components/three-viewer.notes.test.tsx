import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import ThreeViewer from "./three-viewer";
import type { RuleResult } from "@/lib/api";
import type { InkNote } from "@/lib/ink-notes";
import type { Layout } from "@/lib/layout";

vi.mock("@/lib/use-sketch-floor", async (original) => ({
  ...(await original<typeof import("@/lib/use-sketch-floor")>()),
  useSketchTexture: () => null,
}));
vi.mock("@/components/three-scene", () => ({
  default: ({
    notes,
    pickedNote,
    onPickNote,
  }: {
    notes: InkNote[];
    pickedNote: number | null;
    onPickNote?: (id: number) => void;
  }) => (
    <div data-testid="scene" data-picked={pickedNote ?? "none"}>
      {notes.map((n) => (
        <button key={n.id} onClick={() => onPickNote?.(n.id)}>
          note {n.text}
        </button>
      ))}
    </div>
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

test("each failed rule with a place gets a note on the model, and no other rule does", () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} />);
  expect(screen.getAllByRole("button", { name: /^note / })).toHaveLength(1);
  expect(screen.getByRole("button", { name: "note 1. Name 1" })).toBeInTheDocument();
});

test("a click on a note picks its rule, and the picked rule is told to the scene", () => {
  const onPickRule = vi.fn();
  const { rerender } = render(<ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} onPickRule={onPickRule} />);
  fireEvent.click(screen.getByRole("button", { name: "note 1. Name 1" }));
  expect(onPickRule).toHaveBeenCalledWith(1);
  rerender(<ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} pickedRule={1} onPickRule={onPickRule} />);
  expect(screen.getByTestId("scene")).toHaveAttribute("data-picked", "1");
});

test("the Notes switch hides and shows them; with nothing to say there is no switch", () => {
  const { rerender } = render(<ThreeViewer runId="r1" layout={LAYOUT} rules={RULES} />);
  const toggle = screen.getByRole("button", { name: "Notes" });
  expect(toggle).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(toggle);
  expect(screen.queryByRole("button", { name: /^note / })).not.toBeInTheDocument();
  fireEvent.click(toggle);
  expect(screen.getByRole("button", { name: /^note / })).toBeInTheDocument();

  rerender(<ThreeViewer runId="r1" layout={LAYOUT} rules={[rule(2, { passed: true })]} />);
  expect(screen.queryByRole("button", { name: "Notes" })).not.toBeInTheDocument();
});

test("without rule results there are no notes", () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} />);
  expect(screen.queryByRole("button", { name: /^note / })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Notes" })).not.toBeInTheDocument();
});
