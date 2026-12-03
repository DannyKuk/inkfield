"use client";

import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, type MutableRefObject } from "react";
import { Vector3, type Camera } from "three";
import { LINE_HEIGHT_PX, PIN_PX, type InkDot, type InkNote } from "@/lib/ink-notes";

const TOP_PX = 56; // the toolbar
const BOTTOM_PX = 6; // a chip may cover the hint under the model
const DOT_PX = 8;
const BORDER_PX = 4;
const MIN_LIST_PX = 54; // a chip this short still shows three lines
const point = new Vector3();

export interface NotePlace {
  x: number;
  y: number;
  /** The spot is behind the camera. */
  behind: boolean;
  /** The chip goes below its spot (there is more room there than above it). */
  flip: boolean;
  /** The most the chip's lines may take of the height before the list scrolls, so the chip never leaves the view. */
  maxHeight: number;
}

/** Where a note's spot is on screen (pixels from the view's top-left), which way its chip goes and how tall it may be. */
export function notePlace(note: InkNote, camera: Camera, size: { width: number; height: number }): NotePlace {
  point.set(note.x, 0.05, note.y).project(camera);
  const x = (point.x * size.width) / 2 + size.width / 2;
  const y = -(point.y * size.height) / 2 + size.height / 2;
  const list = note.lines.length * LINE_HEIGHT_PX + BORDER_PX;
  const above = y - TOP_PX - PIN_PX - DOT_PX;
  const below = size.height - y - BOTTOM_PX - PIN_PX - DOT_PX;
  const flip = above < list && below > above;
  return { x, y, behind: point.z > 1, flip, maxHeight: Math.max(Math.min(list, MIN_LIST_PX), Math.min(list, flip ? below : above)) };
}

/** Moves the note boxes onto their spots each frame; the boxes themselves are page elements. */
export function NoteTracker({
  notes,
  dots = [],
  boxes,
}: {
  notes: readonly InkNote[];
  dots?: readonly InkDot[];
  boxes: MutableRefObject<Map<string, HTMLElement>>;
}) {
  const invalidate = useThree((state) => state.invalidate);
  // The boxes appear after the scene's first frame; ask for another so they are placed.
  useEffect(() => invalidate(), [invalidate, notes, dots]);
  useFrame(({ camera, size }) => {
    for (const dot of dots) {
      const box = boxes.current.get(dot.key);
      if (!box) continue;
      const place = notePlace({ key: dot.key, x: dot.x, y: dot.y, lines: [] }, camera, size);
      box.style.transform = `translate(${place.x}px, ${place.y}px)`;
      box.style.visibility = place.behind ? "hidden" : "visible";
    }
    for (const note of notes) {
      const box = boxes.current.get(note.key);
      if (!box) continue;
      const place = notePlace(note, camera, size);
      box.style.transform = `translate(${place.x}px, ${place.y}px)`;
      box.style.visibility = place.behind ? "hidden" : "visible";
      box.dataset.flip = place.flip ? "down" : "up";
      box.style.setProperty("--note-max", `${place.maxHeight}px`);
    }
  });
  return null;
}
