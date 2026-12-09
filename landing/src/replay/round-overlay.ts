// A bot round as ink on the model, as the app draws it: a puck per bot, sight lines on shots, a cross where one fell.
import { CylinderGeometry, Group, Mesh, MeshBasicMaterial } from "three";
import type { LineMaterial } from "three/addons/lines/LineMaterial.js";
import type { LineSegments2 } from "three/addons/lines/LineSegments2.js";
import { LineSegmentsGeometry } from "three/addons/lines/LineSegmentsGeometry.js";
import type { BotRound, Point } from "./data.ts";
import { disposeModel, fatLines, mixHex, type InkPalette } from "./ink.ts";
import { activeShots, duration, snapshotAt } from "./round.ts";

// Larger than the app's pucks: the panel's model is a fraction of its fullscreen view, a phone's even less.
export const PUCK_RADIUS_M = 1.9;
export const PUCK_HEIGHT_M = 2.6;
const SIGHT_HEIGHT_M = 1.8;
const MARK_HALF_M = 1.5;
const END_RING_M = 3;
const STEPS = 24;
const TRAIL_S = 2;
const TRAIL_STEPS = 8;
const TRAIL_HEIGHT_M = 0.12;

export interface RoundOverlay {
  /** The bots, sight lines and kill marks; add it over the ink model. */
  group: Group;
  /** Moves everything to `t` seconds into the round. */
  update(t: number): void;
}

function ring(radius: number, y: number, at: Point = [0, 0]): number[] {
  const out: number[] = [];
  for (let i = 0; i < STEPS; i++) {
    const [a, b] = [(i / STEPS) * Math.PI * 2, ((i + 1) / STEPS) * Math.PI * 2];
    out.push(at[0] + Math.cos(a) * radius, y, at[1] + Math.sin(a) * radius, at[0] + Math.cos(b) * radius, y, at[1] + Math.sin(b) * radius);
  }
  return out;
}

/** Swaps a line object's segments; an empty one is hidden, as a geometry needs at least one segment. */
function reshape(lines: LineSegments2, positions: number[], colors?: number[]) {
  lines.visible = positions.length > 0;
  if (!lines.visible) return;
  lines.geometry.dispose();
  const geometry = new LineSegmentsGeometry();
  geometry.setPositions(positions);
  if (colors) geometry.setColors(colors);
  lines.geometry = geometry;
}

/** `objective`: where X is, ringed at the end of a round won by holding it. */
export function buildRoundOverlay(round: BotRound, palette: InkPalette, objective: Point): RoundOverlay {
  const group = new Group();
  group.name = "round";
  const colour = { spawn_a: palette.spawn_a, spawn_b: palette.spawn_b };
  const end = duration(round);

  const pucks = round.bots.map((bot) => {
    const puck = new Group();
    const body = new Mesh(new CylinderGeometry(PUCK_RADIUS_M, PUCK_RADIUS_M, PUCK_HEIGHT_M, STEPS), new MeshBasicMaterial({ color: colour[bot.side], toneMapped: false }));
    body.position.y = PUCK_HEIGHT_M / 2;
    puck.add(body, fatLines([...ring(PUCK_RADIUS_M, 0.02), ...ring(PUCK_RADIUS_M, PUCK_HEIGHT_M)], palette.ink));
    puck.name = `bot_${bot.side}`;
    group.add(puck);
    return puck;
  });

  const marks = round.kills.map((kill) => {
    const h = MARK_HALF_M;
    const cross = fatLines([-h, 0, -h, h, 0, h, -h, 0, h, h, 0, -h], palette.zone, 3);
    cross.position.set(kill.pos[0], 0.1, kill.pos[1]);
    cross.name = "kill_mark";
    cross.visible = false;
    group.add(cross);
    return cross;
  });

  // The winners still standing get a ring at the end, and X too when they won by holding it.
  const winners = round.bots.flatMap((bot, i) => (bot.side === round.winner && bot.died === null ? [i] : []));
  const endMark = fatLines([0, 0, 0, 0, 0, 0], colour[round.winner], 3);
  endMark.name = "end_mark";
  endMark.visible = false;
  group.add(endMark);

  const channels = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  // Per side, the colour at each step back in time: the newest nearly solid, the oldest nearly paper.
  const fade = (c: string) => Array.from({ length: TRAIL_STEPS + 1 }, (_, k) => channels(mixHex(palette.paper, c, 0.85 * (1 - k / TRAIL_STEPS))));
  const trailColour = { spawn_a: fade(palette.spawn_a), spawn_b: fade(palette.spawn_b) };

  // One line object per kind for the whole round: a new material every frame would recompile its shader.
  const trail = fatLines([0, 0, 0, 0, 0, 0], "#ffffff", 1.6); // white: the vertex colours are the colour
  (trail.material as LineMaterial).vertexColors = true;
  trail.name = "trail";
  const misses = fatLines([0, 0, 0, 0, 0, 0], mixHex(palette.paper, palette.ink, 0.45), 1.2);
  misses.name = "sight_miss";
  const hits = fatLines([0, 0, 0, 0, 0, 0], palette.zone, 2.4);
  hits.name = "sight_hit";
  for (const lines of [trail, misses, hits]) {
    lines.visible = false;
    group.add(lines);
  }

  let shown = -1;
  return {
    group,
    update(t) {
      if (t === shown) return;
      shown = t;
      const now = snapshotAt(round, t);
      pucks.forEach((puck, i) => {
        puck.visible = now.alive[i];
        puck.position.set(now.positions[i][0], 0, now.positions[i][1]);
      });
      round.kills.forEach((kill, i) => {
        marks[i].visible = now.frame >= kill.frame;
      });

      const [hit, miss]: number[][] = [[], []];
      for (const shot of activeShots(round, t)) {
        const [from, to] = [now.positions[shot.shooter], now.positions[shot.target]];
        (shot.hit ? hit : miss).push(from[0], SIGHT_HEIGHT_M, from[1], to[0], SIGHT_HEIGHT_M, to[1]);
      }
      reshape(hits, hit);
      reshape(misses, miss);

      const samples = Array.from({ length: TRAIL_STEPS + 1 }, (_, j) => snapshotAt(round, Math.max(0, t - (TRAIL_S * j) / TRAIL_STEPS)));
      const [positions, colors]: number[][] = [[], []];
      round.bots.forEach((bot, i) => {
        if (!now.alive[i]) return;
        for (let k = 0; k < TRAIL_STEPS; k++) {
          const [from, to] = [samples[k + 1].positions[i], samples[k].positions[i]];
          if (from[0] === to[0] && from[1] === to[1]) continue;
          positions.push(from[0], TRAIL_HEIGHT_M, from[1], to[0], TRAIL_HEIGHT_M, to[1]);
          colors.push(...trailColour[bot.side][k + 1], ...trailColour[bot.side][k]);
        }
      });
      reshape(trail, positions, colors);

      const ended = t >= end;
      const rings = ended ? winners.flatMap((i) => ring(END_RING_M, 0.1, now.positions[i])) : [];
      if (ended && round.how === "capture") rings.push(...ring(END_RING_M * 2, 0.1, objective));
      reshape(endMark, rings);
    },
  };
}

export const disposeOverlay = (overlay: RoundOverlay): void => disposeModel(overlay.group);
