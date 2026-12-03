import { act, render, screen } from "@testing-library/react";
import { Box3, type Mesh, type Object3D } from "three";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { EditorPreview, PREVIEW_DELAY_MS } from "./editor-preview";
import type { Draft } from "@/lib/editor";
import { FULL_COVER_M, LIGHT_INK, LOW_COVER_M, WALL_HEIGHT_M, buildInkModel } from "@/lib/ink-model";

// jsdom has no WebGL: the scene is a stand-in that keeps the model it was given and counts its parts.
const seen = vi.hoisted(() => ({ models: [] as Object3D[], props: null as null | { mode: string; sky: string | null } }));
const gl = vi.hoisted(() => ({ on: true }));
vi.mock("@/components/three-scene", () => ({
  default: ({ model, mode, sky }: { model: Object3D; mode: string; sky: string | null }) => {
    if (seen.models.at(-1) !== model) seen.models.push(model);
    seen.props = { mode, sky };
    return <div data-testid="scene">{count(model, "wall")} walls</div>;
  },
}));
vi.mock("@/lib/webgl", () => ({ useWebgl: () => gl.on }));

const count = (model: Object3D, name: string) => model.children.filter((c) => c.name === name).length;
const heightOf = (node: Object3D) => new Box3().setFromObject(node).max.y;
const named = (model: Object3D, name: string) => model.children.filter((c) => c.name === name);

const square = (x: number, y: number): Draft["covers"][number]["points"] => [
  [x, y],
  [x + 4, y],
  [x + 4, y + 4],
  [x, y + 4],
];

const DRAFT: Draft = {
  version: 1,
  size_m: [80, 60],
  walls: [
    { a: [10, 10], b: [30, 10] },
    { a: [30, 10], b: [30, 30] },
  ],
  covers: [
    { points: square(40, 10), height: "full" },
    { points: square(50, 10), height: "low" },
    { points: square(60, 10), height: "low" },
    { points: [[10, 40], [30, 40], [30, 40.4], [10, 40.4]], height: "low", fence: true },
  ],
  markers: { spawn_a: [5, 5], spawn_b: [70, 50], objective: [40, 30] },
};

beforeEach(() => {
  seen.models = [];
  seen.props = null;
  gl.on = true;
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null); // the badges keep to the pins
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

// The scene loads lazily; once it shows, timers can be faked for the debounce.
async function shown(draft: Draft) {
  const view = render(<EditorPreview draft={draft} />);
  await screen.findByTestId("scene");
  vi.useFakeTimers();
  return view;
}

test("the layout becomes walls and fences as blocks, covers as boxes at their height, and A, B and X pads", () => {
  const model = buildInkModel(DRAFT, LIGHT_INK);
  expect(count(model, "wall")).toBe(2);
  expect(count(model, "fence")).toBe(1);
  expect(count(model, "full_cover")).toBe(1);
  expect(count(model, "low_cover")).toBe(2);
  expect(count(model, "floor")).toBe(1);
  for (const pad of ["spawn_a", "spawn_b", "objective"]) expect(count(model, pad)).toBe(1);

  for (const wall of named(model, "wall")) expect(heightOf(wall)).toBeCloseTo(WALL_HEIGHT_M);
  expect(heightOf(named(model, "full_cover")[0])).toBeCloseTo(FULL_COVER_M);
  for (const low of [...named(model, "low_cover"), ...named(model, "fence")]) expect(heightOf(low)).toBeCloseTo(LOW_COVER_M);
  expect(FULL_COVER_M).toBeGreaterThan(LOW_COVER_M);
  expect(WALL_HEIGHT_M).toBeGreaterThan(FULL_COVER_M);
});

test("a pad sits where its marker is, and a draft with a marker missing just leaves that pad out", () => {
  const model = buildInkModel({ ...DRAFT, markers: { spawn_a: [5, 5], objective: [40, 30] } }, LIGHT_INK);
  expect(count(model, "spawn_b")).toBe(0);
  const [pad] = named(model, "objective");
  expect([pad.position.x, pad.position.z]).toEqual([40, 30]);
  expect(buildInkModel({ ...DRAFT, markers: {} }, LIGHT_INK).children.some((c) => c.name.startsWith("spawn"))).toBe(false);
});

test("a blank map is still a floor to look at", () => {
  const model = buildInkModel({ ...DRAFT, walls: [], covers: [], markers: {} }, LIGHT_INK);
  expect(model.children.map((c) => c.name).filter((n) => n !== "ink_edges")).toEqual(["floor"]);
});

test("the preview shows the draft in an orbit view, with a line saying it is a preview and when the scene is built", async () => {
  await shown(DRAFT);
  expect(screen.getByRole("region", { name: "3D preview" })).toBeInTheDocument();
  expect(screen.getByTestId("scene")).toHaveTextContent("2 walls");
  expect(seen.props).toEqual({ mode: "orbit", sky: null });
  expect(screen.getByText(/quick preview of your edits/i)).toHaveTextContent("The themed scene is built when you save.");
});

test("an edit shows after a moment, and edits in a quick run rebuild the model once", async () => {
  const { rerender } = await shown(DRAFT);
  expect(seen.models).toHaveLength(1);
  const more = (n: number): Draft => ({ ...DRAFT, walls: [...DRAFT.walls, ...Array(n).fill({ a: [1, 1], b: [9, 1] })] });
  rerender(<EditorPreview draft={more(1)} />);
  act(() => void vi.advanceTimersByTime(PREVIEW_DELAY_MS - 10));
  rerender(<EditorPreview draft={more(2)} />);
  act(() => void vi.advanceTimersByTime(PREVIEW_DELAY_MS - 10));
  rerender(<EditorPreview draft={more(3)} />);
  expect(seen.models).toHaveLength(1);
  expect(screen.getByTestId("scene")).toHaveTextContent("2 walls");
  act(() => void vi.advanceTimersByTime(PREVIEW_DELAY_MS));
  expect(seen.models).toHaveLength(2);
  expect(screen.getByTestId("scene")).toHaveTextContent("5 walls");
});

test("each rebuild frees the model before it, and unmounting frees the last", async () => {
  const { rerender, unmount } = await shown(DRAFT);
  const first = seen.models[0];
  const freed = (model: Object3D) => vi.spyOn((model.children[0] as Mesh).geometry, "dispose");
  const firstFreed = freed(first);
  rerender(<EditorPreview draft={{ ...DRAFT, walls: [] }} />);
  expect(firstFreed).not.toHaveBeenCalled(); // still on screen until the new one is ready
  act(() => void vi.advanceTimersByTime(PREVIEW_DELAY_MS));
  const second = seen.models[1];
  expect(firstFreed).toHaveBeenCalled();
  expect(count(second, "wall")).toBe(0);
  const secondFreed = freed(second);
  unmount();
  expect(secondFreed).toHaveBeenCalled();
});

test("without WebGL the sheet says so and builds no model", () => {
  gl.on = false;
  render(<EditorPreview draft={DRAFT} />);
  expect(screen.getByRole("note")).toHaveTextContent("3D preview unavailable");
  expect(screen.queryByTestId("scene")).not.toBeInTheDocument();
});
