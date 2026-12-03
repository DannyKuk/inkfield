"use client";

import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useLayoutEffect, type MutableRefObject } from "react";
import { Vector3, type Camera, type PerspectiveCamera } from "three";
import type { InkDot } from "@/lib/ink-notes";
import { noteColumn } from "@/lib/scene-view";

const point = new Vector3();

export interface DotPlace {
  x: number;
  y: number;
  /** The spot is behind the camera. */
  behind: boolean;
}

/** Where a dot's spot is on screen, in pixels from the view's top-left. */
export function dotPlace(dot: Pick<InkDot, "x" | "y">, camera: Camera, size: { width: number; height: number }): DotPlace {
  point.set(dot.x, 0.05, dot.y).project(camera);
  return {
    x: (point.x * size.width) / 2 + size.width / 2,
    y: -(point.y * size.height) / 2 + size.height / 2,
    behind: point.z > 1,
  };
}

/** Moves the dot boxes onto their spots each frame; the boxes themselves are page elements. */
export function DotTracker({ dots, boxes }: { dots: readonly InkDot[]; boxes: MutableRefObject<Map<string, HTMLElement>> }) {
  const invalidate = useThree((state) => state.invalidate);
  // The boxes appear after the scene's first frame; ask for another so they are placed.
  useEffect(() => invalidate(), [invalidate, dots]);
  useFrame(({ camera, size }) => {
    for (const dot of dots) {
      const box = boxes.current.get(dot.key);
      if (!box) continue;
      const place = dotPlace(dot, camera, size);
      box.style.transform = `translate(${place.x}px, ${place.y}px)`;
      box.style.visibility = place.behind ? "hidden" : "visible";
    }
  });
  return null;
}

/** How far right the picture moves so the model is centred in the part of the panel the notes list leaves free. */
export function viewShift(width: number, shift: boolean): number {
  return shift ? noteColumn(width) / 2 : 0;
}

/** Shifts the camera's picture right by `viewShift` without moving the camera, so orbiting still turns about the model. */
export function ViewOffset({ shift }: { shift: boolean }) {
  const camera = useThree((state) => state.camera) as PerspectiveCamera;
  const width = useThree((state) => state.size.width);
  const height = useThree((state) => state.size.height);
  const invalidate = useThree((state) => state.invalidate);
  useLayoutEffect(() => {
    if (!camera.isPerspectiveCamera) return;
    const px = viewShift(width, shift);
    if (px > 0) camera.setViewOffset(width, height, -px, 0, width, height);
    else camera.clearViewOffset();
    invalidate();
  }, [camera, width, height, shift, invalidate]);
  useLayoutEffect(
    () => () => {
      if (camera.isPerspectiveCamera) camera.clearViewOffset();
    },
    [camera],
  );
  return null;
}
