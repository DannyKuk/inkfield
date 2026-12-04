import {
  BoxGeometry,
  BufferGeometry,
  CanvasTexture,
  Color,
  CylinderGeometry,
  DoubleSide,
  EdgesGeometry,
  ExtrudeGeometry,
  Float32BufferAttribute,
  Group,
  Mesh,
  MeshBasicMaterial,
  Shape,
  ShapeUtils,
  Sprite,
  SpriteMaterial,
  Vector2,
  type Material,
  type Object3D,
} from "three";
import { LineMaterial } from "three/addons/lines/LineMaterial.js";
import { LineSegments2 } from "three/addons/lines/LineSegments2.js";
import { LineSegmentsGeometry } from "three/addons/lines/LineSegmentsGeometry.js";
import type { KillZones } from "@/lib/api";
import type { Layout } from "@/lib/layout";
import { killCells } from "@/lib/map-2d";

/** A layout that may lack markers, as the editor's draft does. */
export type Drawable = Omit<Layout, "markers"> & { markers: Partial<Layout["markers"]> };

// Heights as the scene stage builds them, so the ink model and the themed scenes line up.
export const WALL_HEIGHT_M = 3.5;
export const WALL_THICKNESS_M = 0.4;
export const LOW_COVER_M = 1.0;
export const FULL_COVER_M = 2.6;
export const BARRIER_HEIGHT_M = 1.2;
export const BARRIER_THICKNESS_M = 0.12;
const FLOOR_MARGIN_M = 2;
const FLOOR_DEPTH_M = 0.1;
const MARKER_RADIUS_M = 2;
const PIN_HEIGHT_M = 5;
const BADGE_SHARE = 0.045; // of the view's height, at any zoom
const LINE_PX = 1.4;

/** The colours of the ink look, as CSS colours (sRGB hex). */
export interface InkPalette {
  /** Floor and the tops of walls and cover. */
  paper: string;
  /** Wall and cover sides, a shade of the paper. */
  side: string;
  ink: string;
  zone: string;
  /** The outline of a piece a fix card removes. */
  removed: string;
  spawnA: string;
  spawnB: string;
  objective: string;
  /** The letter on a marker badge. */
  onMark: string;
}

// The 2D map's marker shades: 700 on light paper, 500 on the blueprint.
const MARKS = {
  light: { spawnA: "#0369a1", spawnB: "#c2410c", objective: "#047857" },
  dark: { spawnA: "#0ea5e9", spawnB: "#f97316", objective: "#10b981" },
};

export const LIGHT_INK: InkPalette = {
  paper: "#fbfcfd",
  side: "#d3d5e9",
  ink: "#1a1d3a",
  zone: "#a3329b",
  removed: "#c2181d",
  onMark: "#ffffff",
  ...MARKS.light,
};

/** Mixes two `#rrggbb` colours; `t` is the share of `b`. */
export function mixHex(a: string, b: string, t: number): string {
  const channels = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  const [ca, cb] = [channels(a), channels(b)];
  return `#${ca.map((v, i) => Math.round(v + (cb[i] - v) * t).toString(16).padStart(2, "0")).join("")}`;
}

const HEX = /^#[0-9a-f]{6}$/i;

/** The ink palette from the page's theme tokens; the light one where a token is missing. */
export function readInkPalette(root: HTMLElement = document.documentElement): InkPalette {
  const style = getComputedStyle(root);
  const token = (name: string, fallback: string) => {
    const value = style.getPropertyValue(`--${name}`).trim();
    return HEX.test(value) ? value.toLowerCase() : fallback;
  };
  const dark = root.classList.contains("dark");
  const paper = token("card", LIGHT_INK.paper);
  return {
    paper,
    side: mixHex(paper, token("primary", "#33379b"), 0.2),
    ink: token("foreground", LIGHT_INK.ink),
    zone: token("zone", LIGHT_INK.zone),
    removed: token("destructive", LIGHT_INK.removed),
    onMark: token("on-mark", LIGHT_INK.onMark),
    ...(dark ? MARKS.dark : MARKS.light),
  };
}

type Point = readonly [number, number];

// Layout (x, y) lies on the floor as (x, z), y up, as in the scene stage's files.
function prism(points: readonly Point[], height: number): ExtrudeGeometry {
  const shape = new Shape(points.map(([x, y]) => new Vector2(x, y)));
  const geometry = new ExtrudeGeometry(shape, { depth: height, bevelEnabled: false });
  geometry.rotateX(Math.PI / 2);
  geometry.translate(0, height, 0);
  return geometry;
}

/** A wall's footprint: the segment widened to the wall's thickness and lengthened by half of it at each end. */
export function wallFootprint(a: Point, b: Point, thickness = WALL_THICKNESS_M): Point[] | null {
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

export function fatLines(positions: number[], color: string, name: string): LineSegments2 {
  const geometry = new LineSegmentsGeometry();
  geometry.setPositions(positions);
  const material = new LineMaterial({ color, linewidth: LINE_PX, toneMapped: false });
  const lines = new LineSegments2(geometry, material);
  lines.name = name;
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

function badge(label: string, fill: string, ring: string, text: string): Sprite | null {
  const canvas = typeof document === "undefined" ? null : document.createElement("canvas");
  let context: CanvasRenderingContext2D | null = null;
  try {
    context = canvas?.getContext("2d") ?? null;
  } catch {
    context = null; // no 2D canvas (tests): the marker keeps its disc and pin
  }
  if (!canvas || !context) return null;
  canvas.width = canvas.height = 128;
  context.beginPath();
  context.arc(64, 64, 56, 0, Math.PI * 2);
  context.fillStyle = fill;
  context.fill();
  context.lineWidth = 6;
  context.strokeStyle = ring;
  context.stroke();
  context.fillStyle = text;
  context.font = "bold 64px system-ui, sans-serif";
  context.textAlign = "center";
  context.textBaseline = "middle";
  context.fillText(label, 64, 68);
  const texture = new CanvasTexture(canvas);
  texture.colorSpace = "srgb";
  const sprite = new Sprite(
    new SpriteMaterial({ map: texture, depthTest: false, sizeAttenuation: false, toneMapped: false }),
  );
  sprite.scale.set(BADGE_SHARE, BADGE_SHARE, 1);
  sprite.center.set(0.5, 0); // sits on top of the pin
  sprite.renderOrder = 2;
  return sprite;
}

const MARKER_KINDS = [
  ["spawn_a", "A", "spawnA"],
  ["spawn_b", "B", "spawnB"],
  ["objective", "X", "objective"],
] as const;

/**
 * The layout as a pen drawing: flat paper fills with ink edges, and a disc, pin and letter per marker.
 * `barriers` are the open-edge lines from the check results, drawn as low fences.
 * Node names follow the scene stage's files (`floor`, `wall`, `spawn_a`, ...), so the camera and walk code work on both.
 */
export function buildInkModel(layout: Drawable, palette: InkPalette, barriers: readonly (readonly [Point, Point])[] = []): Group {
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
    mesh.name = full ? "full_cover" : cover.fence ? "fence" : "low_cover";
    add(mesh);
  }
  // The map's open edges: a low fence the walker stops at, as at the themed scenes' invisible wall.
  for (const [a, b] of barriers) {
    const footprint = wallFootprint(a, b, BARRIER_THICKNESS_M);
    if (!footprint) continue;
    const mesh = new Mesh(prism(footprint, BARRIER_HEIGHT_M), [paper, side]);
    mesh.name = "barrier";
    add(mesh);
  }
  model.add(fatLines(edges, palette.ink, "ink_edges"));

  for (const [kind, label, key] of MARKER_KINDS) {
    const at = layout.markers[kind];
    if (!at) continue;
    const [x, y] = at;
    const color = palette[key];
    const marker = new Group();
    marker.name = kind;
    marker.position.set(x, 0, y);
    const disc = new Mesh(
      new CylinderGeometry(MARKER_RADIUS_M, MARKER_RADIUS_M, 0.04, 48),
      new MeshBasicMaterial({ color, transparent: true, opacity: 0.3, depthWrite: false, toneMapped: false }),
    );
    disc.position.y = 0.03;
    disc.name = `${kind}_disc`;
    marker.add(disc);
    const ring: number[] = [];
    for (let i = 0; i < 48; i++) {
      const [a, b] = [(i / 48) * Math.PI * 2, ((i + 1) / 48) * Math.PI * 2];
      ring.push(Math.cos(a) * MARKER_RADIUS_M, 0.06, Math.sin(a) * MARKER_RADIUS_M);
      ring.push(Math.cos(b) * MARKER_RADIUS_M, 0.06, Math.sin(b) * MARKER_RADIUS_M);
    }
    ring.push(0, 0.06, 0, 0, PIN_HEIGHT_M, 0);
    marker.add(fatLines(ring, color, `${kind}_lines`));
    const letter = badge(label, color, palette.paper, palette.onMark);
    if (letter) {
      letter.position.y = PIN_HEIGHT_M;
      marker.add(letter);
    }
    model.add(marker);
  }
  return model;
}

/** Kill zones as tinted floor cells, darker where more died; null when there were no kills. */
export function buildKillZones(zones: KillZones, size: readonly [number, number], color: string): Mesh | null {
  const cells = killCells(zones, size);
  if (!cells.length) return null;
  const positions: number[] = [];
  const colors: number[] = [];
  // Vertex colours are linear, like a material's colour after three.js converts it.
  const { r, g, b } = new Color(color);
  const lift = 0.02;
  for (const cell of cells) {
    const [x0, z0, x1, z1] = [cell.x, cell.y, cell.x + cell.w, cell.y + cell.h];
    // Two triangles facing up (counter-clockwise seen from above).
    positions.push(x0, lift, z0, x0, lift, z1, x1, lift, z1, x0, lift, z0, x1, lift, z1, x1, lift, z0);
    const alpha = 0.2 + 0.6 * Math.sqrt(cell.share); // as on the 2D map
    for (let i = 0; i < 6; i++) colors.push(r, g, b, alpha);
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new Float32BufferAttribute(positions, 3));
  geometry.setAttribute("color", new Float32BufferAttribute(colors, 4));
  const material = new MeshBasicMaterial({
    vertexColors: true,
    transparent: true,
    toneMapped: false,
    depthWrite: false,
    side: DoubleSide,
    polygonOffset: true,
    polygonOffsetFactor: -2,
    polygonOffsetUnits: -2,
  });
  const mesh = new Mesh(geometry, material);
  mesh.name = "kill_zones";
  mesh.renderOrder = 1;
  return mesh;
}

/** Removed pieces as red dashed outlines on the floor with a faint red fill, empty inside. */
export function buildRemovedPieces(removed: { covers: readonly (readonly Point[])[]; walls: readonly { a: Point; b: Point }[] }, color: string): Group | null {
  const footprints = [
    ...removed.covers,
    ...removed.walls.map((w) => wallFootprint(w.a, w.b, WALL_THICKNESS_M * 2)).filter((f): f is Point[] => f !== null),
  ].filter((f) => f.length >= 3);
  if (!footprints.length) return null;
  const lift = 0.06;
  const edges: number[] = [];
  const fill: number[] = [];
  for (const points of footprints) {
    points.forEach(([x, z], i) => {
      const [nx, nz] = points[(i + 1) % points.length];
      edges.push(x, lift, z, nx, lift, nz);
    });
    const contour = points.map(([x, z]) => new Vector2(x, z));
    for (const triangle of ShapeUtils.triangulateShape(contour, [])) {
      for (const i of triangle) fill.push(points[i][0], lift, points[i][1]);
    }
  }
  const group = new Group();
  group.name = "removed_pieces";
  const lines = fatLines(edges, color, "removed_lines");
  const material = lines.material as LineMaterial;
  material.dashed = true;
  material.dashSize = 0.8;
  material.gapSize = 0.5;
  lines.computeLineDistances();
  group.add(lines);
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new Float32BufferAttribute(fill, 3));
  const filler = new Mesh(
    geometry,
    new MeshBasicMaterial({ color, opacity: 0.12, transparent: true, toneMapped: false, depthWrite: false, side: DoubleSide }),
  );
  filler.name = "removed_fill";
  group.add(filler);
  return group;
}

/** Frees the GPU memory of a model, its materials and their textures. */
export function disposeModel(model: Object3D): void {
  model.traverse((node) => {
    const drawn = node as Mesh | Sprite;
    if (!(drawn as Mesh).isMesh && !(drawn as Sprite).isSprite) return;
    if ((drawn as Mesh).isMesh) drawn.geometry.dispose();
    for (const material of [drawn.material].flat() as Material[]) {
      (material as SpriteMaterial).map?.dispose();
      material.dispose();
    }
  });
}
