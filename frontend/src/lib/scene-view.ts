import { Box3, Raycaster, Vector3, type Camera, type Object3D } from "three";

export const EYE_HEIGHT_M = 1.7;
export const WALK_SPEED_MPS = 4;
const BODY_RADIUS_M = 0.35;
const BODY_RAY_HEIGHT_M = 0.5; // low cover (1 m) blocks movement, so the ray starts below its top

export interface Pose {
  position: Vector3;
  target: Vector3;
}

const THEME_LABELS: Record<string, string> = { industrial: "Industrial", desert: "Desert" };

/** A plain-English name for a theme from the scene stage. */
export function themeLabel(name: string): string {
  return THEME_LABELS[name] ?? name.charAt(0).toUpperCase() + name.slice(1).replace(/[-_]+/g, " ");
}

export const FOV_DEG = 55;
const HALF_FOV_TAN = Math.tan((FOV_DEG * Math.PI) / 360);

/** How far back a camera stands so a width of `width` metres (plus a margin) fits across the view. */
function fitWidth(width: number, aspect: number): number {
  return (1.1 * width) / 2 / (HALF_FOV_TAN * Math.max(aspect, 0.1));
}

// The notes list docks top-left: at most this wide, in a column with an 8 px gap on each side.
export const NOTE_LIST_PX = 200;
export const NOTE_COLUMN_PX = NOTE_LIST_PX + 16;

/** The left column kept free of the model for the notes list, in pixels; none on a panel too narrow to spare it. */
export function noteColumn(width: number): number {
  return width >= 2 * NOTE_COLUMN_PX ? NOTE_COLUMN_PX : 0;
}

/**
 * The model is y-up and layout (x, y) is glTF (x, z): the map's bottom edge faces +z.
 * A narrow view (`aspect` = width / height) steps back until the map's width fits; with `wholeNearEdge`, until
 * its near edge and the walls on it fit too (they are closer to the camera, so drawn wider than the middle).
 */
export function orbitPose(box: Box3, aspect = 16 / 9, wholeNearEdge = false): Pose {
  const size = box.getSize(new Vector3());
  const target = box.getCenter(new Vector3());
  target.y = 0;
  const nearer = wholeNearEdge ? Math.cos(0.9) * (size.z / 2) + Math.sin(0.9) * size.y : 0;
  const distance = Math.max(0.95 * Math.max(size.x, size.z, 1), fitWidth(size.x, aspect) + nearer);
  const lift = Math.sin(0.9) * distance;
  const back = Math.cos(0.9) * distance;
  return { position: new Vector3(target.x, lift, target.z + back), target };
}

/** Straight down on the middle of the map, high enough to see all of it in a view of this `aspect`. */
export function topPose(box: Box3, aspect = 16 / 9): Pose {
  const size = box.getSize(new Vector3());
  const target = box.getCenter(new Vector3());
  target.y = 0;
  const height = Math.max((1.1 * Math.max(size.z, 1)) / 2 / HALF_FOV_TAN, fitWidth(size.x, aspect));
  // A hair toward +z, so the map's top edge is at the top of the screen.
  return { position: new Vector3(target.x, height, target.z + 0.01), target };
}

/** Eye height at the spawn (or the middle of the map), looking at the middle of the map. */
export function walkPose(box: Box3, spawn: Vector3 | null): Pose {
  const centre = box.getCenter(new Vector3());
  const from = spawn ?? centre;
  const position = new Vector3(from.x, EYE_HEIGHT_M, from.z);
  const target = new Vector3(centre.x, EYE_HEIGHT_M, centre.z);
  // Standing on the middle: face away from the bottom edge, so the map lies ahead.
  if (position.distanceTo(target) < 0.5) target.z -= 1;
  return { position, target };
}

/** Hides the collision-only parts (`-colonly`): they still block the walker but are never drawn. */
export function hideCollisionOnly(model: Object3D): void {
  model.traverse((node) => {
    if (node.name.endsWith("-colonly")) node.visible = false;
  });
}

const NOT_SOLID = /^(floor|spawn_a|spawn_b|objective|ink_edges|kill_zones)/;

/** The meshes a walker bumps into: everything but the floor, the markers on it and the drawn lines. */
export function solids(model: Object3D): Object3D[] {
  model.updateMatrixWorld(true);
  const found: Object3D[] = [];
  model.traverse((node) => {
    if ((node as { isMesh?: boolean }).isMesh && !NOT_SOLID.test(node.name)) found.push(node);
  });
  return found;
}

/** The marker node named for the kind (spawn_a, spawn_b, objective), if the file has one. */
export function markerPosition(model: Object3D, kind: string): Vector3 | null {
  let found: Object3D | undefined;
  model.traverse((node) => {
    if (!found && node.name.startsWith(kind)) found = node;
  });
  return found ? new Box3().setFromObject(found).getCenter(new Vector3()) : null;
}

const caster = new Raycaster();

/** How far `position` can move along the unit direction (x, z) toward `distance` before a wall. */
function clearance(position: Vector3, dx: number, dz: number, distance: number, blocks: Object3D[]) {
  caster.set(new Vector3(position.x, BODY_RAY_HEIGHT_M, position.z), new Vector3(dx, 0, dz));
  caster.far = distance + BODY_RADIUS_M;
  const hit = caster.intersectObjects(blocks, false)[0];
  return hit ? Math.max(0, Math.min(distance, hit.distance - BODY_RADIUS_M)) : distance;
}

/** Moves `position` by (dx, dz) metres, stopping at solids; each axis alone so a wall can be slid along. */
export function moveWalker(position: Vector3, dx: number, dz: number, blocks: Object3D[]): void {
  if (dx !== 0) position.x += Math.sign(dx) * clearance(position, Math.sign(dx), 0, Math.abs(dx), blocks);
  if (dz !== 0) position.z += Math.sign(dz) * clearance(position, 0, Math.sign(dz), Math.abs(dz), blocks);
}

const heading = new Vector3();

/** Keeps a walker on the model's ground, for a model whose barriers are not known (yet). */
export function keepInside(position: Vector3, box: Box3): void {
  position.x = Math.min(Math.max(position.x, box.min.x), box.max.x);
  position.z = Math.min(Math.max(position.z, box.min.z), box.max.z);
}

/** Walks the camera `ahead` and `side` (-1, 0 or 1) for `seconds`, along where it looks, at eye height. */
export function walkCamera(camera: Camera, ahead: number, side: number, seconds: number, blocks: Object3D[]) {
  if (!ahead && !side) return;
  camera.getWorldDirection(heading);
  heading.y = 0;
  heading.normalize();
  // Forward and its right-hand side on the floor plane (x, z).
  const dx = heading.x * ahead - heading.z * side;
  const dz = heading.z * ahead + heading.x * side;
  const step = (WALK_SPEED_MPS * seconds) / Math.hypot(dx, dz);
  moveWalker(camera.position, dx * step, dz * step, blocks);
  camera.position.y = EYE_HEIGHT_M;
}
