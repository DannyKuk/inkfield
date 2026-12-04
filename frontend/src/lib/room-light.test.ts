import type { WebGLRenderer } from "three";
import { expect, test, vi } from "vitest";
import { makeRoomLight } from "./room-light";

// The renderer's PMREM needs WebGL, so the generator and the room are stand-ins that count what is freed.
const freed = vi.hoisted(() => ({ room: 0, target: 0, generator: 0 }));
vi.mock("three", async (importOriginal) => {
  const three = await importOriginal<typeof import("three")>();
  class Generator {
    fromScene() {
      return { texture: new three.Texture(), dispose: () => freed.target++ };
    }
    dispose() {
      freed.generator++;
    }
  }
  return { ...three, PMREMGenerator: Generator };
});
vi.mock("three/addons/environments/RoomEnvironment.js", async () => {
  const { Scene } = await import("three");
  return {
    RoomEnvironment: class extends Scene {
      dispose() {
        freed.room++;
      }
    },
  };
});

test("disposing the room light frees the room, its picture and the generator", () => {
  const light = makeRoomLight({} as WebGLRenderer);
  expect(light.texture).toBeDefined();
  expect(freed).toEqual({ room: 0, target: 0, generator: 0 });
  light.dispose();
  expect(freed).toEqual({ room: 1, target: 1, generator: 1 });
});
