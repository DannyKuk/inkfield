"use client";

import type { ReactNode } from "react";
import { CoverShape, MARKERS, MarkerGlyph, WallLine } from "@/components/map-shapes";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import type { KillZones, RuleResult } from "@/lib/api";
import type { Layout } from "@/lib/layout";
import { cn } from "@/lib/utils";
import { killCells, killOpacity, planRuleMarks, ruleNote, ruleText } from "@/lib/map-2d";

/**
 * The layout as an SVG in metres, walls first. Failed rules are small numbered rings; only the picked one
 * draws its line and a short note. Kill zones, when given, sit lightly under the walls.
 */
export function Map2d({
  layout,
  rules,
  killZones,
  selected,
  onSelect,
  overlay,
  underlay,
  markerScale = 1,
  className,
}: {
  layout: Layout;
  /** Rule results for this very layout; leave out while they are unknown or out of date. */
  rules?: readonly RuleResult[];
  /** Bot kills for this very layout; leave out while unknown, out of date or switched off. */
  killZones?: KillZones;
  selected?: number | null;
  onSelect?: (ruleId: number) => void;
  /** SVG drawn last, in metres, such as the outline of a change. */
  overlay?: ReactNode;
  /** SVG drawn above the walls and below the markers, such as a walk. */
  underlay?: ReactNode;
  /** Makes the markers bigger so they stay readable on a small map. */
  markerScale?: number;
  className?: string;
}) {
  const [width, height] = layout.size_m;
  const unit = Math.max(width, height);
  const badgeR = unit / 54;
  const spawnR = (unit / 60) * markerScale;
  const grid = 10;
  const { spawn_a, spawn_b, objective } = layout.markers;
  const marks = planRuleMarks(rules ?? [], badgeR, {
    avoid: [spawn_a, spawn_b, objective],
    avoidRadius: spawnR,
    size: [width, height],
  });
  const kills = killZones ? killCells(killZones, [width, height]) : [];
  const picked = marks.badges.filter(({ rule }) => rule.id === selected);
  const pickedLine = marks.lines.find(({ rule }) => rule.id === selected);
  const noteSize = unit / 26;
  return (
    <TooltipProvider>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        role="group"
        aria-label={`Map, ${width} by ${height} metres, ${layout.walls.length} walls, ${layout.covers.length} covers`}
        className={cn("h-auto w-full border bg-card text-foreground", className)}
        data-testid="map-2d"
      >
        <defs>
          <pattern id="map-grid" width={grid} height={grid} patternUnits="userSpaceOnUse">
            <path d={`M ${grid} 0 H 0 V ${grid}`} className="fill-none stroke-grid-strong" strokeWidth={0.12} />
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
            fillOpacity={killOpacity(share)}
            className="fill-zone"
            pointerEvents="none"
          />
        ))}

        {layout.covers.map((cover, i) => (
          <CoverShape key={`cover-${i}`} cover={cover} />
        ))}

        {layout.walls.map((wall, i) => (
          <WallLine key={`wall-${i}`} wall={wall} />
        ))}

        {pickedLine && (
          <line
            data-kind="rule-line"
            data-rule={pickedLine.rule.id}
            x1={pickedLine.from[0]}
            y1={pickedLine.from[1]}
            x2={pickedLine.to[0]}
            y2={pickedLine.to[1]}
            strokeWidth={0.4}
            strokeDasharray="1.2 0.8"
            className={pickedLine.rule.kind === "must" ? "stroke-destructive" : "stroke-should"}
            pointerEvents="none"
          />
        )}

        {underlay}

        {MARKERS.map((marker) => (
          <MarkerGlyph key={marker.key} marker={marker} at={layout.markers[marker.key]} radius={spawnR} />
        ))}

        {marks.badges.map(({ rule, at: [x, y] }, i) => {
          const must = rule.kind === "must";
          const on = rule.id === selected;
          return (
            <Tooltip key={`${rule.id}-${i}`}>
              <TooltipTrigger
                render={
                  <g
                    tabIndex={0}
                    role="button"
                    aria-label={ruleText(rule)}
                    aria-pressed={on}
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
                  strokeWidth={on ? 0.35 : 0.22}
                  className={
                    must
                      ? on
                        ? "fill-tint-must stroke-destructive"
                        : "fill-card stroke-destructive"
                      : on
                        ? "fill-tint-should stroke-should"
                        : "fill-card stroke-should"
                  }
                  strokeDasharray={must ? undefined : "0.5 0.35"}
                />
                <text
                  x={x}
                  y={y}
                  textAnchor="middle"
                  dominantBaseline="central"
                  fontSize={badgeR * 1.2}
                  fontWeight={600}
                  className="fill-foreground font-mono"
                  pointerEvents="none"
                >
                  {rule.id}
                </text>
              </TooltipTrigger>
              <TooltipContent>{ruleText(rule)}</TooltipContent>
            </Tooltip>
          );
        })}

        {picked.map(({ rule, at: [x, y] }, i) => (
          <circle
            key={`ring-${rule.id}-${i}`}
            data-kind="rule-ring"
            cx={x}
            cy={y}
            r={badgeR * 1.6}
            strokeWidth={0.3}
            className={rule.kind === "must" ? "fill-none stroke-destructive" : "fill-none stroke-should"}
            pointerEvents="none"
          />
        ))}

        {picked.slice(0, 1).map(({ rule, at: [x, y] }) => {
          // The note sits above the mark, kept inside the map.
          const nx = Math.min(Math.max(x, unit / 8), width - unit / 8);
          const ny = y - badgeR * 2.4 < noteSize ? y + badgeR * 2.4 + noteSize * 0.7 : y - badgeR * 2.4;
          return (
            <text
              key={`note-${rule.id}`}
              data-kind="rule-note"
              x={nx}
              y={ny}
              textAnchor="middle"
              fontSize={noteSize}
              strokeWidth={noteSize * 0.22}
              strokeLinejoin="round"
              paintOrder="stroke"
              className={`stroke-card font-medium ${rule.kind === "must" ? "fill-destructive" : "fill-should"}`}
              pointerEvents="none"
            >
              {ruleNote(rule)}
            </text>
          );
        })}

        {overlay}
      </svg>
    </TooltipProvider>
  );
}

/** What the drawing shows, in words, under the map. */
export function MapLegend({ killZones = false, fences = false, rules = false }: { killZones?: boolean; fences?: boolean; rules?: boolean }) {
  return (
    <ul className="flex flex-wrap gap-x-3.5 gap-y-1 text-xs text-muted-foreground" aria-label="Legend">
      <li className="flex items-center gap-1.5">
        <svg width="18" height="8" aria-hidden><line x1="1" y1="4" x2="17" y2="4" strokeWidth="3" strokeLinecap="round" className="stroke-foreground" /></svg>
        Wall
      </li>
      <li className="flex items-center gap-1.5">
        <svg width="14" height="10" aria-hidden><rect x="1" y="1" width="12" height="8" className="fill-foreground stroke-foreground" /></svg>
        Full cover
      </li>
      <li className="flex items-center gap-1.5">
        <svg width="14" height="10" aria-hidden>
          <rect x="1" y="1" width="12" height="8" className="fill-none stroke-foreground" />
          <path d="M1 7 L7 1 M5 9 L13 1 M10 9 L13 6" className="stroke-foreground/70" />
        </svg>
        Low cover
      </li>
      {fences && (
        <li className="flex items-center gap-1.5">
          <svg width="20" height="8" aria-hidden>
            <line x1="1" y1="4" x2="19" y2="4" strokeWidth="1.2" className="stroke-foreground" />
            <rect x="0.5" y="2.5" width="3" height="3" className="fill-foreground" />
            <rect x="8.5" y="2.5" width="3" height="3" className="fill-foreground" />
            <rect x="16.5" y="2.5" width="3" height="3" className="fill-foreground" />
          </svg>
          Fence (low)
        </li>
      )}
      {killZones && (
        <li className="flex items-center gap-1.5">
          <svg width="26" height="10" aria-hidden>
            <rect x="1" y="1" width="8" height="8" fillOpacity={killOpacity(0.05)} className="fill-zone" />
            <rect x="9" y="1" width="8" height="8" fillOpacity={killOpacity(0.35)} className="fill-zone" />
            <rect x="17" y="1" width="8" height="8" fillOpacity={killOpacity(1)} className="fill-zone" />
          </svg>
          Kill zones (darker: more kills)
        </li>
      )}
      {rules && (
        <li className="flex items-center gap-1.5">
          <svg width="22" height="8" aria-hidden><line x1="1" y1="4" x2="21" y2="4" strokeWidth="1.5" strokeDasharray="4 3" className="stroke-should" /></svg>
          Picked rule
        </li>
      )}
    </ul>
  );
}
