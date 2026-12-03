import { act, createRoot, extend } from "@react-three/fiber";
import * as THREE from "three";
import { Box3, Group, Texture, Vector3, type Mesh, type WebGLRenderer } from "three";
import { expect, test, vi } from "vitest";
import { ThemedBackdrop } from "@/components/themed-backdrop";
import { sceneLook } from "@/lib/scene-look";

// jsdom has no WebGL: the room-light picture is a stand-in and the renderer a plain object.
const generated = vi.hoisted(() => ({ made: 0, disposed: 0 }));
vi.mock("@/lib/room-light", () => ({
  makeRoomLight: () => {
    generated.made++;
    return { texture: new Texture(), dispose: () => generated.disposed++ };
  },
}));

extend(THREE as unknown as Parameters<typeof extend>[0]); // the Canvas does this in the app
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const BOX = new Box3(new Vector3(-4, -0.1, -4), new Vector3(84, 3.5, 49));

function setUp() {
  const gl = {
    shadowMap: { enabled: false, autoUpdate: true, needsUpdate: false, type: 0 },
    setPixelRatio() {},
    setSize() {},
    render() {},
    dispose() {},
    domElement: document.createElement("canvas"),
    xr: { enabled: false, addEventListener() {}, removeEventListener() {} },
    capabilities: {},
    info: { autoReset: true },
  };
  const root = createRoot(document.createElement("canvas"));
  root.configure({
    gl: gl as unknown as WebGLRenderer,
    frameloop: "never",
    size: { width: 400, height: 300, top: 0, left: 0 },
    events: undefined,
  });
  return { gl, root };
}

const dayLook = sceneLook("industrial", false, null);
const nightLook = sceneLook("industrial", true, null);

async function show(root: ReturnType<typeof createRoot>, look = nightLook) {
  let store!: Awaited<ReturnType<typeof root.render>>;
  await act(async () => {
    store = await root.render(<ThemedBackdrop look={look} model={new Group()} box={BOX} />);
  });
  return store;
}

test("it sets sky, fog, reflections and held shadows up for the look", async () => {
  const { gl, root } = setUp();
  const { scene } = (await show(root)).getState();
  expect(scene.fog).not.toBeNull();
  expect(scene.environment).not.toBeNull();
  expect(scene.environmentIntensity).toBe(nightLook.env);
  expect(gl.shadowMap.autoUpdate).toBe(false);
  await act(async () => root.unmount());
});

test("leaving the look clears the fog and reflections and turns shadows back on, so Ink is as before", async () => {
  const { gl, root } = setUp();
  const { scene } = (await show(root)).getState();
  await act(async () => root.unmount());
  expect(scene.fog).toBeNull();
  expect(scene.environment).toBeNull();
  expect(scene.environmentIntensity).toBe(1);
  expect(gl.shadowMap.autoUpdate).toBe(true);
  expect(generated.disposed).toBe(generated.made);
  expect(scene.children).toHaveLength(0);
});

test("the sun's shadow target is freed when the look goes", async () => {
  const { root } = setUp();
  const { scene } = (await show(root)).getState();
  const sun = scene.children.find((c) => (c as { isDirectionalLight?: boolean }).isDirectionalLight) as unknown as {
    shadow: { map: { dispose: () => void } | null; dispose: () => void };
    dispose: () => void;
  };
  const disposed = vi.spyOn(sun, "dispose");
  await act(async () => root.unmount());
  expect(disposed).toHaveBeenCalled();
});

test("a new look repaints the sky and sun, and the light of the day is not the night's", async () => {
  const { root } = setUp();
  const store = await show(root, dayLook);
  const sun = store.getState().scene.children.find((c) => (c as { isDirectionalLight?: boolean }).isDirectionalLight) as unknown as { intensity: number };
  expect(sun.intensity).toBe(dayLook.sun.intensity);
  await show(root, nightLook);
  expect(sun.intensity).toBe(nightLook.sun.intensity);
  expect(sun.intensity).toBeLessThan(dayLook.sun.intensity);
  const dome = store.getState().scene.children.find((c) => (c as Mesh).material && "uniforms" in (c as Mesh).material) as Mesh;
  expect((dome.material as unknown as { uniforms: { horizon: { value: { getHexString(): string } } } }).uniforms.horizon.value.getHexString()).toBe(
    nightLook.skyHorizon.slice(1),
  );
  await act(async () => root.unmount());
});
