"use client";

import { useEffect, useState } from "react";
import type { RoundFrames } from "@/lib/api";
import { seek, start, step, toggle, type PlayerState, type Speed } from "@/lib/round-player";

/** The round's clock: it runs while playing, on animation frames. */
export function useRoundClock(round: RoundFrames) {
  const [state, setState] = useState<PlayerState>(start);
  const playing = state.playing;
  useEffect(() => {
    if (!playing) return;
    let last = performance.now();
    let frame = requestAnimationFrame(function tick(now) {
      const ms = Math.min(Math.max(now - last, 0), 100); // a hidden tab doesn't jump ahead
      last = now;
      setState((was) => step(was, round, ms));
      frame = requestAnimationFrame(tick);
    });
    return () => cancelAnimationFrame(frame);
  }, [playing, round]);
  return {
    state,
    toggle: () => setState((was) => toggle(was, round)),
    seek: (t: number) => setState((was) => seek(was, round, t)),
    speed: (speed: Speed) => setState((was) => ({ ...was, speed })),
  };
}
