import { expect, test } from "vitest";
import { clampViewport, cursorText, fitBox, initialViewport, panBy, toMetres, windowOf, zoomAt, zoomText } from "./view";

const size: [number, number] = [80, 60];

test("the fit box is the whole map with a margin", () => {
  expect(fitBox(size)).toEqual({ x: -2, y: -2, w: 84, h: 64 });
  expect(windowOf(size, initialViewport(size))).toEqual({ x: -2, y: -2, w: 84, h: 64 });
});

test("zoom 2 shows half of the width and height", () => {
  const w = windowOf(size, { zoom: 2, x: 10, y: 10 });
  expect([w.w, w.h]).toEqual([42, 32]);
});

test("zooming keeps the point under the cursor where it is", () => {
  const v = zoomAt(size, initialViewport(size), 2, [40, 30]);
  const before = (40 - -2) / 84;
  const w = windowOf(size, v);
  expect((40 - w.x) / w.w).toBeCloseTo(before);
  expect(v.zoom).toBe(2);
});

test("zoom stays between 100% and 800%", () => {
  expect(zoomAt(size, initialViewport(size), 50, [0, 0]).zoom).toBe(8);
  expect(zoomAt(size, initialViewport(size), 0.2, [0, 0]).zoom).toBe(1);
});

test("zooming out to 100% puts the whole map back", () => {
  const zoomed = zoomAt(size, initialViewport(size), 4, [70, 50]);
  expect(zoomAt(size, zoomed, 1, [70, 50])).toEqual(initialViewport(size));
});

test("the window never leaves the map and its margin", () => {
  expect(panBy(size, { zoom: 2, x: 0, y: 0 }, -100, -100)).toEqual({ zoom: 2, x: -2, y: -2 });
  expect(panBy(size, { zoom: 2, x: 0, y: 0 }, 100, 100)).toEqual({ zoom: 2, x: 40, y: 30 });
  expect(clampViewport(size, { zoom: 1, x: 9, y: 9 })).toEqual(initialViewport(size));
});

test("a screen position becomes metres across the element", () => {
  const box = { x: -2, y: -2, w: 84, h: 64 };
  const rect = { left: 100, top: 50, width: 840, height: 640 };
  expect(toMetres(box, rect, 100, 50)).toEqual([-2, -2]);
  expect(toMetres(box, rect, 100 + 120, 50 + 120)).toEqual([10, 10]);
  expect(toMetres(box, { ...rect, width: 0 }, 5, 5)).toEqual([-2, -2]); // not laid out yet
});

test("texts", () => {
  expect(zoomText(1.25)).toBe("125%");
  expect(cursorText([12.43, 8])).toBe("12.4 m, 8.0 m");
  expect(cursorText(null)).toBe("Cursor off the map");
});
