// The ink model of a saved map as the app draws it: paper fills, ink edges, a disc, pin and letter per marker.
import {
  BoxGeometry,
  CanvasTexture,
  CylinderGeometry,
  EdgesGeometry,
  ExtrudeGeometry,
  Group,
  Mesh,
  MeshBasicMaterial,
  Shape,
  Sprite,
  SpriteMaterial,
  Vector2,
  type Material,
  type Object3D,
} from "three";
import { LineMaterial } from "three/addons/lines/LineMaterial.js";
import { LineSegments2 } from "three/addons/lines/LineSegments2.js";
import { LineSegmentsGeometry } from "three/addons/lines/LineSegmentsGeometry.js";
import type { Layout, Point } from "./data.ts";
import { diffLayouts, type MarkerKey } from "./diff.ts";
import type { Marks } from "./marks.ts";

// Heights as the scene stage builds them, so the ink model and the themed scene line up.
export const WALL_HEIGHT_M = 3.5;
export const WALL_THICKNESS_M = 0.4;
export const LOW_COVER_M = 1.0;
export const FULL_COVER_M = 2.6;
const FLOOR_MARGIN_M = 2;
const FLOOR_DEPTH_M = 0.1;
const MARKER_RADIUS_M = 2;
const PIN_HEIGHT_M = 5;
const BADGE_SHARE = 0.06; // of the view's height, at any zoom
const LINE_PX = 1.4;
const CHANGE_PX = 3.5;
const CHANGE_RING_M = 4.5;

export interface InkPalette {
  paper: string;
  /** Wall and cover sides, a shade of the paper. */
  side: string;
  ink: string;
  pencil: string;
  /** The change highlight. */
  change: string;
  /** Kill marks and hits in a bot round. */
  zone: string;
  spawn_a: string;
  spawn_b: string;
  objective: string;
  /** The letter on a marker badge. */
  onMark: string;
  /** A failing must rule's mark, and a failing suggestion's. */
  must: string;
  should: string;
}

const HEX = /^#[0-9a-f]{6}$/i;

/** Mixes two `#rrggbb` colours; `t` is the share of `b`. */
export function mixHex(a: string, b: string, t: number): string {
  const channels = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  const [ca, cb] = [channels(a), channels(b)];
  return `#${ca.map((v, i) => Math.round(v + (cb[i] - v) * t).toString(16).padStart(2, "0")).join("")}`;
}

/** The palette from the page's tokens, so light and dark follow the visitor's setting. */
export function readPalette(el: HTMLElement): InkPalette {
  const style = getComputedStyle(el);
  const token = (name: string, fallback: string) => {
    const value = style.getPropertyValue(`--${name}`).trim();
    return HEX.test(value) ? value.toLowerCase() : fallback;
  };
  const paper = token("paper", "#fbfcfd");
  return {
    paper,
    side: mixHex(paper, token("indigo", "#33379b"), 0.2),
    ink: token("ink", "#1a1d3a"),
    pencil: token("pencil", "#5f6779"),
    change: token("change", "#c72c82"),
    zone: token("zone", "#a3329b"),
    spawn_a: token("spawn-a", "#0369a1"),
    spawn_b: token("spawn-b", "#c2410c"),
    objective: token("objective", "#047857"),
    onMark: token("on-mark", "#ffffff"),
    must: token("must", "#c2181d"),
    should: token("should", "#c97006"),
  };
}

// Layout (x, y) lies on the floor as (x, z), y up, as in the scene stage's files.
function prism(points: readonly Point[], height: number): ExtrudeGeometry {
  const geometry = new ExtrudeGeometry(new Shape(points.map(([x, y]) => new Vector2(x, y))), { depth: height, bevelEnabled: false });
  geometry.rotateX(Math.PI / 2);
  geometry.translate(0, height, 0);
  return geometry;
}

/** A wall's footprint: the segment widened to the wall's thickness and lengthened by half of it at each end. */
function wallFootprint(a: Point, b: Point, thickness = WALL_THICKNESS_M): Point[] | null {
  const length = Math.hypot(b[0] - a[0], b[1] - a[1]);
  if (length < 0.05) return null;
  const half = thickness / 2;
  const [ux, uy] = [(b[0] - a[0]) / length, (b[1] - a[1]) / length];
  const [nx, ny] = [-uy * half, ux * half];
  const [sx, sy] = [a[0] - ux * half, a[1] - uy * half];
  const [ex, ey] = [b[0] + ux * half, b[1] + uy * half];
  return [
    [sx + nx, sy + ny],
    [ex + nx, ey + ny],
    [ex - nx, ey - ny],
    [sx - nx, sy - ny],
  ];
}

export function fatLines(positions: number[], color: string, px = LINE_PX, dashed = false): LineSegments2 {
  const geometry = new LineSegmentsGeometry();
  geometry.setPositions(positions);
  const material = new LineMaterial({ color, linewidth: px, toneMapped: false, dashed, dashSize: 1, gapSize: 0.7 });
  const lines = new LineSegments2(geometry, material);
  if (dashed) lines.computeLineDistances();
  const size = new Vector2();
  // Line width is in pixels, so the material needs the canvas size on every draw.
  lines.onBeforeRender = (renderer) => material.resolution.copy(renderer.getSize(size));
  return lines;
}

function edgesOf(mesh: Mesh, out: number[]) {
  mesh.updateMatrixWorld(true);
  const edges = new EdgesGeometry(mesh.geometry, 20).applyMatrix4(mesh.matrixWorld);
  out.push(...(edges.getAttribute("position").array as Float32Array));
  edges.dispose();
}

function ring(radius: number, y: number, at: Point): number[] {
  const out: number[] = [];
  for (let i = 0; i < 48; i++) {
    const [a, b] = [(i / 48) * Math.PI * 2, ((i + 1) / 48) * Math.PI * 2];
    out.push(at[0] + Math.cos(a) * radius, y, at[1] + Math.sin(a) * radius, at[0] + Math.cos(b) * radius, y, at[1] + Math.sin(b) * radius);
  }
  return out;
}

function badge(label: string, fill: string, edge: string, text: string): Sprite | null {
  const canvas = document.createElement("canvas");
  const context = canvas.getContext("2d");
  if (!context) return null;
  canvas.width = canvas.height = 128;
  context.beginPath();
  context.arc(64, 64, 56, 0, Math.PI * 2);
  context.fillStyle = fill;
  context.fill();
  context.lineWidth = 6;
  context.strokeStyle = edge;
  context.stroke();
  context.fillStyle = text;
  context.font = "bold 64px system-ui, sans-serif";
  context.textAlign = "center";
  context.textBaseline = "middle";
  context.fillText(label, 64, 68);
  const texture = new CanvasTexture(canvas);
  texture.colorSpace = "srgb";
  const sprite = new Sprite(new SpriteMaterial({ map: texture, depthTest: false, sizeAttenuation: false, toneMapped: false }));
  sprite.scale.set(BADGE_SHARE, BADGE_SHARE, 1);
  sprite.center.set(0.5, 0); // sits on top of the pin
  sprite.renderOrder = 2;
  return sprite;
}

const MARKERS: [MarkerKey, string][] = [
  ["spawn_a", "A"],
  ["spawn_b", "B"],
  ["objective", "X"],
];

function marker(key: MarkerKey, label: string, at: Point, palette: InkPalette, faded = false): Group {
  const color = faded ? palette.pencil : palette[key];
  const group = new Group();
  group.name = faded ? `${key}_before` : key;
  group.position.set(at[0], 0, at[1]);
  const disc = new Mesh(
    new CylinderGeometry(MARKER_RADIUS_M, MARKER_RADIUS_M, 0.04, 48),
    new MeshBasicMaterial({ color, transparent: true, opacity: faded ? 0.15 : 0.3, depthWrite: false, toneMapped: false }),
  );
  disc.position.y = 0.03;
  group.add(disc);
  const lines = ring(MARKER_RADIUS_M, 0.06, [0, 0]);
  if (!faded) lines.push(0, 0.06, 0, 0, PIN_HEIGHT_M, 0);
  group.add(fatLines(lines, color, LINE_PX, faded));
  if (!faded) {
    const letter = badge(label, color, palette.paper, palette.onMark);
    if (letter) {
      letter.position.y = PIN_HEIGHT_M;
      group.add(letter);
    }
  }
  return group;
}

/** The map as a pen drawing; node names follow the scene stage's files (`floor`, `wall`, `spawn_a`, ...). */
export function buildInkModel(layout: Layout, palette: InkPalette): Group {
  const model = new Group();
  model.name = "ink";
  const fill = (color: string) =>
    new MeshBasicMaterial({ color, toneMapped: false, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 });
  const [paper, side] = [fill(palette.paper), fill(palette.side)];
  const edges: number[] = [];
  const add = (mesh: Mesh) => {
    model.add(mesh);
    edgesOf(mesh, edges);
  };
  const [width, depth] = layout.size_m;
  const floor = new Mesh(new BoxGeometry(width + 2 * FLOOR_MARGIN_M, FLOOR_DEPTH_M, depth + 2 * FLOOR_MARGIN_M), paper);
  floor.position.set(width / 2, -FLOOR_DEPTH_M / 2, depth / 2);
  floor.name = "floor";
  add(floor);
  for (const wall of layout.walls) {
    const footprint = wallFootprint(wall.a, wall.b);
    if (!footprint) continue;
    const mesh = new Mesh(prism(footprint, WALL_HEIGHT_M), [paper, side]);
    mesh.name = "wall";
    add(mesh);
  }
  for (const cover of layout.covers) {
    const full = cover.height === "full";
    const mesh = new Mesh(prism(cover.points, full ? FULL_COVER_M : LOW_COVER_M), [paper, side]);
    mesh.name = full ? "full_cover" : "low_cover";
    add(mesh);
  }
  model.add(fatLines(edges, palette.ink));
  for (const [key, label] of MARKERS) model.add(marker(key, label, layout.markers[key], palette));
  return model;
}

/** The change from `before` to `after` in the highlight colour: a faded marker where it stood, a dashed path, a ring where it is; added pieces outlined and ringed. */
export function buildChange(before: Layout, after: Layout, palette: InkPalette): Group {
  const change = diffLayouts(before, after);
  const group = new Group();
  group.name = "change";
  const solid: number[] = [];
  const dashed: number[] = [];
  const spots: Point[] = [];
  for (const { key, from, to } of change.moved) {
    const label = MARKERS.find(([k]) => k === key)?.[1] ?? "";
    group.add(marker(key, label, from, palette, true));
    dashed.push(from[0], 0.08, from[1], to[0], 0.08, to[1]);
    solid.push(...ring(CHANGE_RING_M, 0.08, to));
    spots.push(to);
  }
  const pieces = [
    ...change.addedCovers.map((c) => ({ points: c.points, height: c.height === "full" ? FULL_COVER_M : LOW_COVER_M })),
    ...change.addedWalls.flatMap((w) => {
      const points = wallFootprint(w.a, w.b);
      return points ? [{ points, height: WALL_HEIGHT_M }] : [];
    }),
  ];
  for (const { points, height } of pieces) {
    const mesh = new Mesh(prism(points, height));
    edgesOf(mesh, solid);
    mesh.geometry.dispose();
    const centre: Point = [points.reduce((s, p) => s + p[0], 0) / points.length, points.reduce((s, p) => s + p[1], 0) / points.length];
    solid.push(...ring(CHANGE_RING_M, 0.08, centre));
    spots.push(centre);
  }
  if (solid.length) group.add(fatLines(solid, palette.change, CHANGE_PX));
  if (dashed.length) group.add(fatLines(dashed, palette.change, CHANGE_PX, true));
  for (const at of spots) {
    const disc = new Mesh(
      new CylinderGeometry(CHANGE_RING_M, CHANGE_RING_M, 0.02, 48),
      new MeshBasicMaterial({ color: palette.change, transparent: true, opacity: 0.16, toneMapped: false }),
    );
    disc.position.set(at[0], 0.05, at[1]);
    disc.name = "spot";
    group.add(disc);
  }
  // Drawn over the walls, so a change behind one still shows.
  group.traverse((node) => {
    const drawn = node as Mesh;
    if (!drawn.isMesh) return;
    drawn.renderOrder = 3;
    for (const material of [drawn.material].flat()) {
      material.depthTest = false;
      material.depthWrite = false;
    }
  });
  return group;
}

/** A two-point rule's dashed line on the floor, in its kind's colour; the numbered dots are page elements. */
export function buildMarkLines(marks: Marks, palette: InkPalette): Group {
  const group = new Group();
  group.name = "rule_marks";
  for (const kind of ["must", "suggest"] as const) {
    const positions = marks.lines.filter((l) => l.kind === kind).flatMap((l) => [l.from[0], 0.1, l.from[1], l.to[0], 0.1, l.to[1]]);
    if (!positions.length) continue;
    const lines = fatLines(positions, kind === "must" ? palette.must : palette.should, 2.2, true);
    lines.name = `rule_line_${kind}`;
    // Over the walls, as the change marks are: a line that runs behind one still shows.
    lines.material.depthTest = false;
    lines.renderOrder = 3;
    group.add(lines);
  }
  return group;
}

/** Frees the GPU memory of a model, its materials and their textures. */
export function disposeModel(model: Object3D): void {
  model.traverse((node) => {
    const drawn = node as Mesh | Sprite;
    if (!(drawn as Mesh).isMesh && !(drawn as Sprite).isSprite) return;
    if ((drawn as Mesh).isMesh) drawn.geometry.dispose(); // sprites share one geometry
    for (const material of [drawn.material].flat() as Material[]) {
      (material as SpriteMaterial).map?.dispose();
      material.dispose();
    }
  });
}
