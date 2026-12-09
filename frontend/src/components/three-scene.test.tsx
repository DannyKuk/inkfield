import { fireEvent, render, screen } from "@testing-library/react";
import { Children, forwardRef, isValidElement, useEffect, useImperativeHandle, type ReactNode } from "react";
import { Box3, BoxGeometry, Group, Mesh, PerspectiveCamera, Vector3 } from "three";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { ViewOffset } from "./dot-tracker";
import ThreeScene, { OrbitRig, WalkRig } from "./three-scene";
import { framedPose, freeBands, NOTE_COLUMN_PX, orbitPose, topPose } from "@/lib/scene-view";

// jsdom has no WebGL. The r3f hooks give a fake camera and canvas size and keep the frame callback; the
// Canvas keeps its props (the scene tree) instead of drawing; the pointer-lock controls bind their click
// like drei does: to the selector's elements, else the document.
const fake = vi.hoisted(() => ({
  camera: null as unknown,
  size: { width: 800, height: 450 },
  frame: null as null | ((state: { camera: unknown }, delta: number) => void),
  lock: vi.fn(),
  controls: null as null | { onLock?: () => void; onUnlock?: () => void },
  orbit: null as null | { maxPolarAngle?: number; target?: number[] },
  canvas: null as null | { children?: unknown; gl?: { alpha?: boolean } },
}));

vi.mock("@react-three/fiber", () => ({
  Canvas: (props: { children?: unknown; gl?: { alpha?: boolean } }) => {
    fake.canvas = props;
    return null;
  },
  useThree: (pick: (state: unknown) => unknown) =>
    pick({ camera: fake.camera, size: fake.size, invalidate: () => {} }),
  useFrame: (callback: typeof fake.frame) => {
    fake.frame = callback;
  },
}));

vi.mock("@react-three/drei", () => ({
  PointerLockControls: forwardRef(function PointerLockControls(
    props: { selector?: string; onLock?: () => void; onUnlock?: () => void },
    ref,
  ) {
    useImperativeHandle(ref, () => ({ lock: fake.lock }));
    fake.controls = props;
    useEffect(() => {
      const elements = props.selector ? Array.from(document.querySelectorAll(props.selector)) : [document];
      const handler = () => fake.lock();
      elements.forEach((element) => element.addEventListener("click", handler));
      return () => elements.forEach((element) => element.removeEventListener("click", handler));
    }, [props.selector]);
    return null;
  }),
  OrbitControls: (props: { maxPolarAngle?: number; target?: number[] }) => {
    fake.orbit = props;
    return null;
  },
}));

const box = new Box3(new Vector3(0, 0, 0), new Vector3(40, 3.5, 30));

function renderRig() {
  const lockRef = { current: null as (() => void) | null };
  const onLockChange = vi.fn();
  const onWalk = vi.fn();
  const view = render(
    <>
      <button>Theme</button>
      <WalkRig box={box} blocks={[]} spawn={new Vector3(8, 0, 15)} onLockChange={onLockChange} lockRef={lockRef} onWalk={onWalk} />
    </>,
  );
  return { ...view, lockRef, onLockChange, onWalk };
}

const camera = () => fake.camera as PerspectiveCamera;
const press = (code: string) => fireEvent.keyDown(window, { code });
const release = (code: string) => fireEvent.keyUp(window, { code });
const frame = (seconds: number) => fake.frame!({ camera: fake.camera }, seconds);
const lockMouse = () => fake.controls!.onLock!();

beforeEach(() => {
  fake.camera = new PerspectiveCamera();
  fake.size = { width: 800, height: 450 };
  fake.orbit = null;
  fake.canvas = null;
  fake.lock.mockClear();
});

afterEach(() => vi.restoreAllMocks());

test("it starts at the spawn at eye height, looking toward the middle of the map", () => {
  renderRig();
  const { x, y, z } = camera().position;
  expect([x, y, z]).toEqual([8, 1.7, 15]);
  expect(camera().getWorldDirection(new Vector3()).x).toBeGreaterThan(0.9); // the middle is at x = 20
});

test("it reports the walker on the plan from the start, then as they move, at most every 66 ms, and clears it at the end", () => {
  const { onWalk, unmount } = renderRig();
  expect(onWalk).toHaveBeenCalledTimes(1);
  const [first] = onWalk.mock.calls[0];
  expect(first.x).toBeCloseTo(8);
  expect(first.y).toBeCloseTo(15); // the model's z is the plan's y
  expect(first.heading).toBeCloseTo(0); // facing +x, along the plan

  lockMouse();
  press("KeyW");
  frame(0.03);
  expect(onWalk).toHaveBeenCalledTimes(1); // too soon
  frame(0.05);
  expect(onWalk).toHaveBeenCalledTimes(2);
  expect(onWalk.mock.calls[1][0].x).toBeCloseTo(8.32);

  unmount();
  expect(onWalk).toHaveBeenLastCalledWith(null);
});

test("turning on the spot is reported too, and standing still is not", () => {
  const { onWalk } = renderRig();
  lockMouse();
  frame(0.1);
  expect(onWalk).toHaveBeenCalledTimes(1);
  camera().lookAt(8, 1.7, 40); // toward +z: down the plan
  frame(0.1);
  expect(onWalk).toHaveBeenCalledTimes(2);
  expect(onWalk.mock.calls[1][0].heading).toBeCloseTo(90);
});

test("keys move it only while the mouse is captured", () => {
  renderRig();
  press("KeyW");
  frame(0.25);
  expect(camera().position.x).toBe(8); // not locked: no move

  lockMouse();
  frame(0.1);
  expect(camera().position.x).toBeCloseTo(8.4); // 4 m/s for a tenth of a second, toward +x
  release("KeyW");
  frame(0.1);
  expect(camera().position.x).toBeCloseTo(8.4);
});

test("a long frame moves it no further than 0.1 s of walking", () => {
  renderRig();
  lockMouse();
  press("KeyW");
  frame(5);
  expect(camera().position.x).toBeCloseTo(8.4);
});

test("keys are forgotten when the mouse is released and when the window loses focus", () => {
  renderRig();
  lockMouse();
  press("KeyW");
  fake.controls!.onUnlock!();
  lockMouse();
  frame(0.25);
  expect(camera().position.x).toBe(8);

  press("KeyW");
  fireEvent.blur(window);
  frame(0.25);
  expect(camera().position.x).toBe(8);
});

test("the key listeners are added once and removed when the rig goes away", () => {
  const add = vi.spyOn(window, "addEventListener");
  const remove = vi.spyOn(window, "removeEventListener");
  const { unmount } = renderRig();
  const mine = (calls: unknown[][]) =>
    calls.filter(([name]) => ["keydown", "keyup", "blur"].includes(name as string));
  const added = mine(add.mock.calls);
  expect(added.map(([name]) => name).sort()).toEqual(["blur", "keydown", "keyup"]);

  unmount();
  const removed = mine(remove.mock.calls);
  for (const call of added) expect(removed).toContainEqual(call); // same handler, so really gone
  press("KeyW");
  expect(() => frame(0.25)).not.toThrow();
});

test("a click anywhere else does not capture the mouse; the overlay's lock function does", () => {
  const { lockRef, onLockChange } = renderRig();
  fireEvent.click(screen.getByRole("button", { name: "Theme" }));
  fireEvent.click(document.body);
  fireEvent.click(document);
  expect(fake.lock).not.toHaveBeenCalled();

  lockRef.current!();
  expect(fake.lock).toHaveBeenCalledTimes(1);
  lockMouse();
  expect(onLockChange).toHaveBeenCalledWith(true);
  fake.controls!.onUnlock!();
  expect(onLockChange).toHaveBeenLastCalledWith(false);
});

test("the scene hides the collision-only parts of the model it is given", () => {
  const model = new Group();
  for (const name of ["wall", "barrier-colonly"]) {
    const mesh = new Mesh(new BoxGeometry(1, 1, 1));
    mesh.name = name;
    model.add(mesh);
  }
  render(<ThreeScene model={model} sky="#ffffff" mode="orbit" onLockChange={() => {}} lockRef={{ current: null }} />);
  expect(model.getObjectByName("barrier-colonly")?.visible).toBe(false);
  expect(model.getObjectByName("wall")?.visible).toBe(true);
});

test("walking never leaves the model's ground, even where no wall stops it", () => {
  renderRig();
  lockMouse();
  press("KeyW"); // toward +x, with nothing in the way
  for (let i = 0; i < 100; i++) frame(0.1); // 40 m of walking from x = 8
  expect(camera().position.x).toBe(box.max.x);
  expect(camera().position.y).toBeCloseTo(1.7);
});

test("the top rig looks straight down from high enough for the view's shape, and cannot tilt", () => {
  fake.size = { width: 400, height: 800 }; // a tall, narrow view
  render(<OrbitRig box={box} top />);
  expect(fake.orbit!.maxPolarAngle).toBe(0);
  expect(camera().position.toArray()).toEqual(topPose(box, 0.5).position.toArray());
});

test("the orbit rig tilts down to just above the floor and stands back for a narrow view", () => {
  fake.size = { width: 400, height: 800 };
  render(<OrbitRig box={box} />);
  expect(fake.orbit!.maxPolarAngle).toBeCloseTo(Math.PI / 2 - 0.02);
  expect(camera().position.toArray()).toEqual(orbitPose(box, 0.5).position.toArray());
});

// The scene tree the Canvas was given, flattened.
function tree(): { type: unknown; key: string | null; props: Record<string, unknown> }[] {
  const out: { type: unknown; key: string | null; props: Record<string, unknown> }[] = [];
  const walk = (nodes: unknown) =>
    Children.forEach(nodes as ReactNode, (node) => {
      if (!isValidElement(node)) return;
      const props = node.props as Record<string, unknown>;
      out.push({ type: node.type, key: node.key, props });
      walk(props.children);
    });
  walk(fake.canvas!.children);
  return out;
}

const scene = (props: Partial<Parameters<typeof ThreeScene>[0]>) => (
  <ThreeScene model={new Group()} sky={null} mode="orbit" onLockChange={() => {}} lockRef={{ current: null }} {...props} />
);

test("the overlay is drawn next to the model, and only when there is one", () => {
  const model = new Group();
  const overlay = new Group();
  const { rerender } = render(scene({ model, overlay }));
  const objects = () => tree().filter((n) => n.type === "primitive").map((n) => n.props.object);
  expect(objects()).toEqual([model, overlay]);
  rerender(scene({ model, overlay: null }));
  expect(objects()).toEqual([model]);
});

test("figures are drawn next to the model, and only when there are some", () => {
  const model = new Group();
  const figures = new Group();
  const { rerender } = render(scene({ model, figures }));
  const objects = () => tree().filter((n) => n.type === "primitive").map((n) => n.props.object);
  expect(objects()).toEqual([model, figures]);
  rerender(scene({ model, figures: null }));
  expect(objects()).toEqual([model]);
});

test("a live scene draws every frame; otherwise only when something changes, and always in Walk", () => {
  const loop = () => (fake.canvas as unknown as { frameloop: string }).frameloop;
  const { rerender } = render(scene({}));
  expect(loop()).toBe("demand");
  rerender(scene({ live: true }));
  expect(loop()).toBe("always");
  rerender(scene({ live: false, mode: "walk" }));
  expect(loop()).toBe("always");
});

test("the walker's solids come from the model alone, never from the figures", () => {
  const model = new Group();
  const wall = new Mesh(new BoxGeometry(), undefined);
  wall.name = "wall";
  model.add(wall);
  const figures = new Group();
  figures.add(new Mesh(new BoxGeometry(), undefined));
  render(scene({ model, figures, mode: "walk" }));
  expect(tree().find((n) => n.type === WalkRig)?.props.blocks).toEqual([wall]);
});

test("without a sky the canvas stays clear, so the table behind shows; with one it is the background", () => {
  const { rerender } = render(scene({ sky: null }));
  expect(fake.canvas!.gl?.alpha).toBe(true);
  expect(tree().some((n) => n.type === "color")).toBe(false);
  rerender(scene({ sky: "#abcdef" }));
  expect(tree().find((n) => n.type === "color")?.props.args).toEqual(["#abcdef"]);
});

test("Orbit and Top are separate rigs, so switching between them starts the new camera afresh", () => {
  const { rerender } = render(scene({ mode: "orbit" }));
  const rig = () => tree().find((n) => n.type === OrbitRig);
  expect(rig()).toMatchObject({ key: "orbit", props: { top: false } });
  rerender(scene({ mode: "top" }));
  expect(rig()).toMatchObject({ key: "top", props: { top: true } });
  rerender(scene({ mode: "walk" }));
  expect(rig()).toBeUndefined();
  expect(tree().some((n) => n.type === WalkRig)).toBe(true);
});

const FRAME = { top: 48, bottom: 44 };

test("with the run view's frame the orbit and top rigs keep the column and bands free; without it they are as before", () => {
  fake.size = { width: 1030, height: 320 };
  const bands = freeBands(1030, 320, FRAME);
  const { unmount } = render(<OrbitRig box={box} frame={FRAME} />);
  expect(camera().position.toArray()).toEqual(framedPose(box, 1030, 320, bands).position.toArray());
  unmount();
  fake.camera = new PerspectiveCamera();
  render(<OrbitRig box={box} top frame={FRAME} />);
  expect(camera().position.toArray()).toEqual(framedPose(box, 1030, 320, bands, true).position.toArray());
  fake.camera = new PerspectiveCamera();
  fake.size = { width: 400, height: 800 };
  render(<OrbitRig box={box} />);
  expect(camera().position.toArray()).toEqual(orbitPose(box, 0.5).position.toArray());
});

test("the picture shifts right by half the column while the list may show, and for the bands always; it is cleared on leaving", () => {
  fake.size = { width: 1030, height: 320 };
  const { rerender, unmount } = render(<ViewOffset frame={FRAME} columnShown />);
  expect(camera().view).toMatchObject({ enabled: true, offsetX: -NOTE_COLUMN_PX / 2, offsetY: -2, fullWidth: 1030, width: 1030 });
  rerender(<ViewOffset frame={FRAME} columnShown={false} />);
  expect(camera().view).toMatchObject({ enabled: true, offsetX: -0, offsetY: -2 });
  rerender(<ViewOffset frame={{ top: 44, bottom: 44 }} columnShown={false} />);
  expect(camera().view?.enabled ?? false).toBe(false);
  rerender(<ViewOffset frame={FRAME} columnShown />);
  unmount();
  expect(camera().view?.enabled ?? false).toBe(false);
});

test("only a scene with the run view's frame shifts its picture, and never while walking", () => {
  const offset = () => tree().find((n) => n.type === ViewOffset);
  const { rerender } = render(scene({ frame: FRAME, notesShown: true }));
  expect(offset()?.props).toMatchObject({ frame: FRAME, columnShown: true });
  expect(tree().find((n) => n.type === OrbitRig)?.props.frame).toBe(FRAME);
  rerender(scene({ frame: FRAME, notesShown: true, mode: "walk" }));
  expect(offset()).toBeUndefined();
  rerender(scene({ notesShown: true }));
  expect(offset()).toBeUndefined();
});
