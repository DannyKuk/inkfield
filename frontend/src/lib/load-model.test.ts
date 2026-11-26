import { beforeEach, expect, test, vi } from "vitest";
import { loadModel } from "./load-model";

// The loader is held until the test calls one of its callbacks.
type Hooks = {
  onLoad: (file: { scene: unknown }) => void;
  onProgress: (event: { lengthComputable: boolean; loaded: number; total: number }) => void;
  onError: (error: unknown) => void;
};
const loader = vi.hoisted(() => ({}) as Hooks);
vi.mock("three/addons/loaders/GLTFLoader.js", () => ({
  GLTFLoader: class {
    load(
      _url: string,
      onLoad: Hooks["onLoad"],
      onProgress: Hooks["onProgress"],
      onError: Hooks["onError"],
    ) {
      Object.assign(loader, { onLoad, onProgress, onError });
    }
  },
}));

beforeEach(() => vi.clearAllMocks());

test("it resolves with the scene and reports progress as a fraction", async () => {
  const progress = vi.fn();
  const { done } = loadModel("http://api/x.glb", progress);
  loader.onProgress({ lengthComputable: true, loaded: 50, total: 200 });
  loader.onProgress({ lengthComputable: false, loaded: 50, total: 0 });
  loader.onLoad({ scene: "the scene" });
  expect(await done).toBe("the scene");
  expect(progress.mock.calls).toEqual([[0.25], [null]]);
});

test("a failure rejects with an error", async () => {
  const { done } = loadModel("http://api/x.glb", () => {});
  loader.onError(new ErrorEvent("error"));
  await expect(done).rejects.toThrow("the model did not load");
});

test("after cancel, a result or a failure rejects as cancelled and reports nothing", async () => {
  const progress = vi.fn();
  const first = loadModel("http://api/x.glb", progress);
  first.cancel();
  loader.onProgress({ lengthComputable: true, loaded: 1, total: 2 });
  loader.onError(new Error("network"));
  await expect(first.done).rejects.toThrow("cancelled");
  expect(progress).not.toHaveBeenCalled();

  const second = loadModel("http://api/x.glb", progress);
  second.cancel();
  loader.onLoad({ scene: "late" });
  await expect(second.done).rejects.toThrow("cancelled");
});
