"use client";

import { useWalker } from "@/lib/walker";

/** The walking player on the plan: a dot with a cone for where they look; nothing when nobody walks. */
export function WalkerMarker({ size }: { size: readonly [number, number] }) {
  const walker = useWalker();
  if (!walker) return null;
  const [width, height] = size;
  // The camera may go past the map's edge (the floor margin): pin the dot to the plan.
  const x = Math.min(Math.max(walker.x, 0), width);
  const y = Math.min(Math.max(walker.y, 0), height);
  const radius = Math.max(...size) / 75;
  const reach = radius * 3.4;
  const half = Math.PI / 5; // the cone is 72 degrees wide
  const edge = `${reach * Math.cos(half)} ${reach * Math.sin(half)}`;
  return (
    <g
      data-kind="walker"
      role="img"
      aria-label="You, walking"
      transform={`translate(${x} ${y}) rotate(${walker.heading})`}
      pointerEvents="none"
    >
      <path
        d={`M 0 0 L ${reach * Math.cos(half)} ${-reach * Math.sin(half)} A ${reach} ${reach} 0 0 1 ${edge} Z`}
        className="fill-fuchsia-700/30 dark:fill-fuchsia-500/30"
      />
      <circle r={radius} className="fill-fuchsia-700 stroke-card dark:fill-fuchsia-500" strokeWidth={0.2} />
    </g>
  );
}
