import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { InkNoteLayer, NoteChip, RuleDot } from "./ink-notes";
import type { InkDot, InkNote } from "@/lib/ink-notes";

const NOTE: InkNote = {
  key: "2-4",
  x: 10,
  y: 10,
  lines: [
    { id: 2, text: "2. Spawns can't see each other", kind: "must" },
    { id: 4, text: "4. X has cover", kind: "suggest" },
  ],
};
const OTHER: InkNote = { key: "9", x: 50, y: 20, lines: [{ id: 9, text: "9. Passages wide enough", kind: "must" }] };

test("each rule is its own button in handwriting, named for its rule and kind", () => {
  render(<NoteChip note={NOTE} picked={null} />);
  const first = screen.getByRole("button", { name: "Rule 2: Spawns can't see each other (must)" });
  expect(first).toHaveTextContent("2. Spawns can't see each other");
  expect(first).toHaveClass("hand-note", "border-destructive");
  expect(first).toHaveAttribute("aria-pressed", "false");
  expect(screen.getByRole("button", { name: "Rule 4: X has cover (suggest)" })).toHaveClass("border-should");
});

test("clicking a line picks that rule; the picked line says so", () => {
  const onPick = vi.fn();
  const { rerender } = render(<NoteChip note={NOTE} picked={null} onPick={onPick} />);
  fireEvent.click(screen.getByRole("button", { name: /^Rule 4:/ }));
  expect(onPick).toHaveBeenCalledWith(4);
  rerender(<NoteChip note={NOTE} picked={4} onPick={onPick} />);
  expect(screen.getByRole("button", { name: /^Rule 4:/ })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByRole("button", { name: /^Rule 2:/ })).toHaveAttribute("aria-pressed", "false");
});

test("pressing a line does not start an orbit drag", () => {
  const outer = vi.fn();
  render(
    <div onPointerDown={outer}>
      <NoteChip note={NOTE} picked={null} />
    </div>,
  );
  fireEvent.pointerDown(screen.getByRole("button", { name: /^Rule 2:/ }));
  expect(outer).not.toHaveBeenCalled();
});

test("near the top edge the chip hangs below its spot, pin first", () => {
  render(<NoteChip note={NOTE} picked={null} />);
  const root = screen.getByRole("button", { name: /^Rule 2:/ }).parentElement!.parentElement!;
  expect(root).toHaveClass("-translate-y-full", "group-data-[flip=down]:flex-col-reverse", "group-data-[flip=down]:translate-y-0");
});

function layer(picked: number | null, boxes: { current: Map<string, HTMLElement> }) {
  return <InkNoteLayer notes={[NOTE, OTHER]} picked={picked} boxes={boxes} />;
}

test("every note's box is handed to the scene by its key, and is off screen until placed", () => {
  const boxes = { current: new Map<string, HTMLElement>() };
  const { unmount } = render(layer(null, boxes));
  expect([...boxes.current.keys()].sort()).toEqual(["2-4", "9"]);
  expect(boxes.current.get("9")!.style.transform).toBe("translate(-9999px, -9999px)");
  unmount();
  expect(boxes.current.size).toBe(0);
});

test("a rule picked from outside raises its note at once, and lowers it when another is picked", () => {
  const boxes = { current: new Map<string, HTMLElement>() };
  const { rerender } = render(layer(null, boxes));
  const z = (key: string) => Number(boxes.current.get(key)!.style.zIndex);
  expect(z("2-4")).toBe(z("9"));
  rerender(layer(2, boxes));
  expect(z("2-4")).toBeGreaterThan(z("9"));
  rerender(layer(9, boxes));
  expect(z("9")).toBeGreaterThan(z("2-4"));
  rerender(layer(4, boxes)); // the other line of the first note
  expect(z("2-4")).toBeGreaterThan(z("9"));
});

test("the layer lets clicks through to the model except on the chips themselves", () => {
  render(layer(null, { current: new Map() }));
  expect(screen.getByTestId("ink-notes")).toHaveClass("pointer-events-none");
  expect(screen.getAllByRole("button", { name: /^Rule/ })[0].parentElement).toHaveClass("pointer-events-auto");
});

test("a box placed by the scene keeps its place when the pick changes", () => {
  const boxes = { current: new Map<string, HTMLElement>() };
  const { rerender } = render(layer(null, boxes));
  boxes.current.get("9")!.style.transform = "translate(120px, 80px)";
  rerender(layer(9, boxes));
  expect(boxes.current.get("9")!.style.transform).toBe("translate(120px, 80px)");
});

const DOT: InkDot = { key: "dot-9-0", id: 9, kind: "must", x: 50, y: 20 };
const SOFT: InkDot = { key: "dot-4-0", id: 4, kind: "suggest", x: 40, y: 30 };

test("a dot is the rule's number in a badge like the 2D map's: solid red for a must, dashed amber for a suggestion", () => {
  render(
    <>
      <RuleDot dot={DOT} picked={false} />
      <RuleDot dot={SOFT} picked={false} />
    </>,
  );
  const must = screen.getByRole("button", { name: "Rule 9 is here (must)" });
  expect(must).toHaveTextContent("9");
  expect(must).toHaveClass("border-destructive", "bg-card", "font-mono");
  expect(must).not.toHaveClass("border-dashed");
  expect(screen.getByRole("button", { name: "Rule 4 is here (suggest)" })).toHaveClass("border-should", "border-dashed");
});

test("clicking a dot picks its rule; a picked dot is tinted and says so", () => {
  const onPick = vi.fn();
  const { rerender } = render(<RuleDot dot={DOT} picked={false} onPick={onPick} />);
  fireEvent.click(screen.getByRole("button"));
  expect(onPick).toHaveBeenCalledWith(9);
  rerender(<RuleDot dot={DOT} picked onPick={onPick} />);
  const dot = screen.getByRole("button");
  expect(dot).toHaveAttribute("aria-pressed", "true");
  expect(dot).toHaveClass("bg-tint-must", "ring-destructive");
});

test("pressing a dot does not start an orbit drag", () => {
  const outer = vi.fn();
  render(
    <div onPointerDown={outer}>
      <RuleDot dot={DOT} picked={false} />
    </div>,
  );
  fireEvent.pointerDown(screen.getByRole("button"));
  expect(outer).not.toHaveBeenCalled();
});

test("dots are handed to the scene by key like the notes, stand over the chips, and the picked one over the others", () => {
  const boxes = { current: new Map<string, HTMLElement>() };
  const view = (picked: number | null) => <InkNoteLayer notes={[NOTE, OTHER]} dots={[DOT, SOFT]} picked={picked} boxes={boxes} />;
  const { rerender, unmount } = render(view(null));
  expect([...boxes.current.keys()].sort()).toEqual(["2-4", "9", "dot-4-0", "dot-9-0"]);
  const z = (key: string) => Number(boxes.current.get(key)!.style.zIndex);
  expect(z("dot-9-0")).toBeGreaterThan(Math.max(z("2-4"), z("9")));
  expect(z("dot-9-0")).toBe(z("dot-4-0"));
  rerender(view(9));
  expect(z("dot-9-0")).toBeGreaterThan(z("dot-4-0"));
  rerender(view(4));
  expect(z("dot-4-0")).toBeGreaterThan(z("dot-9-0"));
  unmount();
  expect(boxes.current.size).toBe(0);
});
