import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { DotLayer, RuleDot } from "./ink-notes";
import type { InkDot } from "@/lib/ink-notes";

test("pressing a dot does not start an orbit drag", () => {
  const outer = vi.fn();
  render(
    <div onPointerDown={outer}>
      <RuleDot dot={DOT} picked={false} />
    </div>,
  );
  fireEvent.pointerDown(screen.getByRole("button", { name: /is here/ }));
  expect(outer).not.toHaveBeenCalled();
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
