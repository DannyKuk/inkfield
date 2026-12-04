"use client";

import { createContext, useContext, useEffect } from "react";

/** How far down the model's controls reach on each side (px from its top); the sheets start below. */
export type Clearance = { left: number; right: number };

export const NO_CLEARANCE: Clearance = { left: 0, right: 0 };

export const ClearanceContext = createContext<(clearance: Clearance) => void>(() => {});

/** The model tells the shell where its toolbar ends, so the floating sheets never cover it. */
export function useReportClearance(left: number, right: number) {
  const report = useContext(ClearanceContext);
  useEffect(() => {
    report({ left, right });
    return () => report(NO_CLEARANCE);
  }, [report, left, right]);
}

/** The stage strip's steps card, which floats over the top of the model: the shell holds it, the strip registers it, the model reads it. */
export const StripContext = createContext<{ el: HTMLElement | null; set: (el: HTMLElement | null) => void }>({ el: null, set: () => {} });

/** The floating sheets at the left and right of the model: the shell holds their boxes, the model reads them. */
export const SidesContext = createContext<{
  left: HTMLElement | null;
  right: HTMLElement | null;
  setLeft: (el: HTMLElement | null) => void;
  setRight: (el: HTMLElement | null) => void;
}>({ left: null, right: null, setLeft: () => {}, setRight: () => {} });

export interface Box {
  left: number;
  right: number;
  top: number;
  bottom: number;
}

const SIDE_GAP_PX = 8;

/** How far each side's sheets reach into the model (px from its edge, plus a gap); null while the model is hidden (0 x 0), so the last answer stays. */
export function sideBands(root: Box, left: Box[], right: Box[]): { left: number; right: number } | null {
  if (root.right - root.left <= 0 && root.bottom - root.top <= 0) return null;
  // Only sheets that are on screen and over the model count: none when they stack below it.
  const over = (box: Box) => box.right > box.left && box.bottom > box.top && box.bottom > root.top && box.top < root.bottom;
  const reach = (edges: number[]) => (edges.length ? Math.max(0, Math.ceil(Math.max(...edges)) + SIDE_GAP_PX) : 0);
  return {
    left: reach(left.filter(over).map((box) => box.right - root.left)),
    right: reach(right.filter(over).map((box) => root.right - box.left)),
  };
}
