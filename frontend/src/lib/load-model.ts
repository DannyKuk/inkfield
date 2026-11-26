import type { Object3D } from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";

/** Downloads a `.glb`; `onProgress` gets 0 to 1 when the server says how big the file is. */
export function loadModel(
  url: string,
  onProgress: (fraction: number | null) => void,
): { done: Promise<Object3D>; cancel: () => void } {
  let cancelled = false;
  const done = new Promise<Object3D>((resolve, reject) => {
    new GLTFLoader().load(
      url,
      (gltf) => (cancelled ? reject(new Error("cancelled")) : resolve(gltf.scene)),
      (event) => {
        if (!cancelled) onProgress(event.lengthComputable && event.total > 0 ? event.loaded / event.total : null);
      },
      (error) => {
        if (cancelled) reject(new Error("cancelled"));
        else reject(error instanceof Error ? error : new Error("the model did not load"));
      },
    );
  });
  return { done, cancel: () => (cancelled = true) };
}
