import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { expect, test, vi } from "vitest";
import type { RuleResult } from "@/lib/api";
import type { Layout } from "@/lib/layout";
import { Map2d, MapLegend } from "./map-2d";

const layout: Layout = {
  version: 1,
  size_m: [80, 60],
  walls: [
    { a: [0, 0], b: [10, 0] },
    { a: [10, 0], b: [10, 8] },
  ],
  covers: [
    { points: [[20, 15], [24, 15], [24, 19], [20, 19]], height: "low" },
    { points: [[40, 15], [44, 15], [44, 19], [40, 19]], height: "full" },
  ],
  markers: { spawn_a: [18, 26], spawn_b: [47, 19], objective: [44, 29] },
};

const rule = (id: number, over: Partial<RuleResult> = {}): RuleResult => ({
  id,
  name: `Name ${id}`,
  kind: "must",
  passed: false,
  value: 1,
  threshold: 0,
  unit: "m",
  explanation: `Explanation ${id}.`,
  location: [[30, 30]],
  ...over,
});

const kinds = (name: string) => document.querySelectorAll(`[data-kind="${name}"]`);

test("draws the walls, both covers and the three markers from the layout", () => {
  render(<Map2d layout={layout} />);
  const svg = screen.getByTestId("map-2d");
  expect(svg).toHaveAttribute("viewBox", "0 0 80 60");
  expect(svg).toHaveAccessibleName("Map, 80 by 60 metres, 2 walls, 2 covers");

  const walls = kinds("wall");
  expect(walls).toHaveLength(2);
  expect(walls[0]).toHaveAttribute("stroke-width", "0.4");
  expect(walls[1]).toHaveAttribute("x2", "10");
  expect(walls[1]).toHaveAttribute("y2", "8");

  expect(kinds("cover-low")).toHaveLength(1);
  expect(kinds("cover-full")).toHaveLength(1);
  expect(kinds("cover-low")[0]).toHaveAttribute("points", "20,15 24,15 24,19 20,19");
  // Low and full differ by more than colour: low cover is hatched, full cover solid.
  expect(kinds("cover-low")[0].getAttribute("fill")).toMatch(/^url\(#hatch-/);
  expect(kinds("cover-full")[0]).not.toHaveAttribute("fill");

  expect(screen.getByRole("img", { name: "Spawn A" })).toHaveTextContent("A");
  expect(screen.getByRole("img", { name: "Spawn B" })).toHaveTextContent("B");
  expect(screen.getByRole("img", { name: "Objective X" })).toHaveTextContent("X");
  expect(screen.getByRole("img", { name: "Spawn A" }).querySelector("circle")).toHaveAttribute("cx", "18");
});

test("without results there are no rule markers", () => {
  render(<Map2d layout={layout} />);
  expect(kinds("rule-marker")).toHaveLength(0);
});

test("failed rules get numbered markers; must and suggest differ; passing rules none", () => {
  const rules = [
    rule(2, { location: [[10, 40], [30, 40]] }),
    rule(4, { kind: "suggest", location: [[60, 40]] }),
    rule(6, { passed: true, kind: "suggest", location: [[60, 50]] }),
  ];
  const { rerender } = render(<Map2d layout={layout} rules={rules} />);
  const markers = kinds("rule-marker");
  expect(markers).toHaveLength(2);
  expect(document.querySelector('[data-kind="rule-marker"][data-rule="2"]')).toHaveAttribute("data-must", "true");
  expect(document.querySelector('[data-kind="rule-marker"][data-rule="4"]')).toHaveAttribute("data-must", "false");
  expect(document.querySelector('[data-kind="rule-marker"][data-rule="6"]')).toBeNull();
  // Calm until picked: no lines and no notes.
  expect(kinds("rule-line")).toHaveLength(0);
  expect(kinds("rule-note")).toHaveLength(0);

  // A picked two-point rule draws the line between its points and a note.
  rerender(<Map2d layout={layout} rules={rules} selected={2} />);
  const line = document.querySelector('[data-kind="rule-line"]');
  expect(line).toHaveAttribute("x1", "10");
  expect(line).toHaveAttribute("x2", "30");
  expect(line).toHaveAttribute("pointer-events", "none");
  expect(kinds("rule-note")[0]).toHaveTextContent("rule 2: 1 m");
  expect(kinds("rule-note")[0]).toHaveClass("font-medium");
  expect(kinds("rule-note")[0]).not.toHaveClass("font-hand");
  rerender(<Map2d layout={layout} rules={rules} selected={4} />);
  expect(kinds("rule-line")).toHaveLength(0); // a one-point rule has no line
  expect(kinds("rule-note")[0]).toHaveTextContent("rule 4: 1 m");
});

test("an approved fence is a rail along its long side, with posts at most 2.5 m apart", () => {
  const fenced: Layout = {
    ...layout,
    covers: [{ points: [[10, 30], [20, 30], [20, 30.4], [10, 30.4]], height: "low", fence: true }],
  };
  render(<Map2d layout={fenced} />);
  const fence = kinds("cover-low")[0];
  expect(fence).toHaveAttribute("data-fence", "true");
  const rail = fence.querySelector("line")!;
  expect([rail.getAttribute("x1"), rail.getAttribute("x2")].map(Number).sort((a, b) => a - b)).toEqual([10, 20]);
  expect(Number(rail.getAttribute("y1"))).toBeCloseTo(30.2);
  expect(fence.querySelectorAll("rect")).toHaveLength(5); // 10 m in 4 gaps of 2.5 m
});

test("a marker's accessible name and tooltip carry the rule name and explanation", async () => {
  render(<Map2d layout={layout} rules={[rule(2, { name: "Spawns can't see each other", explanation: "They are 34 m apart." })]} />);
  const marker = screen.getByRole("button", { name: /Rule 2/ });
  expect(marker).toHaveAccessibleName(
    "Rule 2 (must): Spawns can't see each other. They are 34 m apart.",
  );
  fireEvent.focus(marker);
  fireEvent.mouseEnter(marker);
  fireEvent.pointerEnter(marker);
  await waitFor(() =>
    expect(document.querySelector('[data-slot="tooltip-content"]')).toHaveTextContent(
      "Rule 2 (must): Spawns can't see each other. They are 34 m apart.",
    ),
  );
});

test("clicking or pressing Enter on a marker picks its rule", () => {
  const onSelect = vi.fn();
  render(<Map2d layout={layout} rules={[rule(5)]} onSelect={onSelect} />);
  const marker = screen.getByRole("button", { name: /Rule 5/ });
  fireEvent.click(marker);
  fireEvent.keyDown(marker, { key: "Enter" });
  expect(onSelect).toHaveBeenCalledTimes(2);
  expect(onSelect).toHaveBeenCalledWith(5);
});

test("picking a badge keeps focus on it; the badges stay in place and are not remounted", () => {
  const rules = [
    rule(1, { location: [[10, 40]] }),
    rule(2, { location: [[30, 40]] }),
    rule(3, { location: [[50, 40]] }),
  ];
  const Host = () => {
    const [picked, setPicked] = useState<number | null>(null);
    return <Map2d layout={layout} rules={rules} selected={picked} onSelect={(id) => setPicked((now) => (now === id ? null : id))} />;
  };
  render(<Host />);
  const order = () =>
    [...document.querySelectorAll('[data-kind="rule-marker"]')].map((m) => m.getAttribute("data-rule"));
  const first = order();
  const second = screen.getByRole("button", { name: /Rule 2/ });
  second.focus();
  fireEvent.keyDown(second, { key: "Enter" });

  expect(document.querySelector('[data-kind="rule-ring"]')).toBeInTheDocument();
  expect(order()).toEqual(first);
  expect(screen.getByRole("button", { name: /Rule 2/ })).toBe(second);
  expect(document.activeElement).toBe(second);
  fireEvent.click(second); // picking it off again
  expect(document.querySelector('[data-kind="rule-ring"]')).toBeNull();
  expect(document.activeElement).toBe(second);
});

test("kill zones: a cell for each cell with kills, darker for more, under the walls", () => {
  const killZones = { cell_m: 10, cols: 8, rows: 6, counts: [[0, 8, 0, 0, 0, 0, 0, 0], [2, 0, 0, 0, 0, 0, 0, 0]] };
  render(<Map2d layout={layout} killZones={killZones} />);
  const cells = [...kinds("kill-zone")];
  expect(cells.map((c) => c.getAttribute("data-kills"))).toEqual(["8", "2"]);
  expect(cells[0]).toHaveAttribute("x", "10");
  expect(cells[1]).toHaveAttribute("y", "10");
  expect(Number(cells[0].getAttribute("fill-opacity"))).toBeGreaterThan(Number(cells[1].getAttribute("fill-opacity")));
  expect(cells[0].compareDocumentPosition(kinds("wall")[0]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

test("without kill zones nothing is drawn, and the legend only names them when shown", () => {
  render(<Map2d layout={layout} />);
  expect(kinds("kill-zone")).toHaveLength(0);
  const { rerender } = render(<MapLegend />);
  expect(screen.queryByText(/Kill zones/)).not.toBeInTheDocument();
  rerender(<MapLegend killZones />);
  expect(screen.getByText("Kill zones (darker: more kills)")).toBeInTheDocument();
});
