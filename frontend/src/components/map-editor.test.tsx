import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import type { Layout } from "@/lib/layout";
import { MapEditor } from "./map-editor";

const layout: Layout = {
  version: 1,
  size_m: [80, 60],
  walls: [{ a: [10, 10], b: [30, 10] }],
  covers: [{ points: [[20, 15], [24, 15], [24, 19], [20, 19]], height: "low" }],
  markers: { spawn_a: [18, 26], spawn_b: [47, 19], objective: [44, 29] },
};

// The canvas shows -2..82 by -2..62 m across 840 x 640 px: 10 px per metre.
const RECT = { left: 0, top: 0, width: 840, height: 640, right: 840, bottom: 640, x: 0, y: 0, toJSON: () => ({}) };
const px = (m: number) => (m + 2) * 10;
const canvas = () => screen.getByTestId("map-editor-canvas");
const pointer = (type: "pointerDown" | "pointerMove" | "pointerUp", x: number, y: number, init: object = {}) =>
  fireEvent[type](canvas(), { clientX: px(x), clientY: px(y), button: 0, pointerId: 1, ...init });
const tap = (x: number, y: number) => {
  pointer("pointerDown", x, y);
  pointer("pointerUp", x, y);
};
const kinds = (name: string) => document.querySelectorAll(`[data-kind="${name}"]`);

beforeEach(() => {
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue(RECT);
});

test("has the eight tools, Select first and chosen", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  const tools = within(screen.getByRole("group", { name: "Tools" })).getAllByRole("button");
  expect(tools.map((t) => t.textContent)).toEqual(["Select", "Wall", "Low", "Full", "A", "B", "X", "Erase"]);
  expect(screen.getByRole("button", { name: "Select" })).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(screen.getByRole("button", { name: "Wall" }));
  expect(screen.getByRole("button", { name: "Wall" })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByRole("button", { name: "Select" })).toHaveAttribute("aria-pressed", "false");
});

test("draws the map being edited", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  expect(canvas()).toHaveAttribute("viewBox", "-2 -2 84 64");
  expect(kinds("wall")).toHaveLength(1);
  expect(kinds("cover-low")).toHaveLength(1);
  expect(screen.getByRole("img", { name: "Objective X" })).toBeInTheDocument();
});

test("status line: cursor in metres, snap size, map size", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  const status = screen.getByTestId("editor-status");
  expect(status).toHaveTextContent("Cursor off the map");
  expect(status).toHaveTextContent("snap 0.5 m");
  expect(status).toHaveTextContent("Map 80 × 60 m");
  pointer("pointerMove", 12.4, 8);
  expect(status).toHaveTextContent("12.4 m, 8.0 m");
  fireEvent.click(screen.getByRole("button", { name: "Wall" }));
  pointer("pointerMove", 40.3, 20.2); // the wall tool shows where the click would land
  expect(status).toHaveTextContent("40.5 m, 20.0 m");
  pointer("pointerMove", -1, 5); // in the margin, off the map
  expect(status).toHaveTextContent("Cursor off the map");
});

test("the Wall tool adds a wall with two clicks", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  fireEvent.click(screen.getByRole("button", { name: "Wall" }));
  tap(50, 40);
  expect(kinds("wall")).toHaveLength(1);
  tap(60, 40);
  expect(kinds("wall")).toHaveLength(2);
});

test("a second A is refused with the reason at the cursor; after erasing the first, A is placed", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  const spawnA = () => screen.getByRole("img", { name: "Spawn A" }).querySelector("circle");
  fireEvent.click(screen.getByRole("button", { name: "A" }));
  tap(60, 40);
  expect(screen.getByRole("status")).toHaveTextContent("There's already an A.");
  expect(spawnA()).toHaveAttribute("cx", "18");
  fireEvent.click(screen.getByRole("button", { name: "Erase" }));
  tap(18, 26);
  expect(screen.queryByRole("img", { name: "Spawn A" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "A" }));
  tap(60, 40);
  expect(spawnA()).toHaveAttribute("cx", "60");
});

test("Erase removes what is under the cursor", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  fireEvent.click(screen.getByRole("button", { name: "Erase" }));
  tap(20, 10);
  expect(kinds("wall")).toHaveLength(0);
});

test("Select drags a marker in one step", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  pointer("pointerDown", 18, 26);
  pointer("pointerMove", 25, 26);
  pointer("pointerUp", 25, 26);
  expect(screen.getByRole("img", { name: "Spawn A" }).querySelector("circle")).toHaveAttribute("cx", "25");
});

test("an empty map says how to start", () => {
  render(<MapEditor layout={{ ...layout, walls: [], covers: [] }} onCancel={() => {}} />);
  expect(screen.getByText("Pick a tool and click on the map to start.")).toBeInTheDocument();
});

test("zoom buttons and the wheel change the zoom, and the box follows", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  const reset = screen.getByRole("button", { name: "Zoom to fit the whole map" });
  expect(reset).toHaveTextContent("100%");
  expect(screen.getByRole("button", { name: "Zoom out" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
  expect(reset).toHaveTextContent("125%");
  expect(canvas().getAttribute("viewBox")).toMatch(/ 67\.2 51\.2$/); // 84 x 64 m seen at 125%
  fireEvent.wheel(canvas(), { deltaY: -400, clientX: 420, clientY: 320 });
  expect(Number.parseInt(reset.textContent ?? "", 10)).toBeGreaterThan(125);
  fireEvent.click(reset);
  expect(reset).toHaveTextContent("100%");
});

test("pan: Space and drag moves the window when zoomed in", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
  fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
  const before = canvas().getAttribute("viewBox");
  fireEvent.keyDown(window, { code: "Space" });
  pointer("pointerDown", 10, 10);
  pointer("pointerMove", 5, 5);
  pointer("pointerUp", 5, 5);
  fireEvent.keyUp(window, { code: "Space" });
  expect(canvas().getAttribute("viewBox")).not.toBe(before);
  expect(kinds("wall")).toHaveLength(1); // the drag drew and moved nothing
});

test("Cancel with no edits leaves at once", () => {
  const onCancel = vi.fn();
  render(<MapEditor layout={layout} onCancel={onCancel} />);
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(onCancel).toHaveBeenCalledOnce();
  expect(screen.queryByText("Discard your changes?")).not.toBeInTheDocument();
});

test("Cancel with unsaved edits asks first; Keep editing stays, Discard leaves", () => {
  const onCancel = vi.fn();
  render(<MapEditor layout={layout} onCancel={onCancel} />);
  fireEvent.click(screen.getByRole("button", { name: "Wall" }));
  tap(50, 40);
  tap(60, 40);
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(screen.getByText("Discard your changes?")).toBeInTheDocument();
  expect(onCancel).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
  expect(onCancel).not.toHaveBeenCalled();
  expect(kinds("wall")).toHaveLength(2);
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  fireEvent.click(screen.getByRole("button", { name: "Discard" }));
  expect(onCancel).toHaveBeenCalledOnce();
});

test("the footer hook gets the edited map and whether it changed", () => {
  const footer = vi.fn(() => null);
  render(<MapEditor layout={layout} onCancel={() => {}} footer={footer} />);
  expect(footer).toHaveBeenLastCalledWith(expect.objectContaining({ walls: layout.walls }), false);
  fireEvent.click(screen.getByRole("button", { name: "Erase" }));
  tap(20, 10);
  expect(footer).toHaveBeenLastCalledWith(expect.objectContaining({ walls: [] }), true);
});
