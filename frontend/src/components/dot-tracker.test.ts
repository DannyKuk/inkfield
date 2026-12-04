import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { Box3, PerspectiveCamera, Vector3 } from "three";
import { expect, test } from "vitest";
import { dotPlace } from "./dot-tracker";
import { buildInkModel, disposeModel, LIGHT_INK } from "@/lib/ink-model";
import type { Layout } from "@/lib/layout";
import { fitsInside, FOV_DEG, framedPose, freeBands, NOTE_COLUMN_PX, NOTE_LIST_PX, noteColumn, pictureShift, type Frame } from "@/lib/scene-view";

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

test("the column is the list and a gap each side; a panel too narrow or too short to spare a band keeps none", () => {
  expect(NOTE_COLUMN_PX).toBe(NOTE_LIST_PX + 16);
  expect(noteColumn(1030)).toBe(NOTE_COLUMN_PX);
  expect(noteColumn(2 * NOTE_COLUMN_PX)).toBe(NOTE_COLUMN_PX);
  expect(noteColumn(2 * NOTE_COLUMN_PX - 1)).toBe(0);
  expect(freeBands(1030, 320, FRAME)).toEqual({ left: NOTE_COLUMN_PX, sheetLeft: 0, right: 0, top: 48, bottom: 44 });
  expect(freeBands(1030, 2 * (48 + 44), FRAME)).toEqual({ left: NOTE_COLUMN_PX, sheetLeft: 0, right: 0, top: 48, bottom: 44 });
  expect(freeBands(1030, 2 * (48 + 44) - 1, FRAME)).toEqual({ left: NOTE_COLUMN_PX, sheetLeft: 0, right: 0, top: 0, bottom: 0 });
  expect(freeBands(300, 320, FRAME)).toEqual({ left: 0, sheetLeft: 0, right: 0, top: 48, bottom: 44 });
});

test("the picture moves right by half the column while the list may show, and by half the difference of the bands", () => {
  const bands = freeBands(1030, 320, FRAME);
  expect(pictureShift(bands, true)).toEqual({ x: NOTE_COLUMN_PX / 2, y: 2 });
  expect(pictureShift(bands, false)).toEqual({ x: 0, y: 2 });
});

test("a dot follows the shifted picture, so it stays on its spot", () => {
  const cam = camera();
  const before = dotPlace({ x: 40, y: 30 }, cam, SIZE);
  cam.setViewOffset(SIZE.width, SIZE.height, -50, -20, SIZE.width, SIZE.height);
  const after = dotPlace({ x: 40, y: 30 }, cam, SIZE);
  expect(after.x).toBeCloseTo(before.x + 50, 3);
  expect(after.y).toBeCloseTo(before.y + 20, 3);
});

const PAPER: Layout = JSON.parse(
  readFileSync(resolve(process.cwd(), "../backend/tests/fixtures/paper-sketch.layout.json"), "utf8"),
);
// The run view's toolbar (one row) and hint bands.
const FRAME = { top: 48, bottom: 44 };

// Where the model's box lands on screen at the default view the scene sets up for a panel of this size.
function onScreen(box: Box3, width: number, height: number, columnShown: boolean, top = false, frame: Frame = FRAME) {
  const bands = freeBands(width, height, frame);
  const pose = framedPose(box, width, height, bands, top);
  const cam = new PerspectiveCamera(FOV_DEG, width / height, 0.1, 5000);
  cam.position.copy(pose.position);
  cam.lookAt(pose.target);
  const shift = pictureShift(bands, columnShown);
  cam.setViewOffset(width, height, -shift.x, -shift.y, width, height);
  cam.updateMatrixWorld();
  const xs: number[] = [];
  const ys: number[] = [];
  for (const x of [box.min.x, box.max.x])
    for (const y of [box.min.y, box.max.y])
      for (const z of [box.min.z, box.max.z]) {
        const p = new Vector3(x, y, z).project(cam);
        xs.push(((p.x + 1) / 2) * width);
        ys.push(((1 - p.y) / 2) * height);
      }
  return { left: Math.min(...xs), right: Math.max(...xs), top: Math.min(...ys), bottom: Math.max(...ys), bands };
}

const PANELS = [
  [1030, 320], // the run view on a wide screen
  [958, 539], // on a 1000 px window
  [600, 320],
  [2 * NOTE_COLUMN_PX, 320], // the narrowest that keeps a column
  [1030, 256], // the shortest the panel gets
];

test("at the default orbit and top views the paper sketch, walls and all, is clear of the notes column, the toolbar and the hint", () => {
  const model = buildInkModel(PAPER, LIGHT_INK);
  const box = new Box3().setFromObject(model);
  for (const top of [false, true]) {
    for (const [width, height] of PANELS) {
      const name = `${top ? "top" : "orbit"} ${width} x ${height}`;
      const seen = onScreen(box, width, height, true, top);
      expect(seen.bands, name).toEqual({ left: NOTE_COLUMN_PX, sheetLeft: 0, right: 0, top: FRAME.top, bottom: FRAME.bottom });
      expect(seen.left, name).toBeGreaterThanOrEqual(NOTE_COLUMN_PX);
      expect(seen.right, name).toBeLessThanOrEqual(width);
      expect(seen.top, name).toBeGreaterThanOrEqual(FRAME.top);
      expect(seen.bottom, name).toBeLessThanOrEqual(height - FRAME.bottom);
      // stepped back only as far as needed: the model still fills most of the free width or height
      const fill = Math.max((seen.right - seen.left) / (width - NOTE_COLUMN_PX), (seen.bottom - seen.top) / (height - FRAME.top - FRAME.bottom));
      expect(fill, name).toBeGreaterThan(0.6);
    }
  }
  disposeModel(model);
});

test("with a two-row toolbar on a mid-width panel the model still sits under the toolbar and above the hint", () => {
  const model = buildInkModel(PAPER, LIGHT_INK);
  const box = new Box3().setFromObject(model);
  const twoRows = { top: 88, bottom: 44 };
  for (const top of [false, true]) {
    const bands = freeBands(760, 320, twoRows);
    expect(bands).toEqual({ left: NOTE_COLUMN_PX, sheetLeft: 0, right: 0, top: 88, bottom: 44 });
    const pose = framedPose(box, 760, 320, bands, top);
    expect(fitsInside(box, pose, 760, 320, bands), top ? "top" : "orbit").toBe(true);
    // the one-row fit does not hold here: the far wall would be under the second row
    const oneRow = freeBands(760, 320, FRAME);
    expect(fitsInside(box, framedPose(box, 760, 320, oneRow, top), 760, 320, bands)).toBe(false);
  }
  disposeModel(model);
});

test("with the notes hidden the model is centred across the whole panel, still clear of the toolbar and the hint", () => {
  const model = buildInkModel(PAPER, LIGHT_INK);
  const box = new Box3().setFromObject(model);
  const seen = onScreen(box, 1030, 320, false);
  expect((seen.left + seen.right) / 2).toBeCloseTo(515, -1);
  expect(seen.top).toBeGreaterThanOrEqual(FRAME.top);
  expect(seen.bottom).toBeLessThanOrEqual(320 - FRAME.bottom);
  disposeModel(model);
});

// 1280 x 800 run view: the Plan sheet ends 372 px from the left, the Bots sheet starts 340 px from the right (as measured on a real page).
const SHEETS = { top: 124, bottom: 44, left: 380, right: 348 };

test("with sheets at both sides the map, walls and all, sits between them, below the strip and above the hint", () => {
  const model = buildInkModel(PAPER, LIGHT_INK);
  const box = new Box3().setFromObject(model);
  for (const top of [false, true]) {
    for (const columnShown of [false, true]) {
      const name = `${top ? "top" : "orbit"}, notes ${columnShown ? "shown" : "hidden"}`;
      const seen = onScreen(box, 1280, 800, columnShown, top, SHEETS);
      expect(seen.bands, name).toEqual({ left: 380, sheetLeft: 380, right: 348, top: 124, bottom: 44 });
      expect(seen.left, name).toBeGreaterThanOrEqual(380);
      expect(seen.right, name).toBeLessThanOrEqual(1280 - 348);
      expect(seen.top, name).toBeGreaterThanOrEqual(124);
      expect(seen.bottom, name).toBeLessThanOrEqual(800 - 44);
      // as large as the free rectangle allows, and centred in it
      const fill = Math.max((seen.right - seen.left) / (1280 - 380 - 348), (seen.bottom - seen.top) / (800 - 124 - 44));
      expect(fill, name).toBeGreaterThan(0.85);
      expect((seen.left + seen.right) / 2, name).toBeCloseTo((380 + 1280 - 348) / 2, -1);
    }
  }
  disposeModel(model);
});

test("sheets that leave too little of the width are ignored; absent sheets leave the usual bands", () => {
  expect(freeBands(1000, 800, { top: 48, bottom: 44, left: 500, right: 400 })).toEqual({ left: NOTE_COLUMN_PX, sheetLeft: 0, right: 0, top: 48, bottom: 44 });
  expect(freeBands(1000, 800, { top: 48, bottom: 44, left: 0, right: 0 })).toEqual(freeBands(1000, 800, FRAME));
  expect(pictureShift(freeBands(1280, 800, SHEETS), false)).toEqual({ x: (380 - 348) / 2, y: 40 });
});
