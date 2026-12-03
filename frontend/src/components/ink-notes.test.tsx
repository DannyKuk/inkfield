import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { DotLayer, NoteList, RuleDot } from "./ink-notes";
import type { InkDot, InkNoteLine } from "@/lib/ink-notes";
import { NOTE_LIST_PX } from "@/lib/scene-view";

const LINES: InkNoteLine[] = [
  { id: 2, text: "2. Spawns can't see each other", kind: "must" },
  { id: 4, text: "4. X has cover", kind: "suggest" },
];

test("the notes are one list with a line per rule, each its own button in handwriting, named for its rule and kind", () => {
  render(<NoteList lines={LINES} picked={null} />);
  expect(screen.getByRole("list", { name: "Failed rules on the model" })).toBeInTheDocument();
  expect(screen.getAllByRole("listitem")).toHaveLength(2);
  const first = screen.getByRole("button", { name: "Rule 2: Spawns can't see each other (must)" });
  expect(first).toHaveTextContent("2. Spawns can't see each other");
  expect(first).toHaveClass("hand-note", "border-destructive");
  expect(first).toHaveAttribute("aria-pressed", "false");
  expect(screen.getByRole("button", { name: "Rule 4: X has cover (suggest)" })).toHaveClass("border-should");
});

test("the list keeps to its column: a long line is cut short, its whole text in the tooltip", () => {
  render(<NoteList lines={LINES} picked={null} />);
  expect(screen.getByTestId("note-list").style.maxWidth).toBe(`${NOTE_LIST_PX}px`);
  expect(screen.getByTestId("note-list")).toHaveClass("max-h-full", "overflow-y-auto");
  const line = screen.getByRole("button", { name: /^Rule 2:/ });
  expect(line).toHaveClass("truncate");
  expect(line).toHaveAttribute("title", "2. Spawns can't see each other");
});

test("clicking a line picks that rule; the picked line says so", () => {
  const onPick = vi.fn();
  const { rerender } = render(<NoteList lines={LINES} picked={null} onPick={onPick} />);
  fireEvent.click(screen.getByRole("button", { name: /^Rule 4:/ }));
  expect(onPick).toHaveBeenCalledWith(4);
  rerender(<NoteList lines={LINES} picked={4} onPick={onPick} />);
  expect(screen.getByRole("button", { name: /^Rule 4:/ })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByRole("button", { name: /^Rule 2:/ })).toHaveAttribute("aria-pressed", "false");
});

test("pointing at or focusing a line lights its rule; leaving it puts the light out", () => {
  const onLight = vi.fn();
  render(<NoteList lines={LINES} picked={null} onLight={onLight} />);
  const line = screen.getByRole("button", { name: /^Rule 4:/ });
  fireEvent.pointerEnter(line);
  expect(onLight).toHaveBeenLastCalledWith(4);
  fireEvent.pointerLeave(line);
  expect(onLight).toHaveBeenLastCalledWith(null);
  fireEvent.focus(line);
  expect(onLight).toHaveBeenLastCalledWith(4);
  fireEvent.blur(line);
  expect(onLight).toHaveBeenLastCalledWith(null);
});

test("a line lights up when its dot has the pointer", () => {
  render(<NoteList lines={LINES} picked={null} lit={2} />);
  expect(screen.getByRole("button", { name: /^Rule 2:/ })).toHaveAttribute("data-lit", "true");
  expect(screen.getByRole("button", { name: /^Rule 2:/ })).toHaveClass("bg-accent");
  expect(screen.getByRole("button", { name: /^Rule 4:/ })).toHaveAttribute("data-lit", "false");
});

test("pressing a line or a dot does not start an orbit drag", () => {
  const outer = vi.fn();
  render(
    <div onPointerDown={outer}>
      <NoteList lines={LINES} picked={null} />
      <RuleDot dot={DOT} picked={false} />
    </div>,
  );
  fireEvent.pointerDown(screen.getByRole("button", { name: /^Rule 2:/ }));
  fireEvent.pointerDown(screen.getByRole("button", { name: /is here/ }));
  expect(outer).not.toHaveBeenCalled();
});

const DOT: InkDot = { key: "dot-9-0", id: 9, name: "Passages wide enough", kind: "must", x: 50, y: 20 };
const SOFT: InkDot = { key: "dot-4-0", id: 4, name: "Cover", kind: "suggest", x: 40, y: 30 };

test("a dot is the rule's number in a badge like the 2D map's: solid red for a must, dashed amber for a suggestion", () => {
  render(
    <>
      <RuleDot dot={DOT} picked={false} />
      <RuleDot dot={SOFT} picked={false} />
    </>,
  );
  const must = screen.getByRole("button", { name: "Rule 9 is here (must): Passages wide enough" });
  expect(must).toHaveTextContent("9");
  expect(must).toHaveClass("border-destructive", "bg-card", "font-mono");
  expect(must).not.toHaveClass("border-dashed");
  expect(screen.getByRole("button", { name: "Rule 4 is here (suggest): Cover" })).toHaveClass("border-should", "border-dashed");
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

test("a lit dot is tinted and bigger; pointing at or focusing a dot lights its rule", () => {
  const onLight = vi.fn();
  const { rerender } = render(<RuleDot dot={SOFT} picked={false} onLight={onLight} />);
  const dot = screen.getByRole("button");
  expect(dot).toHaveAttribute("data-lit", "false");
  fireEvent.pointerEnter(dot);
  expect(onLight).toHaveBeenLastCalledWith(4);
  fireEvent.pointerLeave(dot);
  expect(onLight).toHaveBeenLastCalledWith(null);
  fireEvent.focus(dot);
  expect(onLight).toHaveBeenLastCalledWith(4);
  rerender(<RuleDot dot={SOFT} picked={false} lit onLight={onLight} />);
  expect(screen.getByRole("button")).toHaveAttribute("data-lit", "true");
  expect(screen.getByRole("button")).toHaveClass("bg-tint-should", "ring-should", "scale-125");
});

test("dots are handed to the scene by key, wait off screen until placed, and a picked or lit one stands over the others", () => {
  const boxes = { current: new Map<string, HTMLElement>() };
  const view = (picked: number | null, lit: number | null = null) => (
    <DotLayer dots={[DOT, SOFT]} picked={picked} lit={lit} boxes={boxes} />
  );
  const { rerender, unmount } = render(view(null));
  expect([...boxes.current.keys()].sort()).toEqual(["dot-4-0", "dot-9-0"]);
  expect(boxes.current.get("dot-9-0")!.style.transform).toBe("translate(-9999px, -9999px)");
  const z = (key: string) => Number(boxes.current.get(key)!.style.zIndex);
  expect(z("dot-9-0")).toBe(z("dot-4-0"));
  rerender(view(9));
  expect(z("dot-9-0")).toBeGreaterThan(z("dot-4-0"));
  rerender(view(null, 4));
  expect(z("dot-4-0")).toBeGreaterThan(z("dot-9-0"));
  unmount();
  expect(boxes.current.size).toBe(0);
});

test("a dot placed by the scene keeps its place when the pick changes; the layer lets clicks through to the model", () => {
  const boxes = { current: new Map<string, HTMLElement>() };
  const { rerender } = render(<DotLayer dots={[DOT]} picked={null} boxes={boxes} />);
  boxes.current.get("dot-9-0")!.style.transform = "translate(120px, 80px)";
  rerender(<DotLayer dots={[DOT]} picked={9} boxes={boxes} />);
  expect(boxes.current.get("dot-9-0")!.style.transform).toBe("translate(120px, 80px)");
  expect(screen.getByTestId("ink-dots")).toHaveClass("pointer-events-none");
  expect(screen.getByRole("button")).toHaveClass("pointer-events-auto");
});

test("a dot names its rule in a tooltip, so a mouse user sees it before clicking", () => {
  render(<RuleDot dot={DOT} picked={false} />);
  expect(screen.getByRole("button")).toHaveAttribute("title", "9. Passages wide enough");
});
