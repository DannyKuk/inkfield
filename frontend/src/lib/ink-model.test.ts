import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { Box3, Color, Vector3, type BufferGeometry, type Mesh, type MeshBasicMaterial, type Object3D } from "three";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import {
  buildInkModel,
  buildKillZones,
  buildRemovedPieces,
  disposeModel,
  FULL_COVER_M,
  LIGHT_INK,
  LOW_COVER_M,
  mixHex,
  readInkPalette,
  BARRIER_HEIGHT_M,
  BARRIER_THICKNESS_M,
  WALL_HEIGHT_M,
} from "./ink-model";
import type { Layout } from "./layout";
import { EYE_HEIGHT_M, markerPosition, moveWalker, solids } from "./scene-view";

const LAYOUT: Layout = {
  version: 1,
  size_m: [40, 30],
  walls: [
    { a: [10, 10], b: [20, 10] },
    { a: [5, 5], b: [5, 5.01] }, // too short to build
  ],
  covers: [
    { points: [[2, 20], [4, 20], [4, 22], [2, 22]], height: "low" },
    { points: [[30, 20], [34, 20], [34, 26]], height: "full" },
    { points: [[10, 25], [16, 25], [16, 25.4], [10, 25.4]], height: "low", fence: true },
  ],
  markers: { spawn_a: [5, 25], spawn_b: [35, 5], objective: [20, 15] },
};

const named = (model: Object3D, name: string) => {
  const found: Object3D[] = [];
  model.traverse((node) => node.name === name && found.push(node));
  return found;
};
const boxOf = (node: Object3D) => new Box3().setFromObject(node);

beforeEach(() => {
  // jsdom has no 2D canvas: the letter badges are left out.
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
});

afterEach(() => {
  vi.restoreAllMocks();
  document.documentElement.removeAttribute("style");
  document.documentElement.classList.remove("dark");
});

describe("buildInkModel", () => {
  let model: Object3D;
  beforeEach(() => {
    model = buildInkModel(LAYOUT, LIGHT_INK);
    model.updateMatrixWorld(true);
  });

  test("a wall is 0.4 m thick and 3.5 m high, lengthened at both ends, where the layout has it (y is z)", () => {
    const walls = named(model, "wall");
    expect(walls).toHaveLength(1); // the 1 cm wall is skipped
    const box = boxOf(walls[0]);
    expect(box.min.toArray().map((n) => +n.toFixed(3))).toEqual([9.8, 0, 9.8]);
    expect(box.max.toArray().map((n) => +n.toFixed(3))).toEqual([20.2, WALL_HEIGHT_M, 10.2]);
  });

  test("cover stands on its outline at its height; a fence is low cover", () => {
    const [low] = named(model, "low_cover");
    const [full] = named(model, "full_cover");
    const [fence] = named(model, "fence");
    expect(boxOf(low).max.y).toBeCloseTo(LOW_COVER_M);
    expect(boxOf(low).min.toArray()).toEqual([2, 0, 20]);
    expect(boxOf(full).max.y).toBeCloseTo(FULL_COVER_M);
    expect(boxOf(full).max.z).toBeCloseTo(26);
    expect(boxOf(fence).max.y).toBeCloseTo(LOW_COVER_M);
  });

  test("the floor is a sheet just under y = 0 covering the map", () => {
    const box = boxOf(named(model, "floor")[0]);
    expect(box.max.y).toBeCloseTo(0);
    expect(box.min.x).toBeLessThan(0);
    expect(box.max.x).toBeGreaterThan(40);
    expect(box.max.z).toBeGreaterThan(30);
  });

  test("markers are found by name where the layout puts them, so walk starts at spawn A", () => {
    const spawn = markerPosition(model, "spawn_a")!;
    expect([spawn.x, spawn.z]).toEqual([5, 25]);
    const x = markerPosition(model, "objective")!;
    expect([x.x, x.z]).toEqual([20, 15]);
  });

  test("the walker bumps into walls and cover only, not the floor, markers or lines", () => {
    expect(solids(model).map((m) => m.name).sort()).toEqual(["fence", "full_cover", "low_cover", "wall"]);
  });

  test("tops are paper, sides a shade, edges ink", () => {
    const wall = named(model, "wall")[0] as Mesh;
    const [top, side] = wall.material as MeshBasicMaterial[];
    expect(`#${top.color.getHexString()}`).toBe(LIGHT_INK.paper);
    expect(`#${side.color.getHexString()}`).toBe(LIGHT_INK.side);
    const edges = named(model, "ink_edges")[0] as Mesh;
    expect(`#${(edges.material as MeshBasicMaterial).color.getHexString()}`).toBe(LIGHT_INK.ink);
    expect((edges.geometry as BufferGeometry).getAttribute("instanceStart").count).toBeGreaterThan(40);
  });

  test("the whiteboard sample builds every wall and cover", () => {
    const layout = JSON.parse(
      readFileSync(resolve(process.cwd(), "../backend/tests/fixtures/whiteboard-sketch.layout.json"), "utf8"),
    ) as Layout;
    const sample = buildInkModel(layout, LIGHT_INK);
    expect(named(sample, "wall")).toHaveLength(layout.walls.length);
    expect(solids(sample)).toHaveLength(layout.walls.length + layout.covers.length);
    const size = boxOf(named(sample, "floor")[0]).getSize(new Vector3());
    expect(size.x).toBeGreaterThan(layout.size_m[0]);
  });
});

describe("barriers", () => {
  const BARRIERS: [[number, number], [number, number]][] = [
    [[0, 30], [40, 30]],
    [[40, 0], [40, 0.01]], // too short to build
    [[0, 0], [0, 30]],
  ];
  const withBarriers = () => {
    const model = buildInkModel(LAYOUT, LIGHT_INK, BARRIERS);
    model.updateMatrixWorld(true);
    return model;
  };

  test("a map without any draws none", () => {
    expect(named(buildInkModel(LAYOUT, LIGHT_INK), "barrier")).toHaveLength(0);
  });

  test("each line is a low thin fence on it, and a stub is skipped", () => {
    const fences = named(withBarriers(), "barrier");
    expect(fences).toHaveLength(2);
    const bottom = boxOf(fences[0]);
    expect(bottom.min.toArray().map((n) => +n.toFixed(3) + 0)).toEqual([-0.06, 0, 29.94]);
    expect(bottom.max.toArray().map((n) => +n.toFixed(3))).toEqual([40.06, BARRIER_HEIGHT_M, 30.06]);
    expect(BARRIER_HEIGHT_M).toBeLessThan(WALL_HEIGHT_M);
    expect(BARRIER_THICKNESS_M).toBeLessThan(0.4);
  });

  test("the walker stops at a fence and cannot cross the map's edge", () => {
    const blocks = solids(withBarriers());
    expect(blocks.map((m) => m.name)).toContain("barrier");
    const down = new Vector3(8, EYE_HEIGHT_M, 27);
    moveWalker(down, 0, 10, blocks); // toward the fence at z = 30
    expect(down.z).toBeLessThan(29.94);
    expect(down.z).toBeGreaterThan(29.4);
    const left = new Vector3(3, EYE_HEIGHT_M, 15);
    moveWalker(left, -10, 0, blocks); // toward the fence at x = 0
    expect(left.x).toBeGreaterThan(0.4);
    expect(left.x).toBeLessThan(0.6);
  });

  test("without the fences the walker walks through the edge", () => {
    const at = new Vector3(8, EYE_HEIGHT_M, 27);
    moveWalker(at, 0, 10, solids(buildInkModel(LAYOUT, LIGHT_INK)));
    expect(at.z).toBeCloseTo(37);
  });
});

describe("buildKillZones", () => {
  test("one tinted square per cell with kills, darker where more died, just above the floor", () => {
    const zones = { cell_m: 2, cols: 3, rows: 2, counts: [[0, 4, 0], [1, 0, 0]] };
    const mesh = buildKillZones(zones, [6, 4], "#a3329b")!;
    const position = mesh.geometry.getAttribute("position");
    const color = mesh.geometry.getAttribute("color");
    expect(position.count).toBe(12); // two cells, two triangles each
    expect(color.itemSize).toBe(4);
    expect(color.getW(0)).toBeCloseTo(0.8); // the busiest cell
    expect(color.getW(6)).toBeCloseTo(0.5); // a quarter of it
    // Stored linear, so it renders as the token's sRGB colour.
    expect(new Color().setRGB(color.getX(0), color.getY(0), color.getZ(0)).getHexString()).toBe("a3329b");
    expect(position.getY(0)).toBeGreaterThan(0);
    expect(new Box3().setFromBufferAttribute(position as never).max.x).toBe(4);
  });

  test("no kills, nothing drawn", () => {
    expect(buildKillZones({ cell_m: 2, cols: 1, rows: 1, counts: [[0]] }, [2, 2], "#a3329b")).toBeNull();
  });
});

describe("buildRemovedPieces", () => {
  const square: [number, number][] = [[2, 2], [4, 2], [4, 4], [2, 4]];

  test("a removed cover and a wall span are dashed red outlines with a faint fill, drawn just above the floor", () => {
    const group = buildRemovedPieces({ covers: [square], walls: [{ a: [10, 0], b: [10, 6] }] }, "#c2181d")!;
    const lines = group.getObjectByName("removed_lines") as unknown as { material: { dashed: boolean; color: Color } };
    expect(lines.material.dashed).toBe(true);
    expect(lines.material.color.getHexString()).toBe("c2181d");
    const fill = group.getObjectByName("removed_fill") as Mesh;
    expect((fill.material as MeshBasicMaterial).opacity).toBeLessThan(0.2);
    // The wall's box is two pieces (triangles) in the fill, the cover two more.
    expect(fill.geometry.getAttribute("position").count).toBe(12);
    expect(fill.geometry.getAttribute("position").getY(0)).toBeGreaterThan(0);
  });

  test("a concave cover is filled without covering its notch", () => {
    const ell: [number, number][] = [[6, 0], [6, 2], [2, 2], [2, 6], [0, 6], [0, 0]];
    const fill = buildRemovedPieces({ covers: [ell], walls: [] }, "#c2181d")!.getObjectByName("removed_fill") as Mesh;
    const p = fill.geometry.getAttribute("position");
    let area = 0;
    for (let i = 0; i < p.count; i += 3) {
      area += Math.abs((p.getX(i + 1) - p.getX(i)) * (p.getZ(i + 2) - p.getZ(i)) - (p.getX(i + 2) - p.getX(i)) * (p.getZ(i + 1) - p.getZ(i))) / 2;
    }
    expect(area).toBeCloseTo(20);
  });

  test("nothing removed, nothing drawn", () => {
    expect(buildRemovedPieces({ covers: [], walls: [] }, "#c2181d")).toBeNull();
  });
});

describe("palette", () => {
  test("mixHex blends two colours", () => {
    expect(mixHex("#000000", "#ffffff", 0.5)).toBe("#808080");
    expect(mixHex("#fbfcfd", "#33379b", 0)).toBe("#fbfcfd");
  });

  test("reads the page's tokens, with blueprint markers in dark mode", () => {
    const root = document.documentElement;
    root.style.setProperty("--card", "#131a29");
    root.style.setProperty("--foreground", "#e7ebf5");
    root.style.setProperty("--primary", "#a3b2fe");
    root.classList.add("dark");
    const palette = readInkPalette();
    expect(palette.paper).toBe("#131a29");
    expect(palette.ink).toBe("#e7ebf5");
    expect(palette.side).toBe(mixHex("#131a29", "#a3b2fe", 0.2));
    expect(palette.spawnA).toBe("#0ea5e9");
  });

  test("falls back to the light palette where tokens are missing", () => {
    expect(readInkPalette()).toEqual(LIGHT_INK);
  });
});

test("disposeModel frees geometries and materials", () => {
  const model = buildInkModel(LAYOUT, LIGHT_INK);
  const wall = named(model, "wall")[0] as Mesh;
  const geometry = vi.spyOn(wall.geometry, "dispose");
  const material = vi.spyOn((wall.material as MeshBasicMaterial[])[1], "dispose");
  disposeModel(model);
  expect(geometry).toHaveBeenCalled();
  expect(material).toHaveBeenCalled();
});
