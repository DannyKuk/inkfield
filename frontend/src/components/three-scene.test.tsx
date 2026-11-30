import { fireEvent, render, screen } from "@testing-library/react";
import { forwardRef, useEffect, useImperativeHandle } from "react";
import { Box3, BoxGeometry, Group, Mesh, PerspectiveCamera, Vector3 } from "three";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import ThreeScene, { WalkRig } from "./three-scene";

// jsdom has no WebGL. The r3f hooks give a fake camera and keep the frame callback, and the
// pointer-lock controls bind their click like drei does: to the selector's elements, else the document.
const fake = vi.hoisted(() => ({
  camera: null as unknown,
  frame: null as null | ((state: { camera: unknown }, delta: number) => void),
  lock: vi.fn(),
  controls: null as null | { onLock?: () => void; onUnlock?: () => void },
}));

vi.mock("@react-three/fiber", () => ({
  Canvas: () => null,
  useThree: (pick: (state: unknown) => unknown) => pick({ camera: fake.camera, invalidate: () => {} }),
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
  OrbitControls: () => null,
}));

const box = new Box3(new Vector3(0, 0, 0), new Vector3(40, 3.5, 30));

function renderRig() {
  const lockRef = { current: null as (() => void) | null };
  const onLockChange = vi.fn();
  const view = render(
    <>
      <button>Theme</button>
      <WalkRig box={box} blocks={[]} spawn={new Vector3(8, 0, 15)} onLockChange={onLockChange} lockRef={lockRef} />
    </>,
  );
  return { ...view, lockRef, onLockChange };
}

const camera = () => fake.camera as PerspectiveCamera;
const press = (code: string) => fireEvent.keyDown(window, { code });
const release = (code: string) => fireEvent.keyUp(window, { code });
const frame = (seconds: number) => fake.frame!({ camera: fake.camera }, seconds);
const lockMouse = () => fake.controls!.onLock!();

beforeEach(() => {
  fake.camera = new PerspectiveCamera();
  fake.lock.mockClear();
});

afterEach(() => vi.restoreAllMocks());

test("it starts at the spawn at eye height, looking toward the middle of the map", () => {
  renderRig();
  const { x, y, z } = camera().position;
  expect([x, y, z]).toEqual([8, 1.7, 15]);
  expect(camera().getWorldDirection(new Vector3()).x).toBeGreaterThan(0.9); // the middle is at x = 20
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
