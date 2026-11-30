"use client";

import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { OrbitControls, PointerLockControls } from "@react-three/drei";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject } from "react";
import { Box3, Vector3, type Object3D } from "three";
import {
  markerPosition,
  orbitPose,
  hideCollisionOnly,
  solids,
  walkCamera,
  walkPose,
} from "@/lib/scene-view";

export type ViewMode = "orbit" | "walk";

export interface SceneProps {
  model: Object3D;
  /** Background colour (sRGB hex). */
  sky: string;
  mode: ViewMode;
  onLockChange: (locked: boolean) => void;
  /** Filled in walk mode with a function that captures the mouse. */
  lockRef: RefObject<(() => void) | null>;
}

// The mouse is captured only by the overlay's own click; drei locks on a click anywhere without this.
export const NO_CLICK_LOCK = "[data-no-click-lock]";

const FORWARD = ["KeyW", "ArrowUp"];
const BACK = ["KeyS", "ArrowDown"];
const LEFT = ["KeyA", "ArrowLeft"];
const RIGHT = ["KeyD", "ArrowRight"];

function OrbitRig({ box }: { box: Box3 }) {
  const camera = useThree((state) => state.camera);
  const invalidate = useThree((state) => state.invalidate);
  const [pose] = useState(() => orbitPose(box)); // fixed at start, so a theme switch keeps the view
  const extent = Math.max(...box.getSize(new Vector3()).toArray());

  useLayoutEffect(() => {
    camera.position.copy(pose.position);
    invalidate();
  }, [camera, invalidate, pose]);

  return (
    <OrbitControls
      makeDefault
      target={pose.target.toArray()}
      maxPolarAngle={Math.PI / 2 - 0.02}
      maxDistance={extent * 3}
    />
  );
}

export function WalkRig({
  box,
  blocks,
  spawn,
  onLockChange,
  lockRef,
}: {
  box: Box3;
  blocks: Object3D[];
  spawn: Vector3 | null;
  onLockChange: (locked: boolean) => void;
  lockRef: RefObject<(() => void) | null>;
}) {
  const camera = useThree((state) => state.camera);
  const [pose] = useState(() => walkPose(box, spawn));
  const controls = useRef<{ lock: () => void } | null>(null);
  const locked = useRef(false);
  const keys = useRef(new Set<string>());

  useLayoutEffect(() => {
    camera.position.copy(pose.position);
    camera.lookAt(pose.target);
  }, [camera, pose]);

  useEffect(() => {
    lockRef.current = () => controls.current?.lock();
    const pressed = keys.current;
    const down = (e: KeyboardEvent) => pressed.add(e.code);
    const up = (e: KeyboardEvent) => pressed.delete(e.code);
    const reset = () => pressed.clear();
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    window.addEventListener("blur", reset);
    return () => {
      lockRef.current = null;
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
      window.removeEventListener("blur", reset);
    };
  }, [lockRef]);

  useFrame((state, delta) => {
    if (!locked.current) return;
    const held = (names: string[]) => (names.some((n) => keys.current.has(n)) ? 1 : 0);
    walkCamera(
      state.camera,
      held(FORWARD) - held(BACK),
      held(RIGHT) - held(LEFT),
      Math.min(delta, 0.1),
      blocks,
    );
  });

  return (
    <PointerLockControls
      ref={controls as never}
      selector={NO_CLICK_LOCK}
      onLock={() => {
        locked.current = true;
        onLockChange(true);
      }}
      onUnlock={() => {
        locked.current = false;
        keys.current.clear();
        onLockChange(false);
      }}
    />
  );
}

// The Canvas, the lights and the camera controls; the toolbar and messages live in `ThreeViewer`.
export default function ThreeScene({ model, sky, mode, onLockChange, lockRef }: SceneProps) {
  const box = useMemo(() => new Box3().setFromObject(model), [model]);
  const blocks = useMemo(() => {
    hideCollisionOnly(model);
    return solids(model);
  }, [model]);
  const spawn = useMemo(() => markerPosition(model, "spawn_a"), [model]);

  return (
    <Canvas camera={{ fov: 55, near: 0.1, far: 2000 }} frameloop={mode === "walk" ? "always" : "demand"}>
      <color attach="background" args={[sky]} />
      <hemisphereLight args={["#ffffff", "#8c8c8c", 0.9]} />
      <directionalLight position={[40, 80, 60]} intensity={1.6} />
      <primitive object={model} />
      {mode === "orbit" ? (
        <OrbitRig box={box} />
      ) : (
        <WalkRig box={box} blocks={blocks} spawn={spawn} onLockChange={onLockChange} lockRef={lockRef} />
      )}
    </Canvas>
  );
}
