import { PerspectiveCamera } from "three";
import { expect, test } from "vitest";
import { notePlace } from "./note-tracker";
import { LINE_HEIGHT_PX, PIN_PX, type InkNote } from "@/lib/ink-notes";

const line = { id: 1, text: "1. Spawns far apart", kind: "must" as const };
const note = (x: number, y: number, lines = 1): InkNote => ({ key: "k", x, y, lines: Array.from({ length: lines }, () => line) });

// Looking straight down at the middle of an 80 x 60 map from 100 m up, in a 1000 x 600 view.
function camera() {
  const cam = new PerspectiveCamera(55, 1000 / 600, 0.1, 2000);
  cam.position.set(40, 100, 30.01);
  cam.lookAt(40, 0, 30);
  cam.updateMatrixWorld();
  cam.updateProjectionMatrix();
  return cam;
}
const SIZE = { width: 1000, height: 600 };

test("the middle of the map is the middle of the view", () => {
  const place = notePlace(note(40, 30), camera(), SIZE);
  expect(place.x).toBeCloseTo(500, 0);
  expect(place.y).toBeCloseTo(300, 0);
  expect(place.behind).toBe(false);
});

test("layout x runs right and layout y runs down the screen", () => {
  const left = notePlace(note(20, 30), camera(), SIZE);
  const right = notePlace(note(60, 30), camera(), SIZE);
  const top = notePlace(note(40, 10), camera(), SIZE);
  const bottom = notePlace(note(40, 50), camera(), SIZE);
  expect(right.x).toBeGreaterThan(left.x);
  expect(bottom.y).toBeGreaterThan(top.y);
});

test("a chip with room above its spot stands above it, whole", () => {
  const place = notePlace(note(40, 40, 1), camera(), SIZE);
  expect(place.flip).toBe(false);
  expect(place.maxHeight).toBe(1 * LINE_HEIGHT_PX + 4);
});

test("a tall chip near the top hangs below its spot, whole when it fits there", () => {
  const cam = camera();
  const place = notePlace(note(40, 0, 5), cam, SIZE);
  expect(place.y).toBeLessThan(200);
  expect(place.flip).toBe(true);
  expect(place.maxHeight).toBe(5 * LINE_HEIGHT_PX + 4);
});

test("a chip that fits neither side keeps to the roomier one and scrolls inside the view", () => {
  const cam = camera();
  const tall = note(40, 30, 40); // 40 lines: taller than the view
  const place = notePlace(tall, cam, SIZE);
  const room = place.flip ? SIZE.height - place.y - 6 : place.y - 56;
  expect(place.maxHeight).toBeLessThan(40 * LINE_HEIGHT_PX);
  expect(place.maxHeight + PIN_PX + 8).toBeLessThanOrEqual(room + 1);
  expect(place.maxHeight).toBeGreaterThanOrEqual(54);
});

test("a spot behind the camera is marked so its box can be hidden", () => {
  const cam = camera();
  cam.position.set(40, 100, 30.01);
  cam.lookAt(40, 200, 30); // looking away from the floor
  cam.updateMatrixWorld();
  expect(notePlace(note(40, 30), cam, SIZE).behind).toBe(true);
});
