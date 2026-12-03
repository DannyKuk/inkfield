import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { Box3, PerspectiveCamera, Vector3 } from "three";
import { expect, test } from "vitest";
import { dotPlace, viewShift } from "./dot-tracker";
import { buildInkModel, disposeModel, LIGHT_INK } from "@/lib/ink-model";
import type { Layout } from "@/lib/layout";
import { FOV_DEG, NOTE_COLUMN_PX, NOTE_LIST_PX, noteColumn, orbitPose } from "@/lib/scene-view";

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
  const place = dotPlace({ x: 40, y: 30 }, camera(), SIZE);
  expect(place.x).toBeCloseTo(500, 0);
  expect(place.y).toBeCloseTo(300, 0);
  expect(place.behind).toBe(false);
});

test("layout x runs right and layout y runs down the screen", () => {
  const cam = camera();
  expect(dotPlace({ x: 60, y: 30 }, cam, SIZE).x).toBeGreaterThan(dotPlace({ x: 20, y: 30 }, cam, SIZE).x);
  expect(dotPlace({ x: 40, y: 50 }, cam, SIZE).y).toBeGreaterThan(dotPlace({ x: 40, y: 10 }, cam, SIZE).y);
});

test("a spot behind the camera is marked so its box can be hidden", () => {
  const cam = camera();
  cam.lookAt(40, 200, 30); // looking away from the floor
  cam.updateMatrixWorld();
  expect(dotPlace({ x: 40, y: 30 }, cam, SIZE).behind).toBe(true);
});

test("the column is the list and a gap each side; a panel too narrow to spare it keeps none", () => {
  expect(NOTE_COLUMN_PX).toBe(NOTE_LIST_PX + 16);
  expect(noteColumn(1030)).toBe(NOTE_COLUMN_PX);
  expect(noteColumn(2 * NOTE_COLUMN_PX)).toBe(NOTE_COLUMN_PX);
  expect(noteColumn(2 * NOTE_COLUMN_PX - 1)).toBe(0);
  expect(viewShift(1030, true)).toBe(NOTE_COLUMN_PX / 2);
  expect(viewShift(1030, false)).toBe(0);
  expect(viewShift(300, true)).toBe(0);
});

test("a dot follows the shifted picture, so it stays on its spot", () => {
  const cam = camera();
  const before = dotPlace({ x: 40, y: 30 }, cam, SIZE).x;
  cam.setViewOffset(SIZE.width, SIZE.height, -viewShift(SIZE.width, true), 0, SIZE.width, SIZE.height);
  expect(dotPlace({ x: 40, y: 30 }, cam, SIZE).x).toBeCloseTo(before + NOTE_COLUMN_PX / 2, 3);
});

const PAPER: Layout = JSON.parse(
  readFileSync(resolve(process.cwd(), "../backend/tests/fixtures/paper-sketch.layout.json"), "utf8"),
);

// Where the model's box lands on screen at the default orbit view the scene sets up for a panel of this size.
function onScreen(box: Box3, width: number, height: number, notesShown: boolean) {
  const column = noteColumn(width);
  const pose = orbitPose(box, (width - column) / height, column > 0);
  const cam = new PerspectiveCamera(FOV_DEG, width / height, 0.1, 2000);
  cam.position.copy(pose.position);
  cam.lookAt(pose.target);
  const shift = viewShift(width, notesShown);
  if (shift) cam.setViewOffset(width, height, -shift, 0, width, height);
  cam.updateMatrixWorld();
  cam.updateProjectionMatrix();
  const xs: number[] = [];
  const ys: number[] = [];
  for (const x of [box.min.x, box.max.x])
    for (const y of [box.min.y, box.max.y])
      for (const z of [box.min.z, box.max.z]) {
        const p = new Vector3(x, y, z).project(cam);
        xs.push(((p.x + 1) / 2) * width);
        ys.push(((1 - p.y) / 2) * height);
      }
  return { left: Math.min(...xs), right: Math.max(...xs), top: Math.min(...ys), bottom: Math.max(...ys), column };
}

test("at the default view the paper sketch, walls and all, stays right of the notes column and inside the panel", () => {
  const model = buildInkModel(PAPER, LIGHT_INK);
  const box = new Box3().setFromObject(model);
  // the run view's panel on a wide screen, on a 1000 px window, a narrow one, and the narrowest that keeps a column
  for (const [width, height] of [
    [1030, 320],
    [958, 539],
    [600, 320],
    [2 * NOTE_COLUMN_PX, 320],
  ]) {
    const seen = onScreen(box, width, height, true);
    expect(seen.column, `${width} x ${height}`).toBe(NOTE_COLUMN_PX);
    expect(seen.left, `${width} x ${height}`).toBeGreaterThanOrEqual(NOTE_COLUMN_PX);
    expect(seen.right, `${width} x ${height}`).toBeLessThanOrEqual(width);
    expect(seen.top, `${width} x ${height}`).toBeGreaterThanOrEqual(0);
    expect(seen.bottom, `${width} x ${height}`).toBeLessThanOrEqual(height);
  }
  disposeModel(model);
});

test("with the notes hidden the model is centred in the whole panel again", () => {
  const model = buildInkModel(PAPER, LIGHT_INK);
  const box = new Box3().setFromObject(model);
  const seen = onScreen(box, 1030, 320, false);
  expect((seen.left + seen.right) / 2).toBeCloseTo(515, -1);
  disposeModel(model);
});
