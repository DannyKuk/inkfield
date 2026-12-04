import { PMREMGenerator, type Texture, type WebGLRenderer } from "three";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";

/** Room light for the metal to reflect, drawn here (nothing is downloaded); `dispose` frees all of it. */
export function makeRoomLight(gl: WebGLRenderer): { texture: Texture; dispose: () => void } {
  const generator = new PMREMGenerator(gl);
  const room = new RoomEnvironment();
  const target = generator.fromScene(room, 0.04);
  return {
    texture: target.texture,
    dispose: () => {
      room.dispose();
      target.dispose();
      generator.dispose();
    },
  };
}
