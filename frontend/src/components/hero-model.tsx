import type { ReactNode } from "react";

type Pt = readonly [number, number];
type Seg = readonly [number, number, number, number];
type Rect = readonly [number, number, number, number];
type Kind = "wall" | "low" | "full";

// The whiteboard sample's map (80 x 60 m, y down), as the reader and the rules see it.
const OUTLINE: Seg[] = [
  [6, 6, 74, 6],
  [74, 6, 74, 54],
  [6, 54, 74, 54],
  [6, 6, 6, 54],
];
const WALLS: Seg[] = [
  [16, 16, 16, 28],
  [16, 28, 28, 28],
  [64, 44, 64, 32],
  [64, 32, 52, 32],
  [32, 16, 50, 16],
  [32, 21, 46, 21],
  [48, 44, 30, 44],
  [48, 39, 34, 39],
  [24, 34, 24, 50],
  [56, 26, 56, 10],
];
const LOW: Rect[] = [
  [45.5, 33, 4, 3.5],
  [15, 35, 4, 4],
  [59, 19, 4, 4],
];
const FULL: Rect[] = [[34, 25, 11, 4]];
const MARKERS = [
  { at: [12, 46], label: "A", color: "var(--sA)" },
  { at: [68, 14], label: "B", color: "var(--sB)" },
  { at: [40, 34], label: "X", color: "var(--obj)" },
] as const;
const SIGHT: { a: Pt; b: Pt; note: string } = { a: [57.25, 26.25], b: [6.2, 37.83], note: "52 m open line" };

// Isometric projection: x and y in metres, z up.
const C = 0.866;
const S = 0.5;
const r2 = (n: number) => Math.round(n * 100) / 100;
const xy = (x: number, y: number, z = 0): [number, number] => [r2((x - y) * C), r2((x + y) * S - z)];
const P = (x: number, y: number, z = 0) => xy(x, y, z).join(",");
const mid = (a: Pt, b: Pt): Pt => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];

const segBox = ([x1, y1, x2, y2]: Seg, t = 0.8): Rect =>
  x1 === x2
    ? [x1 - t / 2, Math.min(y1, y2) - t / 2, t, Math.abs(y2 - y1) + t]
    : [Math.min(x1, x2) - t / 2, y1 - t / 2, Math.abs(x2 - x1) + t, t];

type Box = { x: number; y: number; w: number; h: number; z: number; kind: Kind };

const INK = { stroke: "var(--foreground)", strokeWidth: 0.2, strokeLinejoin: "round" } as const;

function Block({ x, y, w, h, z, kind }: Box) {
  const top = kind === "full" ? "var(--face-e)" : "var(--card)";
  return (
    <g>
      <polygon points={[P(x + w, y), P(x + w, y + h), P(x + w, y + h, z), P(x + w, y, z)].join(" ")} fill="var(--face-e)" {...INK} />
      <polygon points={[P(x, y + h), P(x + w, y + h), P(x + w, y + h, z), P(x, y + h, z)].join(" ")} fill="var(--face-s)" {...INK} />
      <polygon points={[P(x, y, z), P(x + w, y, z), P(x + w, y + h, z), P(x, y + h, z)].join(" ")} fill={top} {...INK} />
    </g>
  );
}

function Pad({ at, color, rad = 3 }: { at: Pt; color: string; rad?: number }) {
  const pts = Array.from({ length: 20 }, (_, i) => {
    const a = (i / 20) * Math.PI * 2;
    return P(at[0] + Math.cos(a) * rad, at[1] + Math.sin(a) * rad, 0.02);
  });
  return <polygon points={pts.join(" ")} fill={color} fillOpacity={0.25} stroke={color} strokeWidth={0.25} />;
}

function Label({ at, text, color }: { at: Pt; text: string; color: string }) {
  const [lx, ly] = xy(at[0], at[1], 6.5);
  return (
    <g>
      <polyline points={`${P(at[0], at[1], 0.1)} ${P(at[0], at[1], 4.6)}`} fill="none" stroke="var(--foreground)" strokeWidth={0.2} />
      <circle cx={lx} cy={ly} r={2.2} fill={color} />
      <text x={lx} y={ly + 0.85} textAnchor="middle" fill="var(--on-mark)" fontSize={2.4} fontWeight={700}>
        {text}
      </text>
    </g>
  );
}

/** The ink line drawing of the whiteboard sample's map, as the 3D view's first look. */
export function HeroModel({ className }: { className?: string }) {
  const boxes: Box[] = [
    ...WALLS.map((s) => segBox(s)).map(([x, y, w, h]) => ({ x, y, w, h, z: 3.2, kind: "wall" as const })),
    ...LOW.map(([x, y, w, h]) => ({ x, y, w, h, z: 1.1, kind: "low" as const })),
    ...FULL.map(([x, y, w, h]) => ({ x, y, w, h, z: 2.6, kind: "full" as const })),
  ].sort((a, b) => a.x + a.w / 2 + a.y + a.h / 2 - (b.x + b.w / 2 + b.y + b.h / 2));

  // The two far sides of the outline are drawn before the walls, the near ones after.
  const back: Box[] = [];
  const near: Box[] = [];
  for (const s of OUTLINE) {
    const [x, y, w, h] = segBox(s, 0.8);
    (((s[1] === s[3] && s[1] < 10) || (s[0] === s[2] && s[0] < 10)) ? back : near).push({ x, y, w, h, z: 3.2, kind: "wall" });
  }

  const blocks = (list: Box[]): ReactNode => list.map((b, i) => <Block key={`${b.x}-${b.y}-${i}`} {...b} />);
  const note = mid(SIGHT.a, SIGHT.b);
  const [bx, by] = xy(note[0], note[1], 0.05);
  const [tx, ty] = xy(note[0], note[1], 7);

  return (
    <svg
      viewBox="-55 -9 128 82"
      role="img"
      aria-label="3D line drawing of the whiteboard sample's map from above at an angle, with the 52 metre open line of sight marked."
      className={`[--face-e:#dfe5ee] [--face-s:#c3ccda] [--obj:#047857] [--sA:#0369a1] [--sB:#c2410c] dark:[--face-e:#222c44] dark:[--face-s:#2e3a57] dark:[--obj:#10b981] dark:[--sA:#0ea5e9] dark:[--sB:#f97316] ${className ?? ""}`}
    >
      <polygon points={[P(0, 0), P(80, 0), P(80, 60), P(0, 60)].join(" ")} fill="var(--card)" fillOpacity={0.7} stroke="var(--foreground)" strokeWidth={0.25} />
      <polyline
        points={`${P(SIGHT.a[0], SIGHT.a[1], 0.03)} ${P(SIGHT.b[0], SIGHT.b[1], 0.03)}`}
        fill="none"
        stroke="var(--should)"
        strokeWidth={0.35}
        strokeDasharray="1 .8"
        strokeLinecap="round"
      />
      {MARKERS.map((m) => (
        <Pad key={m.label} at={m.at} color={m.color} rad={m.label === "X" ? 2.4 : 3} />
      ))}
      {blocks(back)}
      {blocks(boxes)}
      {blocks(near)}
      {MARKERS.map((m) => (
        <Label key={m.label} at={m.at} text={m.label} color={m.color} />
      ))}
      <g>
        <polyline points={`${bx},${by} ${tx},${ty + 1}`} fill="none" stroke="var(--should)" strokeWidth={0.18} />
        <circle cx={bx} cy={by} r={0.6} fill="var(--should)" />
        <text
          x={tx - 1}
          y={ty}
          textAnchor="start"
          fill="var(--should)"
          fontSize={2.7}
          fontWeight={700}
          stroke="var(--background)"
          strokeWidth={0.8}
          strokeLinejoin="round"
          paintOrder="stroke"
          style={{ fontFamily: "var(--font-kalam)" }}
        >
          {SIGHT.note}
        </text>
      </g>
    </svg>
  );
}
