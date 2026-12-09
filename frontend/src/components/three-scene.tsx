"use client";

import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { OrbitControls, PointerLockControls } from "@react-three/drei";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type MutableRefObject, type RefObject } from "react";
import { Box3, Vector3, type Object3D } from "three";
import { DotTracker, ViewOffset } from "@/components/dot-tracker";
import { ThemedBackdrop } from "@/components/themed-backdrop";
import type { InkDot } from "@/lib/ink-notes";
import {
  FOV_DEG,
  hideCollisionOnly,
  keepInside,
  framedPose,
  freeBands,
  type Frame,
  markerPosition,
  orbitPose,
  solids,
  topPose,
  walkCamera,
  walkPose,
} from "@/lib/scene-view";
import { sceneLook } from "@/lib/scene-look";
import { useDarkMode } from "@/lib/use-dark-mode";
import { WALKER_PUBLISH_S, walkerMoved, walkerOnPlan, type Walker } from "@/lib/walker";

export type ViewMode = "orbit" | "walk" | "top";

export interface SceneProps {
  model: Object3D;
  /** Drawn on the model but never in the way: kill zones. */
  overlay?: Object3D | null;
  /** Moving pieces over the model (the bots of a round), never in the way of the walker or the camera framing. */
  figures?: Object3D | null;
  /** Draw every frame, for pieces that move on their own clock. */
  live?: boolean;
  /** Lies on the floor under everything else and is never in the way: the sketch photo. */
  underlay?: Object3D | null;
  /** The failed rules' own spots: their boxes (page elements, by key) are moved onto them each frame. */
  dots?: readonly InkDot[];
  dotBoxes?: MutableRefObject<Map<string, HTMLElement>>;
  /** The run view's toolbar, hint and side-sheet bands (px): the default camera keeps them and the left column free of the model. */
  frame?: Frame;
  /** The notes list may be on screen (fullscreen, a narrow window): the model is centred right of its column. */
  notesShown?: boolean;
  /** Background colour (sRGB hex); null keeps the canvas clear, so the page behind shows. */
  sky: string | null;
  /** The theme the model is built in (sets sky, lights and floor); null for the ink look. */
  theme?: string | null;
  mode: ViewMode;
  /** Changes when something in `overlay` moved, so an on-demand frame is drawn. */
  redraw?: number;
  onLockChange: (locked: boolean) => void;
  /** Filled in walk mode with a function that captures the mouse. */
  lockRef: RefObject<(() => void) | null>;
  /** Told where the walker stands and looks as they walk, and null when walk mode ends. */
  onWalk?: (walker: Walker | null) => void;
}

// The mouse is captured only by the overlay's own click; drei locks on a click anywhere without this.
export const NO_CLICK_LOCK = "[data-no-click-lock]";

const FORWARD = ["KeyW", "ArrowUp"];
const BACK = ["KeyS", "ArrowDown"];
const LEFT = ["KeyA", "ArrowLeft"];
const RIGHT = ["KeyD", "ArrowRight"];

export function OrbitRig({ box, top = false, frame }: { box: Box3; top?: boolean; frame?: Frame }) {
  const camera = useThree((state) => state.camera);
  const invalidate = useThree((state) => state.invalidate);
  const width = useThree((state) => state.size.width);
  const height = useThree((state) => Math.max(state.size.height, 1));
  // Fixed at start, so a look switch keeps the view; it keeps the bands free whether or not the notes have come yet.
  const [pose] = useState(() => {
    if (frame) return framedPose(box, width, height, freeBands(width, height, frame), top);
    return top ? topPose(box, width / height) : orbitPose(box, width / height);
  });
  const extent = Math.max(...box.getSize(new Vector3()).toArray());

  useLayoutEffect(() => {
    camera.position.copy(pose.position);
    invalidate();
  }, [camera, invalidate, pose]);

  return (
    <OrbitControls
      makeDefault
      target={pose.target.toArray()}
      maxPolarAngle={top ? 0 : Math.PI / 2 - 0.02}
      maxDistance={extent * 3}
    />
  );
}

// Orbit renders on demand; a change of colours or overlay must ask for a frame.
function Redraw({
  model,
  overlay,
  underlay,
  figures,
  sky,
  tick,
  look,
}: {
  model: Object3D;
  overlay: Object3D | null;
  underlay: Object3D | null;
  figures: Object3D | null;
  sky: string | null;
  tick?: number;
  look: unknown;
}) {
  const invalidate = useThree((state) => state.invalidate);
  useEffect(() => invalidate(), [invalidate, model, overlay, underlay, figures, sky, tick, look]);
  return null;
}

export function WalkRig({
  box,
  blocks,
  spawn,
  onLockChange,
  lockRef,
  onWalk,
}: {
  box: Box3;
  blocks: Object3D[];
  spawn: Vector3 | null;
  onLockChange: (locked: boolean) => void;
  lockRef: RefObject<(() => void) | null>;
  onWalk?: (walker: Walker | null) => void;
}) {
  const camera = useThree((state) => state.camera);
  const [pose] = useState(() => walkPose(box, spawn));
  const controls = useRef<{ lock: () => void } | null>(null);
  const locked = useRef(false);
  const keys = useRef(new Set<string>());
  const reported = useRef<Walker | null>(null);
  const idle = useRef(0); // seconds since the last report
  const facing = useMemo(() => new Vector3(), []);

  const report = () => {
    camera.getWorldDirection(facing);
    const walker = walkerOnPlan(camera.position, facing, reported.current);
    if (!walkerMoved(reported.current, walker)) return;
    reported.current = walker;
    idle.current = 0;
    onWalk?.(walker);
  };

  useLayoutEffect(() => {
    camera.position.copy(pose.position);
    camera.lookAt(pose.target);
  }, [camera, pose]);

  // The marker goes with the rig: no walker once walk mode ends.
  useLayoutEffect(() => {
    report();
    return () => {
      reported.current = null;
      onWalk?.(null);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [onWalk]);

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
    keepInside(state.camera.position, box);
    idle.current += delta;
    if (idle.current >= WALKER_PUBLISH_S) report();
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
export default function ThreeScene({ model, overlay = null, underlay = null, figures = null, live = false, dots = [], dotBoxes, frame, notesShown = false, sky, theme = null, mode, redraw, onLockChange, lockRef, onWalk }: SceneProps) {
  const dark = useDarkMode();
  const look = useMemo(() => (theme ? sceneLook(theme, dark, sky) : null), [theme, dark, sky]);
  const box = useMemo(() => new Box3().setFromObject(model), [model]);
  const blocks = useMemo(() => {
    hideCollisionOnly(model);
    return solids(model);
  }, [model]);
  const spawn = useMemo(() => markerPosition(model, "spawn_a"), [model]);

  return (
    <Canvas
      camera={{ fov: FOV_DEG, near: 0.1, far: 2000 }}
      gl={{ alpha: true, antialias: true }}
      frameloop={mode === "walk" || live ? "always" : "demand"}
      shadows={look ? "percentage" : false}
    >
      {look ? (
        <ThemedBackdrop look={look} model={model} box={box} />
      ) : (
        <>
          {sky && <color attach="background" args={[sky]} />}
          <hemisphereLight args={["#ffffff", "#8c8c8c", 0.9]} />
          <directionalLight position={[40, 80, 60]} intensity={1.6} />
        </>
      )}
      <primitive object={model} />
      {dotBoxes && dots.length > 0 && <DotTracker dots={dots} boxes={dotBoxes} />}
      {frame && mode !== "walk" && <ViewOffset frame={frame} columnShown={notesShown} />}
      {underlay && <primitive object={underlay} />}
      {overlay && <primitive object={overlay} />}
      {figures && <primitive object={figures} />}
      <Redraw model={model} overlay={overlay} underlay={underlay} figures={figures} sky={sky} tick={redraw} look={look} />
      {mode !== "walk" ? (
        <OrbitRig key={mode} box={box} top={mode === "top"} frame={frame} />
      ) : (
        <WalkRig box={box} blocks={blocks} spawn={spawn} onLockChange={onLockChange} lockRef={lockRef} onWalk={onWalk} />
      )}
    </Canvas>
  );
}
