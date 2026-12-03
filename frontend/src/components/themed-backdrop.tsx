"use client";

import { useThree } from "@react-three/fiber";
import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import { Box3, BackSide, Color, DirectionalLight, ShaderMaterial, Vector3, type Object3D, type Scene, type Texture, type WebGLRenderer } from "three";
import { styleModel } from "@/lib/floor-texture";
import { makeRoomLight } from "@/lib/room-light";
import type { SceneLook } from "@/lib/scene-look";

// not-a-prompt: GLSL shader
const SKY_VERTEX = `
varying vec3 vDir;
void main() {
  vDir = normalize(position);
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}`;

// Tone mapping and colour space like the lit parts, so the horizon meets the fogged ground.
// not-a-prompt: GLSL shader
const SKY_FRAGMENT = `
uniform vec3 top;
uniform vec3 horizon;
varying vec3 vDir;
void main() {
  float up = clamp(vDir.y, 0.0, 1.0);
  gl_FragColor = vec4(mix(horizon, top, pow(up, 0.55)), 1.0);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}`;

function SkyDome({ look, centre }: { look: SceneLook; centre: Vector3 }) {
  const material = useMemo(
    () =>
      new ShaderMaterial({
        vertexShader: SKY_VERTEX,
        fragmentShader: SKY_FRAGMENT,
        uniforms: { top: { value: new Color() }, horizon: { value: new Color() } },
        side: BackSide,
        depthWrite: false,
        fog: false,
      }),
    [],
  );
  const invalidate = useThree((state) => state.invalidate);
  useLayoutEffect(() => {
    material.uniforms.top.value.set(look.skyTop);
    material.uniforms.horizon.value.set(look.skyHorizon);
    invalidate();
  }, [material, look, invalidate]);
  useEffect(() => () => material.dispose(), [material]);
  return (
    <mesh position={centre} renderOrder={-1} frustumCulled={false}>
      <sphereGeometry args={[1000, 32, 16]} />
      <primitive object={material} attach="material" />
    </mesh>
  );
}

// The helpers hold the mutations of three.js objects that the hooks hand out.
function aimSun(sun: DirectionalLight, look: SceneLook, box: Box3): void {
  const centre = box.getCenter(new Vector3());
  const size = box.getSize(new Vector3());
  const reach = Math.hypot(size.x, size.z) / 2 + 4;
  sun.color.set(look.sun.color);
  sun.intensity = look.sun.intensity;
  sun.position.copy(centre).addScaledVector(new Vector3(...look.sun.from).normalize(), reach * 2);
  sun.target.position.copy(centre);
  sun.target.updateMatrixWorld();
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  Object.assign(sun.shadow.camera, { left: -reach, right: reach, top: reach, bottom: -reach, near: 1, far: reach * 5 });
  sun.shadow.camera.updateProjectionMatrix();
  sun.shadow.bias = -0.0004;
  sun.shadow.normalBias = 0.05;
}

// The scene never moves, so the shadows are drawn once per change, not every frame.
function holdShadows(gl: WebGLRenderer, hold: boolean): void {
  gl.shadowMap.autoUpdate = !hold;
  gl.shadowMap.needsUpdate = true;
}

function setEnvironment(scene: Scene, texture: Texture | null, strength: number): void {
  scene.environment = texture;
  scene.environmentIntensity = strength;
}

function Sun({ look, box }: { look: SceneLook; box: Box3 }) {
  const sun = useMemo(() => new DirectionalLight(), []);
  const gl = useThree((state) => state.gl);
  const invalidate = useThree((state) => state.invalidate);
  // A primitive is never disposed by the renderer: this frees the 2048 px shadow target.
  useEffect(() => () => sun.dispose(), [sun]);
  useLayoutEffect(() => {
    aimSun(sun, look, box);
    holdShadows(gl, true);
    invalidate();
    return () => holdShadows(gl, false);
  }, [sun, look, box, gl, invalidate]);
  return (
    <>
      <primitive object={sun} />
      <primitive object={sun.target} />
    </>
  );
}

/** Room light reflected in the metal, from a picture drawn here (nothing is downloaded). */
function Reflections({ strength }: { strength: number }) {
  const gl = useThree((state) => state.gl);
  const scene = useThree((state) => state.scene);
  const invalidate = useThree((state) => state.invalidate);
  const strengthRef = useRef(strength);
  useEffect(() => {
    strengthRef.current = strength;
    if (scene.environment) {
      setEnvironment(scene, scene.environment, strength);
      invalidate();
    }
  }, [scene, strength, invalidate]);
  useEffect(() => {
    const light = makeRoomLight(gl);
    setEnvironment(scene, light.texture, strengthRef.current);
    invalidate();
    return () => {
      setEnvironment(scene, null, 1);
      light.dispose();
    };
  }, [gl, scene, invalidate]);
  return null;
}

/** Sky, ground, haze, lights and shadows for a themed model; the ink look has none of them. */
export function ThemedBackdrop({ look, model, box }: { look: SceneLook; model: Object3D; box: Box3 }) {
  const centre = useMemo(() => box.getCenter(new Vector3()), [box]);
  const extent = Math.max(...box.getSize(new Vector3()).toArray(), 1);
  const invalidate = useThree((state) => state.invalidate);
  useLayoutEffect(() => {
    styleModel(model, look);
    invalidate();
  }, [model, look, invalidate]);
  return (
    <>
      <fog attach="fog" args={[look.skyHorizon, extent * 1.0, extent * 4]} />
      <SkyDome look={look} centre={centre} />
      <mesh rotation-x={-Math.PI / 2} position={[centre.x, -0.12, centre.z]} receiveShadow>
        <circleGeometry args={[extent * 8, 64]} />
        <meshStandardMaterial color={look.ground} roughness={1} />
      </mesh>
      <hemisphereLight args={[look.hemi.sky, look.hemi.ground, look.hemi.intensity]} />
      <Sun look={look} box={box} />
      <Reflections strength={look.env} />
    </>
  );
}
