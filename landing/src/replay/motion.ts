// How the 3D view moves: under reduced motion it never turns on its own and never glides.

export interface Motion {
  autoRotate: boolean;
  /** Orbit's own units: about one turn a minute at 1. */
  autoRotateSpeed: number;
  /** Damping keeps the model gliding after a drag. */
  damping: boolean;
}

export function motionFor(reduced: boolean): Motion {
  return { autoRotate: !reduced, autoRotateSpeed: 0.5, damping: !reduced };
}

export const REDUCED_MOTION = "(prefers-reduced-motion: reduce)";

export function prefersReducedMotion(): boolean {
  return typeof matchMedia === "function" && matchMedia(REDUCED_MOTION).matches;
}
