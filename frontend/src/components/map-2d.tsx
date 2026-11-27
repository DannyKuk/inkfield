"use client";

import type { ReactNode } from "react";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import type { KillZones, Point, RuleResult } from "@/lib/api";
import type { Layout } from "@/lib/layout";
import { killCells, planRuleMarks, ruleText } from "@/lib/map-2d";

const WALL_M = 0.4;
const pointsAttr = (points: readonly Point[]) => points.map(([x, y]) => `${x},${y}`).join(" ");

const MARKERS = [
  { key: "spawn_a", label: "A", name: "Spawn A", fill: "fill-sky-600 dark:fill-sky-500" },
  { key: "spawn_b", label: "B", name: "Spawn B", fill: "fill-orange-600 dark:fill-orange-500" },
  { key: "objective", label: "X", name: "Objective X", fill: "fill-emerald-600 dark:fill-emerald-500" },
] as const;

/** The layout as an SVG in metres; failed rules and kill zones, when given, are drawn where they happened. */
export function Map2d({
  layout,
  rules,
  killZones,
  selected,
  onSelect,
  overlay,
  markerScale = 1,
}: {
  layout: Layout;
  /** Rule results for this very layout; leave out while they are unknown or out of date. */
  rules?: readonly RuleResult[];
  /** Bot kills for this very layout; leave out while unknown or out of date. */
  killZones?: KillZones;
  selected?: number | null;
  onSelect?: (ruleId: number) => void;
  /** SVG drawn last, in metres, such as the outline of a change. */
  overlay?: ReactNode;
  /** Makes the markers bigger so they stay readable on a small map. */
  markerScale?: number;
}) {
  const [width, height] = layout.size_m;
  const unit = Math.max(width, height);
  const badgeR = unit / 45;
  const spawnR = (unit / 60) * markerScale;
  const grid = 10;
  const { spawn_a, spawn_b, objective } = layout.markers;
  const marks = planRuleMarks(rules ?? [], badgeR, {
    avoid: [spawn_a, spawn_b, objective],
    avoidRadius: spawnR,
    size: [width, height],
  });
  const kills = killZones ? killCells(killZones, [width, height]) : [];
  return (
    <TooltipProvider>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        role="group"
        aria-label={`Map, ${width} by ${height} metres, ${layout.walls.length} walls, ${layout.covers.length} covers`}
        className="h-auto w-full rounded-lg border bg-muted/40 text-foreground"
        data-testid="map-2d"
      >
        <defs>
          <pattern id="map-grid" width={grid} height={grid} patternUnits="userSpaceOnUse">
            <path d={`M ${grid} 0 H 0 V ${grid}`} className="fill-none stroke-border" strokeWidth={0.1} />
          </pattern>
        </defs>
        <rect width={width} height={height} fill="url(#map-grid)" />

        {kills.map(({ x, y, w, h, count, share }) => (
          <rect
            key={`kill-${x}-${y}`}
            data-kind="kill-zone"
            data-kills={count}
            x={x}
            y={y}
            width={w}
            height={h}
            fillOpacity={0.2 + 0.6 * Math.sqrt(share)}
            className="fill-purple-600 dark:fill-purple-400"
            pointerEvents="none"
          />
        ))}

        {layout.covers.map((cover, i) => (
          <polygon
            key={`cover-${i}`}
            data-kind={`cover-${cover.height}`}
            points={pointsAttr(cover.points)}
            strokeWidth={0.2}
            strokeLinejoin="round"
            className={
              cover.height === "full"
                ? "fill-foreground/45 stroke-foreground"
                : "fill-foreground/10 stroke-foreground/70"
            }
            strokeDasharray={cover.height === "full" ? undefined : "0.6 0.4"}
          />
        ))}

        {layout.walls.map((wall, i) => (
          <line
            key={`wall-${i}`}
            data-kind="wall"
            x1={wall.a[0]}
            y1={wall.a[1]}
            x2={wall.b[0]}
            y2={wall.b[1]}
            strokeWidth={WALL_M}
            strokeLinecap="round"
            className="stroke-foreground"
          />
        ))}

        {marks.lines.map(({ rule, from, to }) => (
          <line
            key={`line-${rule.id}`}
            data-kind="rule-line"
            data-rule={rule.id}
            x1={from[0]}
            y1={from[1]}
            x2={to[0]}
            y2={to[1]}
            strokeWidth={rule.id === selected ? 0.5 : 0.25}
            strokeDasharray="1 0.8"
            className={rule.kind === "must" ? "stroke-destructive" : "stroke-amber-500"}
            pointerEvents="none"
          />
        ))}

        {MARKERS.map(({ key, label, name, fill }) => {
          const [x, y] = layout.markers[key];
          return (
            <g key={key} data-kind={key} role="img" aria-label={name}>
              {key === "objective" ? (
                <rect
                  x={x - spawnR}
                  y={y - spawnR}
                  width={spawnR * 2}
                  height={spawnR * 2}
                  rx={spawnR * 0.25}
                  className={`${fill} stroke-background`}
                  strokeWidth={0.2}
                />
              ) : (
                <circle cx={x} cy={y} r={spawnR} className={`${fill} stroke-background`} strokeWidth={0.2} />
              )}
              <text
                x={x}
                y={y}
                textAnchor="middle"
                dominantBaseline="central"
                fontSize={spawnR * 1.3}
                fontWeight={700}
                className="fill-white"
                pointerEvents="none"
              >
                {label}
              </text>
            </g>
          );
        })}

        {marks.badges.map(({ rule, at: [x, y] }, i) => {
          const must = rule.kind === "must";
          return (
            <Tooltip key={`${rule.id}-${i}`}>
              <TooltipTrigger
                render={
                  <g
                    tabIndex={0}
                    role="button"
                    aria-label={ruleText(rule)}
                    data-kind="rule-marker"
                    data-rule={rule.id}
                    data-must={must}
                    className="cursor-pointer outline-none [&:focus-visible>circle:first-child]:stroke-ring"
                    onClick={() => onSelect?.(rule.id)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" || event.key === " ") {
                        event.preventDefault();
                        onSelect?.(rule.id);
                      }
                    }}
                  />
                }
              >
                <circle
                  cx={x}
                  cy={y}
                  r={badgeR}
                  strokeWidth={0.3}
                  className={
                    must
                      ? "fill-destructive stroke-background"
                      : "fill-background stroke-amber-500"
                  }
                  strokeDasharray={must ? undefined : "0.5 0.35"}
                />
                <text
                  x={x}
                  y={y}
                  textAnchor="middle"
                  dominantBaseline="central"
                  fontSize={badgeR * 1.15}
                  fontWeight={700}
                  className={must ? "fill-white" : "fill-foreground"}
                  pointerEvents="none"
                >
                  {rule.id}
                </text>
              </TooltipTrigger>
              <TooltipContent>{ruleText(rule)}</TooltipContent>
            </Tooltip>
          );
        })}

        {marks.badges
          .filter(({ rule }) => rule.id === selected)
          .map(({ rule, at: [x, y] }, i) => (
            <circle
              key={`ring-${rule.id}-${i}`}
              data-kind="rule-ring"
              cx={x}
              cy={y}
              r={badgeR * 1.35}
              strokeWidth={0.5}
              className="fill-none stroke-foreground"
              pointerEvents="none"
            />
          ))}

        {overlay}
      </svg>
    </TooltipProvider>
  );
}

/** What the drawing shows, in words, under the map. */
export function MapLegend({ killZones = false }: { killZones?: boolean }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground" aria-label="Legend">
      <li className="flex items-center gap-1.5">
        <svg width="18" height="8" aria-hidden><line x1="1" y1="4" x2="17" y2="4" strokeWidth="3" strokeLinecap="round" className="stroke-foreground" /></svg>
        Wall
      </li>
      <li className="flex items-center gap-1.5">
        <svg width="14" height="10" aria-hidden><rect x="1" y="1" width="12" height="8" strokeDasharray="3 2" className="fill-foreground/10 stroke-foreground/70" /></svg>
        Low cover
      </li>
      <li className="flex items-center gap-1.5">
        <svg width="14" height="10" aria-hidden><rect x="1" y="1" width="12" height="8" className="fill-foreground/45 stroke-foreground" /></svg>
        Full cover
      </li>
      {killZones && (
        <li className="flex items-center gap-1.5">
          <svg width="26" height="10" aria-hidden>
            <rect x="1" y="1" width="8" height="8" fillOpacity="0.2" className="fill-purple-600 dark:fill-purple-400" />
            <rect x="9" y="1" width="8" height="8" fillOpacity="0.45" className="fill-purple-600 dark:fill-purple-400" />
            <rect x="17" y="1" width="8" height="8" fillOpacity="0.7" className="fill-purple-600 dark:fill-purple-400" />
          </svg>
          Kill zones (darker: more kills)
        </li>
      )}
      <li>A, B spawns; X objective</li>
      <li className="flex items-center gap-1.5">
        <svg width="14" height="14" aria-hidden><circle cx="7" cy="7" r="6" className="fill-destructive" /></svg>
        Must rule failed
      </li>
      <li className="flex items-center gap-1.5">
        <svg width="14" height="14" aria-hidden><circle cx="7" cy="7" r="5.5" strokeDasharray="2.5 2" strokeWidth="1.5" className="fill-background stroke-amber-500" /></svg>
        Suggestion not met
      </li>
    </ul>
  );
}
