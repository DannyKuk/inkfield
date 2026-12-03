import { Texture, Vector3, type Mesh, type MeshBasicMaterial } from "three";
import { afterEach, expect, test, vi } from "vitest";
import { buildInkModel, buildKillZones, LIGHT_INK } from "./ink-model";
import { buildSketchFloor, disposeSketchFloor, readSketchPref, writeSketchPref } from "./sketch-floor";

afterEach(() => {
  localStorage.clear();
  vi.restoreAllMocks();
});

/** The plane's corner at the picture corner (u, v) in model space; v = 1 is the picture's top. */
function cornerAt(mesh: Mesh, u: number, v: number): Vector3 {
  const position = mesh.geometry.getAttribute("position");
  const uv = mesh.geometry.getAttribute("uv");
  for (let i = 0; i < position.count; i++) {
    if (uv.getX(i) === u && uv.getY(i) === v) return new Vector3().fromBufferAttribute(position, i).add(mesh.position);
  }
  throw new Error("no such corner");
}

test("the picture's corners lie on the map's: top-left at (0, 0) m, bottom-right at the size", () => {
  const floor = buildSketchFloor(new Texture(), [40, 30]);
  const topLeft = cornerAt(floor, 0, 1);
  const bottomRight = cornerAt(floor, 1, 0);
  // layout (x, y) is model (x, z), y up
  expect([topLeft.x, topLeft.z]).toEqual([0, 0]);
  expect([bottomRight.x, bottomRight.z]).toEqual([40, 30]);
  const topRight = cornerAt(floor, 1, 1);
  expect([topRight.x, topRight.z]).toEqual([40, 0]);
});

test("it lies flat, just over the floor, facing up, and is named for the viewer", () => {
  const floor = buildSketchFloor(new Texture(), [40, 30]);
  expect(floor.name).toBe("sketch_floor");
  const position = floor.geometry.getAttribute("position");
  for (let i = 0; i < position.count; i++) expect(position.getY(i)).toBeCloseTo(0);
  expect(floor.position.y).toBeGreaterThan(0);
  expect(floor.position.y).toBeLessThan(0.03); // under the marker discs
  expect(floor.geometry.getAttribute("normal").getY(0)).toBeCloseTo(1);
});

test("disposing it leaves the texture alone", () => {
  const texture = new Texture();
  const dispose = vi.spyOn(texture, "dispose");
  const floor = buildSketchFloor(texture, [10, 10]);
  expect((floor.material as MeshBasicMaterial).map).toBe(texture);
  disposeSketchFloor(floor);
  expect(dispose).not.toHaveBeenCalled();
});

test("the choice is kept per run and is off when nothing was saved", () => {
  expect(readSketchPref("a")).toBe(false);
  writeSketchPref("a", true);
  expect(readSketchPref("a")).toBe(true);
  expect(readSketchPref("b")).toBe(false);
  writeSketchPref("a", false);
  expect(readSketchPref("a")).toBe(false);
});

test("blocked storage reads as off and does not throw on a write", () => {
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
    throw new Error("blocked");
  });
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new Error("blocked");
  });
  expect(readSketchPref("a")).toBe(false);
  expect(() => writeSketchPref("a", true)).not.toThrow();
});

test("the photo is drawn before the marker discs and the kill zones, so their fills show over it", () => {
  const floor = buildSketchFloor(new Texture(), [40, 30]);
  const model = buildInkModel(
    { version: 1, size_m: [40, 30], walls: [], covers: [], markers: { spawn_a: [5, 5], spawn_b: [30, 20], objective: [20, 15] } },
    LIGHT_INK,
  );
  const discs: Mesh[] = [];
  model.traverse((node) => node.name.endsWith("_disc") && discs.push(node as Mesh));
  expect(discs).toHaveLength(3);
  const zones = buildKillZones({ cell_m: 2, cols: 2, rows: 1, counts: [[3, 1]] }, [40, 30], LIGHT_INK.zone)!;
  for (const over of [...discs, zones]) {
    expect((over.material as MeshBasicMaterial).transparent).toBe(true);
    expect(floor.renderOrder).toBeLessThan(over.renderOrder);
  }
});
