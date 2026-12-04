import { Box3, BufferAttribute, CanvasTexture, Color, SRGBColorSpace, type Material, type Mesh, type MeshStandardMaterial, type Object3D, type Texture, Vector3 } from "three";
import type { FloorKind } from "@/lib/scene-look";

const MAX_PX = 2048;
const MAX_PX_PER_M = 24;

/** A small seeded random source, so a floor looks the same every time it is drawn. */
export function seeded(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function speckle(ctx: CanvasRenderingContext2D, w: number, h: number, rnd: () => number, amount: number) {
  const image = ctx.getImageData(0, 0, w, h);
  const px = image.data;
  for (let i = 0; i < px.length; i += 4) {
    const d = (rnd() - 0.5) * amount;
    px[i] += d;
    px[i + 1] += d;
    px[i + 2] += d;
  }
  ctx.putImageData(image, 0, 0);
}

function blotches(ctx: CanvasRenderingContext2D, w: number, h: number, rnd: () => number, count: number, radius: [number, number], alpha: number) {
  for (let i = 0; i < count; i++) {
    const x = rnd() * w;
    const y = rnd() * h;
    const r = radius[0] + rnd() * (radius[1] - radius[0]);
    const tone = rnd() < 0.6 ? "0,0,0" : "255,255,255";
    const g = ctx.createRadialGradient(x, y, 0, x, y, r);
    g.addColorStop(0, `rgba(${tone},${alpha * (0.4 + rnd() * 0.6)})`);
    g.addColorStop(1, `rgba(${tone},0)`);
    ctx.fillStyle = g;
    ctx.fillRect(x - r, y - r, 2 * r, 2 * r);
  }
}

function concrete(ctx: CanvasRenderingContext2D, w: number, h: number, pxPerM: number, rnd: () => number) {
  speckle(ctx, w, h, rnd, 22);
  blotches(ctx, w, h, rnd, 90, [pxPerM * 1.5, pxPerM * 7], 0.14);
  // oil and tyre stains
  ctx.fillStyle = "rgba(0,0,0,0.16)";
  for (let i = 0; i < 24; i++) {
    ctx.beginPath();
    ctx.ellipse(rnd() * w, rnd() * h, pxPerM * (0.4 + rnd() * 1.2), pxPerM * (0.3 + rnd() * 0.8), rnd() * Math.PI, 0, 2 * Math.PI);
    ctx.fill();
  }
  // expansion joints every 5 m
  const step = 5 * pxPerM;
  for (let x = step; x < w; x += step) joint(ctx, x, 0, x, h);
  for (let y = step; y < h; y += step) joint(ctx, 0, y, w, y);
  // painted lane line round the edge
  const inset = 0.7 * pxPerM;
  ctx.strokeStyle = "rgba(232,176,24,0.9)";
  ctx.lineWidth = 0.18 * pxPerM;
  ctx.setLineDash([1.6 * pxPerM, 1 * pxPerM]);
  ctx.strokeRect(inset, inset, w - 2 * inset, h - 2 * inset);
  ctx.setLineDash([]);
}

function joint(ctx: CanvasRenderingContext2D, x0: number, y0: number, x1: number, y1: number) {
  ctx.lineWidth = 2;
  ctx.strokeStyle = "rgba(0,0,0,0.32)";
  ctx.beginPath();
  ctx.moveTo(x0, y0);
  ctx.lineTo(x1, y1);
  ctx.stroke();
  ctx.lineWidth = 1;
  ctx.strokeStyle = "rgba(255,255,255,0.07)";
  ctx.beginPath();
  ctx.moveTo(x0 + 2, y0 + 2);
  ctx.lineTo(x1 + 2, y1 + 2);
  ctx.stroke();
}

function sand(ctx: CanvasRenderingContext2D, w: number, h: number, pxPerM: number, rnd: () => number) {
  speckle(ctx, w, h, rnd, 26);
  blotches(ctx, w, h, rnd, 120, [pxPerM * 3, pxPerM * 12], 0.09);
  // wind ripples
  ctx.lineCap = "round";
  for (let i = 0; i < 2600; i++) {
    const x = rnd() * w;
    const y = rnd() * h;
    const len = pxPerM * (1.5 + rnd() * 6);
    ctx.lineWidth = 1 + rnd() * 1.6;
    ctx.strokeStyle = rnd() < 0.5 ? `rgba(255,236,200,${0.06 + rnd() * 0.1})` : `rgba(80,48,16,${0.05 + rnd() * 0.09})`;
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.quadraticCurveTo(x + len / 2, y - len * 0.08, x + len, y + len * 0.02);
    ctx.stroke();
  }
  // pebbles
  for (let i = 0; i < 900; i++) {
    ctx.fillStyle = `rgba(70,48,28,${0.2 + rnd() * 0.3})`;
    ctx.beginPath();
    ctx.arc(rnd() * w, rnd() * h, 0.6 + rnd() * 1.6, 0, 2 * Math.PI);
    ctx.fill();
  }
}

/** Draws the floor of `kind` for a slab of this size; `base` is its colour (`#rrggbb`). */
export function paintFloor(ctx: CanvasRenderingContext2D, kind: FloorKind, base: string, w: number, h: number, pxPerM: number, seed = 7): void {
  ctx.fillStyle = base;
  ctx.fillRect(0, 0, w, h);
  const rnd = seeded(seed);
  if (kind === "concrete") concrete(ctx, w, h, pxPerM, rnd);
  else if (kind === "sand") sand(ctx, w, h, pxPerM, rnd);
}

/** The picture for a floor `widthM` by `depthM` (null where there is no canvas); one texel is about 4 cm at most. */
export function floorTexture(kind: FloorKind, base: string, widthM: number, depthM: number): Texture | null {
  if (typeof document === "undefined") return null;
  const pxPerM = Math.min(MAX_PX_PER_M, MAX_PX / Math.max(widthM, depthM, 1));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(16, Math.round(widthM * pxPerM));
  canvas.height = Math.max(16, Math.round(depthM * pxPerM));
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;
  paintFloor(ctx, kind, base, canvas.width, canvas.height, pxPerM);
  const texture = new CanvasTexture(canvas);
  texture.colorSpace = SRGBColorSpace;
  texture.anisotropy = 8;
  return texture;
}

const FLOOR = /^floor/;

/** The file has no UVs (its materials are plain colours): lay them over the slab seen from above, map top at the picture's top. */
function topDownUv(mesh: Mesh): void {
  if (mesh.geometry.getAttribute("uv")) return;
  const position = mesh.geometry.getAttribute("position");
  mesh.geometry.computeBoundingBox();
  const box = mesh.geometry.boundingBox as Box3;
  const uv = new Float32Array(position.count * 2);
  for (let i = 0; i < position.count; i++) {
    uv[2 * i] = (position.getX(i) - box.min.x) / Math.max(box.max.x - box.min.x, 1e-6);
    uv[2 * i + 1] = 1 - (position.getZ(i) - box.min.z) / Math.max(box.max.z - box.min.z, 1e-6);
  }
  mesh.geometry.setAttribute("uv", new BufferAttribute(uv, 2));
}

/** Shadows on every part, and the floor drawn with its own picture; safe to run again on the same model. */
export function styleModel(model: Object3D, look: { floor: string; floorKind: FloorKind }, make: typeof floorTexture = floorTexture): void {
  model.traverse((node) => {
    const mesh = node as Mesh;
    if (!mesh.isMesh) return;
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    const key = `${look.floorKind}${look.floor}`;
    if (!FLOOR.test(node.name) || look.floorKind === "plain" || mesh.userData.floorKey === key) return;
    const material = (Array.isArray(mesh.material) ? mesh.material[0] : mesh.material) as Material & Partial<MeshStandardMaterial>;
    const size = new Box3().setFromObject(mesh).getSize(new Vector3());
    const texture = make(look.floorKind, look.floor, size.x, size.z);
    if (!texture || !material.color) return;
    topDownUv(mesh);
    material.map?.dispose();
    material.map = texture;
    material.color = new Color("#ffffff");
    material.needsUpdate = true;
    mesh.userData.floorKey = key;
  });
}
