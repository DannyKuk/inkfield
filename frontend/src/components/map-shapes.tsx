import type { Cover, Wall } from "@/lib/layout";

export const WALL_M = 0.4;

export const pointsAttr = (points: readonly (readonly [number, number])[]) => points.map(([x, y]) => `${x},${y}`).join(" ");

export const MARKERS = [
  { key: "spawn_a", label: "A", name: "Spawn A", fill: "fill-sky-700 dark:fill-sky-500" },
  { key: "spawn_b", label: "B", name: "Spawn B", fill: "fill-orange-700 dark:fill-orange-500" },
  { key: "objective", label: "X", name: "Objective X", fill: "fill-emerald-700 dark:fill-emerald-500" },
] as const;

export function CoverShape({ cover }: { cover: Cover }) {
  return (
    <polygon
      data-kind={`cover-${cover.height}`}
      points={pointsAttr(cover.points)}
      strokeWidth={0.2}
      strokeLinejoin="round"
      className={
        cover.height === "full" ? "fill-foreground/45 stroke-foreground" : "fill-foreground/10 stroke-foreground/70"
      }
      strokeDasharray={cover.height === "full" ? undefined : "0.6 0.4"}
    />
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
          className={`${fill} stroke-background`}
          strokeWidth={0.2}
        />
      ) : (
        <circle cx={x} cy={y} r={radius} className={`${fill} stroke-background`} strokeWidth={0.2} />
      )}
      <text
        x={x}
        y={y}
        textAnchor="middle"
        dominantBaseline="central"
        fontSize={radius * 1.3}
        fontWeight={700}
        className="fill-background"
        pointerEvents="none"
      >
        {label}
      </text>
    </g>
  );
}
