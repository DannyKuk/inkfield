import { BoxGeometry, Group, Mesh, MeshStandardMaterial, Texture } from "three";
import { expect, test, vi } from "vitest";
import { floorTexture, seeded, styleModel } from "./floor-texture";

function scene() {
  const floor = new Mesh(new BoxGeometry(88, 0.1, 53), new MeshStandardMaterial({ color: "#404040" }));
  floor.name = "floor-col";
  const wall = new Mesh(new BoxGeometry(5, 3, 0.4), new MeshStandardMaterial({ color: "#aaaaaa" }));
  wall.name = "wall-col";
  const model = new Group();
  model.add(floor, wall);
  return { model, floor, wall };
}

const LOOK = { floor: "#808080", floorKind: "concrete" as const };

test("every part casts and receives shadows, and the floor is laid with its picture from above", () => {
  const { model, floor, wall } = scene();
  const make = vi.fn(() => new Texture());
  styleModel(model, LOOK, make);
  expect(floor.castShadow && floor.receiveShadow && wall.castShadow && wall.receiveShadow).toBe(true);
  expect(make).toHaveBeenCalledWith("concrete", "#808080", expect.closeTo(88, 3), expect.closeTo(53, 3));
  expect((floor.material as MeshStandardMaterial).map).toBeInstanceOf(Texture);
  expect((wall.material as MeshStandardMaterial).map).toBeNull();
  const uv = floor.geometry.getAttribute("uv");
  const range = Array.from({ length: uv.count }, (_, i) => [uv.getX(i), uv.getY(i)]).flat();
  expect(Math.min(...range)).toBeCloseTo(0);
  expect(Math.max(...range)).toBeCloseTo(1);
});

test("running it again on the same model changes nothing, a new look redraws the floor", () => {
  const { model, floor } = scene();
  const make = vi.fn(() => new Texture());
  styleModel(model, LOOK, make);
  const first = (floor.material as MeshStandardMaterial).map;
  styleModel(model, LOOK, make);
  expect(make).toHaveBeenCalledTimes(1);
  expect((floor.material as MeshStandardMaterial).map).toBe(first);
  styleModel(model, { ...LOOK, floor: "#606060" }, make);
  expect(make).toHaveBeenCalledTimes(2);
});

test("a plain look keeps the file's floor, and a missing picture leaves the colour alone", () => {
  const plain = scene();
  const make = vi.fn(() => new Texture());
  styleModel(plain.model, { floor: "#808080", floorKind: "plain" }, make);
  expect(make).not.toHaveBeenCalled();
  const none = scene();
  styleModel(none.model, LOOK, () => null);
  expect((none.floor.material as MeshStandardMaterial).map).toBeNull();
  expect((none.floor.material as MeshStandardMaterial).color.getHexString()).toBe("404040");
});

test("the seeded source repeats itself", () => {
  const [a, b] = [seeded(3), seeded(3)];
  expect([a(), a(), a()]).toEqual([b(), b(), b()]);
  expect(seeded(4)()).not.toBe(seeded(3)());
});

test("without a canvas there is no picture, and no error", () => {
  vi.stubGlobal("document", undefined);
  expect(floorTexture("sand", "#c9a574", 88, 53)).toBeNull();
  vi.unstubAllGlobals();
});
