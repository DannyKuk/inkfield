"use client";

import { Map2d } from "@/components/map-2d";
import { WALL_M } from "@/components/map-shapes";
import { RemovedCover, RemovedWall } from "@/components/removed-shapes";
import type { FixAction, Point } from "@/lib/api";
import type { Layout } from "@/lib/layout";
import { diffLayouts, labelSpot, lanesOf, pointAlong, removedPieces, uncoveredParts, walkLabel, type Box, type Keepout, type Lane, type LayoutDiff, type MarkerKey } from "@/lib/fix-round";

const pointsAttr = (points: readonly Point[]) => points.map(([x, y]) => `${x},${y}`).join(" ");
const OUTLINE = "stroke-change";

/** One map of a fix option; `before` outlines what the fix will change, `after` outlines what it did and fades what was there. */
export function ChangeMap({
  view,
  before,
  after,
  lanes = [],
  actions = [],
  className,
}: {
  view: "before" | "after";
  before: Layout;
  after: Layout;
  /** The sight lines and walks of the rules the fix clears: the lines on the map as it is now, the walks on the changed one. */
  lanes?: readonly Lane[];
  /** The fix's changes: which covers it removes. */
  actions?: readonly FixAction[];
  className?: string;
}) {
  const diff = diffLayouts(before, after);
  const layout = view === "before" ? before : after;
  const unit = Math.max(...layout.size_m);
  const shown = lanesOf(lanes, view);
  const markers = Object.values(layout.markers) as Point[];
  return (
    <Map2d
      layout={layout}
      markerScale={1.8}
      className={className}
      underlay={<ChangeUnderlay view={view} unit={unit} lanes={shown} markers={markers} />}
      overlay={
        <ChangeOutline
          view={view}
          diff={diff}
          unit={unit}
          lanes={shown}
          markers={markers}
          bounds={layout.size_m}
          goneCovers={removedPieces(before, after, actions).covers}
        />
      }
    />
  );
}

/** The walks and sight lines, under the markers so no letter is crossed. */
function ChangeUnderlay({
  view,
  unit,
  lanes,
  markers,
}: {
  view: "before" | "after";
  unit: number;
  lanes: readonly Lane[];
  /** Where A, B and X stand on this map: a line ending there gets no dot over the letter. */
  markers: readonly Point[];
}) {
  const line = unit / 90;
  return (
    <g data-testid="change-under" data-view={view} pointerEvents="none">
      {lanes.map(({ rule, kind, points }, i) => {
        const ends = [points[0], points[points.length - 1]].filter(([x, y]) => markers.every(([mx, my]) => Math.hypot(x - mx, y - my) > 1));
        // A sight line is dashed, a walk dotted along its turns.
        const dash = kind === "walk" ? `${line * 0.5} ${line * 2}` : `${line * 4} ${line * 2}`;
        return (
          <g key={`lane-${i}`} data-kind={`${kind}-line`} data-rule={rule} className="stroke-should">
            <polyline
              points={pointsAttr(points)}
              fill="none"
              strokeWidth={line * 1.5}
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeDasharray={dash}
            />
            {ends.map(([x, y], j) => (
              <circle key={j} cx={x} cy={y} r={line * 2} className="fill-should" strokeWidth={0} />
            ))}
          </g>
        );
      })}
    </g>
  );
}

/** The spot a marker left, outlined in the marker's shape, and an arrow from it to where it stands now; over the marker, as a move can be smaller than the marker. */
function OldSpot({ marker, from, to, unit }: { marker: MarkerKey; from: Point; to: Point; unit: number }) {
  const line = unit / 90;
  const r = unit / 33;
  const ring = r * 0.75; // smaller than the marker, so it still reads next to it
  const [fx, fy] = from;
  const [tx, ty] = to;
  const far = Math.hypot(tx - fx, ty - fy);
  const [dx, dy] = far > 0 ? [(tx - fx) / far, (ty - fy) / far] : [0, 0];
  // The head points at the new marker and stops at its edge, so it never crosses the letter.
  const tip: Point = [tx - dx * r * 1.05, ty - dy * r * 1.05];
  const reach = Math.max(far - r * 1.05, 0); // too short a move shows the outline alone
  const head = Math.min(r * 0.7, reach * 0.6);
  const base: Point = [tip[0] - dx * head, tip[1] - dy * head];
  const side: Point = [-dy * head * 0.6, dx * head * 0.6];
  const dash = `${line * 1.2} ${line}`;
  return (
    <g data-kind="ghost-marker" data-marker={marker} className={OUTLINE}>
      {marker === "objective" ? (
        <rect x={fx - ring} y={fy - ring} width={ring * 2} height={ring * 2} rx={ring * 0.25} strokeWidth={line} strokeDasharray={dash} className="fill-none" />
      ) : (
        <circle cx={fx} cy={fy} r={ring} strokeWidth={line} strokeDasharray={dash} className="fill-none" />
      )}
      {reach >= r * 0.5 && (
        <g data-kind="move-arrow">
          <line x1={fx} y1={fy} x2={base[0]} y2={base[1]} strokeWidth={line} strokeLinecap="round" />
          <polygon
            points={pointsAttr([tip, [base[0] + side[0], base[1] + side[1]], [base[0] - side[0], base[1] - side[1]]])}
            strokeWidth={line * 0.5}
            strokeLinejoin="round"
            className="fill-change"
          />
        </g>
      )}
    </g>
  );
}

function ChangeOutline({
  view,
  diff,
  unit,
  lanes,
  markers,
  bounds,
  goneCovers,
}: {
  view: "before" | "after";
  diff: LayoutDiff;
  unit: number;
  lanes: readonly Lane[];
  /** Where A, B and X stand on this map, and the map's size: walk labels keep clear of them. */
  markers: readonly Point[];
  bounds: Point;
  /** The covers the fix removes outright. */
  goneCovers: readonly (readonly Point[])[];
}) {
  const ring = unit / 12;
  const line = unit / 90;
  const ghost = view === "after";
  // The shapes the change leaves out stay as faded ghosts after, and are outlined before.
  const gone = { walls: diff.removedWalls, covers: diff.removedCovers };
  const fresh = { walls: diff.addedWalls, covers: diff.addedCovers };
  const shown = view === "before" ? gone : fresh;
  const size = unit / 30;
  // The marker discs, the ring round a moved marker and the old spot: no walk label covers them.
  const keepouts: Keepout[] = [
    ...markers.map((at) => ({ at, radius: (unit / 33) * 1.4 })),
    ...diff.moved.map(({ from, to }) => ({ at: ghost ? to : from, radius: ring })),
    ...(ghost ? diff.moved.map(({ from }) => ({ at: from, radius: (unit / 33) * 1.4 })) : []),
  ];
  const placed: Box[] = [];
  return (
    <g data-testid="change-outline" data-view={view} pointerEvents="none">
      {ghost && diff.moved.map(({ key, from, to }) => <OldSpot key={`old-${key}`} marker={key} from={from} to={to} unit={unit} />)}
      {diff.moved.map(({ key, from, to }) => {
        const [x, y] = ghost ? to : from;
        return (
          <circle
            key={key}
            data-kind="change-ring"
            data-marker={key}
            cx={x}
            cy={y}
            r={ring}
            strokeWidth={line * 1.5}
            strokeDasharray={ghost ? undefined : `${line * 2} ${line * 1.5}`}
            className={`fill-none ${OUTLINE}`}
          />
        );
      })}

      {shown.covers.map((cover, i) => (
        <polygon
          key={`cover-${i}`}
          data-kind="change-cover"
          points={pointsAttr(cover.points)}
          strokeWidth={line * 2}
          strokeLinejoin="round"
          strokeDasharray={ghost ? undefined : `${line * 2} ${line * 1.5}`}
          className={`fill-change/15 ${OUTLINE}`}
        />
      ))}
      {shown.walls.map((wall, i) => (
        <g key={`wall-${i}`}>
          {/* Wider than the wall on any map size, with the wall redrawn on top so it stays readable. */}
          <line
            data-kind="change-wall"
            x1={wall.a[0]}
            y1={wall.a[1]}
            x2={wall.b[0]}
            y2={wall.b[1]}
            strokeWidth={Math.max(unit / 50, WALL_M * 2)}
            strokeLinecap="butt"
            className={OUTLINE}
          />
          <line
            x1={wall.a[0]}
            y1={wall.a[1]}
            x2={wall.b[0]}
            y2={wall.b[1]}
            strokeWidth={WALL_M}
            strokeLinecap="butt"
            className="stroke-foreground"
          />
        </g>
      ))}

      {ghost && (
        <g data-kind="removed">
          {goneCovers.map((points, i) => (
            <RemovedCover key={`c${i}`} points={points} line={line} />
          ))}
          {/* Only what no new wall covers, so an opened gap stays open. */}
          {gone.walls
            .flatMap((wall) => uncoveredParts(wall, diff.addedWalls))
            .map((wall, i) => (
              <RemovedWall key={`w${i}`} a={wall.a} b={wall.b} unit={unit} line={line} />
            ))}
        </g>
      )}
      {lanes.map((lane, i) => {
        const text = walkLabel(lane);
        if (!text) return null;
        const other = lanes.find((l) => l !== lane && l.kind === "walk" && walkLabel(l));
        // Each label starts on the side of its walk facing away from the other walk.
        const side = other && pointAlong(other.points, 0.5)[1] < pointAlong(lane.points, 0.5)[1] ? 1 : -1;
        const spot = labelSpot(lane.points, text, size, side, keepouts, placed, bounds);
        placed.push(spot.box);
        const [x, y] = spot.at;
        return (
          <text
            key={`label-${i}`}
            data-kind="walk-label"
            x={x}
            y={y}
            textAnchor="middle"
            dominantBaseline="central"
            fontSize={size}
            fontWeight={600}
            strokeWidth={size * 0.3}
            strokeLinejoin="round"
            paintOrder="stroke"
            className="fill-foreground stroke-card"
          >
            {text}
          </text>
        );
      })}
    </g>
  );
}
