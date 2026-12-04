"use client";

import { Map2d } from "@/components/map-2d";
import { WALL_M } from "@/components/map-shapes";
import { RemovedCover, RemovedWall } from "@/components/removed-shapes";
import type { FixAction, Point } from "@/lib/api";
import type { Layout } from "@/lib/layout";
import { diffLayouts, removedPieces, uncoveredParts, type Lane, type LayoutDiff, type MarkerKey } from "@/lib/fix-round";

const LABELS: Record<MarkerKey, string> = { spawn_a: "A", spawn_b: "B", objective: "X" };
const pointsAttr = (points: readonly Point[]) => points.map(([x, y]) => `${x},${y}`).join(" ");
const OUTLINE = "stroke-change";

/** One map of a fix option; `before` outlines what the fix will change, `after` outlines what it did and fades what was there. */
export function ChangeMap({
  view,
  before,
  after,
  lanes = [],
  actions = [],
}: {
  view: "before" | "after";
  before: Layout;
  after: Layout;
  /** The sight lines and walks of the rules the fix clears; drawn on the map as it is now. */
  lanes?: readonly Lane[];
  /** The fix's changes: which covers it removes. */
  actions?: readonly FixAction[];
}) {
  const diff = diffLayouts(before, after);
  const layout = view === "before" ? before : after;
  const unit = Math.max(...layout.size_m);
  return (
    <Map2d
      layout={layout}
      markerScale={1.8}
      overlay={
        <ChangeOutline
          view={view}
          diff={diff}
          unit={unit}
          lanes={view === "before" ? lanes : []}
          markers={Object.values(before.markers) as Point[]}
          goneCovers={removedPieces(before, after, actions).covers}
        />
      }
    />
  );
}

function ChangeOutline({
  view,
  diff,
  unit,
  lanes,
  markers,
  goneCovers,
}: {
  view: "before" | "after";
  diff: LayoutDiff;
  unit: number;
  lanes: readonly Lane[];
  /** Where A, B and X stand now: a line ending there gets no dot over the letter. */
  markers: readonly Point[];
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
  return (
    <g data-testid="change-outline" data-view={view} pointerEvents="none">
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
      {diff.moved.map(({ key, from, to }) => {
        const [fx, fy] = from;
        const [tx, ty] = to;
        return (
          <g key={key} data-kind="moved-marker" data-marker={key}>
            {ghost ? (
              <>
                <line
                  x1={fx}
                  y1={fy}
                  x2={tx}
                  y2={ty}
                  strokeWidth={line}
                  strokeDasharray={`${line * 2} ${line * 1.5}`}
                  className={OUTLINE}
                />
                <g data-kind="ghost-marker" opacity={0.4}>
                  <circle cx={fx} cy={fy} r={unit / 33} className="fill-muted-foreground stroke-foreground" strokeWidth={line} />
                  <text x={fx} y={fy} textAnchor="middle" dominantBaseline="central" fontSize={unit / 26} fontWeight={700} className="fill-card">
                    {LABELS[key]}
                  </text>
                </g>
              </>
            ) : null}
            <circle
              data-kind="change-ring"
              cx={ghost ? tx : fx}
              cy={ghost ? ty : fy}
              r={ring}
              strokeWidth={line * 1.5}
              strokeDasharray={ghost ? undefined : `${line * 2} ${line * 1.5}`}
              className={`fill-none ${OUTLINE}`}
            />
          </g>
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
    </g>
  );
}
