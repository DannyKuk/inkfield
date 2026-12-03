import { describe, expect, test } from "vitest";
import { BoxGeometry, Box3, Group, Mesh, PerspectiveCamera, Vector3 } from "three";
import {
  EYE_HEIGHT_M,
  FOV_DEG,
  hideCollisionOnly,
  keepInside,
  markerPosition,
  moveWalker,
  orbitPose,
  solids,
  themeLabel,
  topPose,
  walkCamera,
  walkPose,
} from "./scene-view";

function mesh(name: string, size: [number, number, number], at: [number, number, number]) {
  const m = new Mesh(new BoxGeometry(...size));
  m.name = name;
  m.position.set(...at);
  return m;
}

// A floor, a wall across z = 10 (0.4 m thick) and spawn A, as the .glb has them (y up).
function map() {
  const model = new Group();
  model.add(mesh("floor", [60, 0.1, 40], [20, -0.05, 10]));
  model.add(mesh("wall", [20, 3.5, 0.4], [10, 1.75, 10]));
  model.add(mesh("spawn_a", [2, 0.06, 2], [5, 0.03, 20]));
  model.updateMatrixWorld(true);
  return model;
}

describe("themeLabel", () => {
  test("names the known themes and tidies unknown ones", () => {
    expect(themeLabel("industrial")).toBe("Industrial");
    expect(themeLabel("desert")).toBe("Desert");
    expect(themeLabel("sci-fi_lab")).toBe("Sci fi lab");
  });
});

describe("camera poses", () => {
  const box = new Box3().setFromObject(map());

  test("orbit looks at the middle of the map from the bottom edge (+z), from above", () => {
    const { position, target } = orbitPose(box);
    expect(target.x).toBeCloseTo(20);
    expect(target.y).toBe(0);
    expect(position.z).toBeGreaterThan(target.z);
    expect(position.y).toBeGreaterThan(5);
  });

  test("walk starts at eye height on the spawn, facing the middle", () => {
    const spawn = markerPosition(map(), "spawn_a");
    expect(spawn).not.toBeNull();
    const { position, target } = walkPose(box, spawn);
    expect([position.x, position.y, position.z]).toEqual([5, EYE_HEIGHT_M, 20]);
    expect(target.x).toBeCloseTo(20);
    expect(target.y).toBe(EYE_HEIGHT_M);
  });

  test("without a spawn it starts in the middle and still faces somewhere", () => {
    const { position, target } = walkPose(box, null);
    expect(position.distanceTo(target)).toBeGreaterThan(0.5);
  });

  test("a narrow view steps back until the map's width fits", () => {
    const wide = orbitPose(box, 16 / 9);
    const narrow = orbitPose(box, 0.6);
    expect(narrow.position.distanceTo(narrow.target)).toBeGreaterThan(wide.position.distanceTo(wide.target));
    expect(narrow.target).toEqual(wide.target);
  });

  test("top looks straight down on the middle, with the map's top edge up", () => {
    const { position, target } = topPose(box);
    expect([position.x, target.x]).toEqual([target.x, 20]);
    expect(position.z - target.z).toBeGreaterThan(0);
    expect(position.z - target.z).toBeLessThan(0.1);
  });

  // Half the floor seen from height h: h * tan(fov / 2) up and down, times the aspect across.
  const seen = (height: number, aspect: number) => {
    const half = height * Math.tan((FOV_DEG * Math.PI) / 360);
    return { across: 2 * half * aspect, along: 2 * half };
  };

  test.each([16 / 9, 1, 0.6])("top sees the whole map in a view of aspect %d", (aspect) => {
    const { position } = topPose(box, aspect);
    const view = seen(position.y, aspect);
    const size = box.getSize(new Vector3());
    expect(view.across).toBeGreaterThanOrEqual(size.x);
    expect(view.along).toBeGreaterThanOrEqual(size.z);
  });

  test("a narrow view puts the top camera higher", () => {
    expect(topPose(box, 0.6).position.y).toBeGreaterThan(topPose(box, 16 / 9).position.y);
  });

  test("a walker is kept on the model's ground", () => {
    const at = new Vector3(-30, EYE_HEIGHT_M, 80);
    keepInside(at, box);
    expect([at.x, at.y, at.z]).toEqual([box.min.x, EYE_HEIGHT_M, box.max.z]);
  });

  test("a model without the marker gives none", () => {
    expect(markerPosition(map(), "objective")).toBeNull();
  });
});

describe("walking", () => {
  test("the floor and the markers are not solid", () => {
    expect(solids(map()).map((m) => m.name)).toEqual(["wall"]);
  });

  test("a wall stops the walker short, and does not stop sliding along it", () => {
    const blocks = solids(map());
    const at = new Vector3(8, EYE_HEIGHT_M, 15);
    moveWalker(at, 0, -10, blocks); // toward the wall at z = 10.2
    expect(at.z).toBeGreaterThan(10.2);
    expect(at.z).toBeLessThan(10.7);
    const stopped = at.z;
    moveWalker(at, 2, -3, blocks); // along it still works, into it does not
    expect(at.x).toBeCloseTo(10);
    expect(at.z).toBeCloseTo(stopped);
  });

  test("a collision-only part is not drawn but still stops the walker", () => {
    const model = map();
    model.add(mesh("barrier-colonly", [20, 3.5, 0.4], [10, 1.75, 5]));
    model.updateMatrixWorld(true);
    hideCollisionOnly(model);
    expect(model.getObjectByName("barrier-colonly")?.visible).toBe(false);
    expect(model.getObjectByName("wall")?.visible).toBe(true);
    const at = new Vector3(8, EYE_HEIGHT_M, 8);
    moveWalker(at, 0, -3, solids(model)); // toward the barrier at z = 5.2
    expect(at.z).toBeGreaterThan(5.2);
    expect(at.z).toBeLessThan(5.7);
  });

  test("open floor lets the walker move the full step", () => {
    const at = new Vector3(8, EYE_HEIGHT_M, 15);
    moveWalker(at, 3, 1, solids(map()));
    expect([at.x, at.z]).toEqual([11, 16]);
  });

  test("walkCamera moves along the view at walking speed and keeps eye height", () => {
    const camera = new PerspectiveCamera();
    camera.position.set(8, 3, 15);
    camera.lookAt(8, 3, 14); // toward -z
    walkCamera(camera, 1, 0, 0.5, []);
    expect(camera.position.z).toBeCloseTo(13); // 4 m/s for half a second
    expect(camera.position.x).toBeCloseTo(8);
    expect(camera.position.y).toBe(EYE_HEIGHT_M);
    walkCamera(camera, 0, 1, 0.5, []); // right of -z is +x
    expect(camera.position.x).toBeCloseTo(10);
  });
});
