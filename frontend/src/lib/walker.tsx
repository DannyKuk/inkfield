"use client";

import { createContext, useContext, useState, useSyncExternalStore, type ReactNode } from "react";

/** The walking player on the plan: layout metres (y down) and the facing in degrees (0 is +x, 90 is down the plan). */
export interface Walker {
  x: number;
  y: number;
  heading: number;
}

const POSITION_EPS_M = 0.02;
const HEADING_EPS_DEG = 1;
/** Seconds between updates of the plan: the marker is a small part of the page and need not follow every frame. */
export const WALKER_PUBLISH_S = 0.066;

/** Layout (x, y) is the model's (x, z), so the walker's world position and look direction map straight onto the plan. */
export function walkerOnPlan(position: { x: number; z: number }, direction: { x: number; z: number }, previous?: Walker | null): Walker {
  // Looking straight up or down has no heading: keep the last one.
  const flat = Math.hypot(direction.x, direction.z) > 1e-6;
  const heading = flat ? (Math.atan2(direction.z, direction.x) * 180) / Math.PI : (previous?.heading ?? 0);
  return { x: position.x, y: position.z, heading };
}

/** Whether `next` moved or turned enough to be worth drawing again. */
export function walkerMoved(last: Walker | null, next: Walker): boolean {
  if (!last) return true;
  const turn = Math.abs(((next.heading - last.heading + 540) % 360) - 180);
  return Math.hypot(next.x - last.x, next.y - last.y) > POSITION_EPS_M || turn > HEADING_EPS_DEG;
}

type Listener = () => void;

/** Holds the walker outside React state, so only the marker redraws as the player moves. */
export class WalkerStore {
  private walker: Walker | null = null;
  private listeners = new Set<Listener>();

  get = () => this.walker;

  set = (walker: Walker | null) => {
    this.walker = walker;
    this.listeners.forEach((listener) => listener());
  };

  subscribe = (listener: Listener) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };
}

const WalkerContext = createContext<WalkerStore | null>(null);

/** Joins the 3D model's walker to the plan's marker. */
export function WalkerProvider({ children }: { children: ReactNode }) {
  const [store] = useState(() => new WalkerStore());
  return <WalkerContext.Provider value={store}>{children}</WalkerContext.Provider>;
}

const NONE = () => null;
const NEVER = () => () => {};

/** The walker's place on the plan, or null when nobody is walking (or no provider stands). */
export function useWalker(): Walker | null {
  const store = useContext(WalkerContext);
  return useSyncExternalStore(store?.subscribe ?? NEVER, store?.get ?? NONE, NONE);
}

/** Where the 3D model reports the walker (null when walking stops); undefined where no provider stands. */
export function useWalkerReport(): ((walker: Walker | null) => void) | undefined {
  return useContext(WalkerContext)?.set;
}
