import { DoubleSide, Mesh, MeshBasicMaterial, PlaneGeometry, type Texture } from "three";

const LIFT_M = 0.01; // just over the floor, under the markers' discs and the kill zones
const OPACITY = 0.85;

/** The sketch laid flat on the floor, stretched over the whole map: its top-left is (0, 0) m, its bottom-right `size`. */
export function buildSketchFloor(texture: Texture, size: readonly [number, number]): Mesh {
  const [width, depth] = size;
  const geometry = new PlaneGeometry(width, depth);
  // The plane's top (+y) turns to -z, so the picture's top edge lies along layout y = 0.
  geometry.rotateX(-Math.PI / 2);
  const material = new MeshBasicMaterial({
    map: texture,
    transparent: true,
    opacity: OPACITY,
    depthWrite: false,
    toneMapped: false,
    side: DoubleSide,
  });
  const mesh = new Mesh(geometry, material);
  mesh.position.set(width / 2, LIFT_M, depth / 2);
  mesh.name = "sketch_floor";
  mesh.renderOrder = -1; // transparent like the marker discs and kill zones, but drawn before them
  return mesh;
}

/** Frees the plane's own buffers; the texture belongs to whoever loaded it. */
export function disposeSketchFloor(mesh: Mesh): void {
  mesh.geometry.dispose();
  (mesh.material as MeshBasicMaterial).dispose();
}

const PREF_PREFIX = "sketch-floor:";

/** Whether the sketch was left on for this run; off when nothing was saved or storage is blocked. */
export function readSketchPref(runId: string): boolean {
  try {
    return localStorage.getItem(PREF_PREFIX + runId) === "on";
  } catch {
    return false;
  }
}

export function writeSketchPref(runId: string, on: boolean): void {
  try {
    if (on) localStorage.setItem(PREF_PREFIX + runId, "on");
    else localStorage.removeItem(PREF_PREFIX + runId);
  } catch {
    // blocked storage: the choice just is not remembered
  }
}
