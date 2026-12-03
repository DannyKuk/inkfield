import { useId } from "react";
import type { Cover, Wall } from "@/lib/layout";

export const WALL_M = 0.4;

export const pointsAttr = (points: readonly (readonly [number, number])[]) => points.map(([x, y]) => `${x},${y}`).join(" ");

export const MARKERS = [
  { key: "spawn_a", label: "A", name: "Spawn A", fill: "fill-sky-700 dark:fill-sky-500" },
  { key: "spawn_b", label: "B", name: "Spawn B", fill: "fill-orange-700 dark:fill-orange-500" },
  { key: "objective", label: "X", name: "Objective X", fill: "fill-emerald-700 dark:fill-emerald-500" },
] as const;

type Pt = readonly [number, number];

/** A fence's rail: the centre line along its footprint's longest edge, and posts at most 2.5 m apart. */
export function fenceRail(points: readonly Pt[]): { from: Pt; to: Pt; posts: Pt[] } {
  let d: Pt = [1, 0];
  let longest = 0;
  points.forEach((p, i) => {
    const q = points[(i + 1) % points.length];
    const len = Math.hypot(q[0] - p[0], q[1] - p[1]);
    if (len > longest) [longest, d] = [len, [(q[0] - p[0]) / len, (q[1] - p[1]) / len]];
  });
  const n: Pt = [-d[1], d[0]];
  const along = points.map(([x, y]) => x * d[0] + y * d[1]);
  const across = points.reduce((sum, [x, y]) => sum + x * n[0] + y * n[1], 0) / points.length;
  const at = (t: number): Pt => [d[0] * t + n[0] * across, d[1] * t + n[1] * across];
  const [lo, hi] = [Math.min(...along), Math.max(...along)];
  const gaps = Math.max(1, Math.ceil((hi - lo) / 2.5));
  return { from: at(lo), to: at(hi), posts: Array.from({ length: gaps + 1 }, (_, i) => at(lo + ((hi - lo) * i) / gaps)) };
}

/** Full cover is solid ink, low cover is hatched, an approved fence is a rail with posts. */
export function CoverShape({ cover }: { cover: Cover }) {
  const hatch = `hatch-${useId().replace(/:/g, "")}`;
  if (cover.fence) {
    const { from, to, posts } = fenceRail(cover.points);
    return (
      <g data-kind={`cover-${cover.height}`} data-fence="true">
        <line x1={from[0]} y1={from[1]} x2={to[0]} y2={to[1]} strokeWidth={0.22} className="stroke-foreground" />
        {posts.map(([x, y], i) => (
          <rect key={i} x={x - 0.3} y={y - 0.3} width={0.6} height={0.6} className="fill-foreground" />
        ))}
      </g>
    );
  }
  if (cover.height === "full") {
    return (
      <polygon
        data-kind="cover-full"
        points={pointsAttr(cover.points)}
        strokeWidth={0.2}
        strokeLinejoin="round"
        className="fill-foreground stroke-foreground"
      />
    );
  }
  return (
    <>
      <defs>
        <pattern id={hatch} width={0.9} height={0.9} patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <line x1={0} y1={0} x2={0} y2={0.9} strokeWidth={0.16} className="stroke-foreground/70" />
        </pattern>
      </defs>
      <polygon
        data-kind="cover-low"
        points={pointsAttr(cover.points)}
        fill={`url(#${hatch})`}
        strokeWidth={0.2}
        strokeLinejoin="round"
        className="stroke-foreground"
      />
    </>
  );
}

export function WallLine({ wall }: { wall: Wall }) {
  return (
    <line
      data-kind="wall"
      x1={wall.a[0]}
      y1={wall.a[1]}
      x2={wall.b[0]}
      y2={wall.b[1]}
      strokeWidth={WALL_M}
      strokeLinecap="round"
      className="stroke-foreground"
    />
  );
}

/** A spawn (circle) or the objective (square) with its letter, at `at` in metres. */
export function MarkerGlyph({
  marker,
  at: [x, y],
  radius,
}: {
  marker: (typeof MARKERS)[number];
  at: readonly [number, number];
  radius: number;
}) {
  const { key, label, name, fill } = marker;
  return (
    <g data-kind={key} role="img" aria-label={name}>
      {key === "objective" ? (
        <rect
          x={x - radius}
          y={y - radius}
          width={radius * 2}
          height={radius * 2}
          rx={radius * 0.25}
          className={`${fill} stroke-card`}
          strokeWidth={0.2}
        />
      ) : (
        <circle cx={x} cy={y} r={radius} className={`${fill} stroke-card`} strokeWidth={0.2} />
      )}
      <text
        x={x}
        y={y}
        textAnchor="middle"
        dominantBaseline="central"
        fontSize={radius * 1.3}
        fontWeight={700}
        className="fill-on-mark"
        pointerEvents="none"
      >
        {label}
      </text>
    </g>
  );
}
