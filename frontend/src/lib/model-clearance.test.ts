import { expect, test } from "vitest";
import { sideBands, type Box } from "./model-clearance";

const box = (left: number, top: number, right: number, bottom: number): Box => ({ left, top, right, bottom });
const ROOT = box(0, 52, 1280, 800);

test("each side reaches in as far as its sheets do, plus a gap", () => {
  expect(sideBands(ROOT, [box(20, 135, 372, 780)], [box(940, 135, 1260, 760), box(940, 560, 1260, 800)])).toEqual({ left: 380, right: 348 });
});

test("a side with no sheet, or a collapsed one, takes no band", () => {
  expect(sideBands(ROOT, [], [])).toEqual({ left: 0, right: 0 });
  expect(sideBands(ROOT, [box(0, 0, 0, 0)], [box(940, 135, 1260, 135)])).toEqual({ left: 0, right: 0 });
  expect(sideBands(ROOT, [box(20, 135, 372, 780)], [])).toEqual({ left: 380, right: 0 });
});

test("sheets stacked below the model (narrow window) take no band", () => {
  expect(sideBands(box(0, 52, 900, 600), [box(20, 700, 880, 1200)], [box(20, 1200, 880, 1500)])).toEqual({ left: 0, right: 0 });
});

test("while the model is hidden (0 x 0) there is no answer, so the last one stays", () => {
  expect(sideBands(box(0, 0, 0, 0), [box(20, 135, 372, 780)], [])).toBeNull();
});
