import type { Point } from "./types";

export interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** The part of the map on screen: zoom 1 shows all of it, `x` and `y` are the window's top-left in metres. */
export interface Viewport {
  zoom: number;
  x: number;
  y: number;
}

export const MIN_ZOOM = 1;
export const MAX_ZOOM = 8;
export const ZOOM_STEP = 1.25;

type Size = readonly [number, number];

/** The whole map with a margin, so points on its edge can be clicked. */
export function fitBox(size: Size): Box {
  const pad = Math.max(size[0], size[1]) / 40;
  return { x: -pad, y: -pad, w: size[0] + 2 * pad, h: size[1] + 2 * pad };
}

export function initialViewport(size: Size): Viewport {
  const fit = fitBox(size);
  return { zoom: 1, x: fit.x, y: fit.y };
}

/** The window in metres, which is the SVG viewBox. */
export function windowOf(size: Size, v: Viewport): Box {
  const fit = fitBox(size);
  return { x: v.x, y: v.y, w: fit.w / v.zoom, h: fit.h / v.zoom };
}

/** Zoom held within its limits and the window held inside the map and its margin. */
export function clampViewport(size: Size, v: Viewport): Viewport {
  const fit = fitBox(size);
  const zoom = Math.min(Math.max(v.zoom, MIN_ZOOM), MAX_ZOOM);
  const w = fit.w / zoom;
  const h = fit.h / zoom;
  return {
    zoom,
    x: Math.min(Math.max(v.x, fit.x), fit.x + fit.w - w),
    y: Math.min(Math.max(v.y, fit.y), fit.y + fit.h - h),
  };
}

/** Zooms to `zoom`, keeping the map point `anchor` where it is on screen. */
export function zoomAt(size: Size, v: Viewport, zoom: number, anchor: Point): Viewport {
  const next = Math.min(Math.max(zoom, MIN_ZOOM), MAX_ZOOM);
  const k = v.zoom / next;
  return clampViewport(size, { zoom: next, x: anchor[0] - (anchor[0] - v.x) * k, y: anchor[1] - (anchor[1] - v.y) * k });
}

export function panBy(size: Size, v: Viewport, dx: number, dy: number): Viewport {
  return clampViewport(size, { ...v, x: v.x + dx, y: v.y + dy });
}

export interface Rect {
  left: number;
  top: number;
  width: number;
  height: number;
}

/** The map point under a screen position, for an element showing `box` across its whole rectangle. */
export function toMetres(box: Box, rect: Rect, clientX: number, clientY: number): Point {
  if (!(rect.width > 0) || !(rect.height > 0)) return [box.x, box.y];
  return [box.x + ((clientX - rect.left) / rect.width) * box.w, box.y + ((clientY - rect.top) / rect.height) * box.h];
}

export const zoomText = (zoom: number) => `${Math.round(zoom * 100)}%`;

const tenth = (n: number) => (Math.round(n * 10) / 10).toFixed(1);

/** The cursor in metres, as the status line shows it. */
export function cursorText(p: Point | null): string {
  return p ? `${tenth(p[0])} m, ${tenth(p[1])} m` : "Cursor off the map";
}
