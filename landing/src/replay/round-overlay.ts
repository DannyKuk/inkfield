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
/** How fast a puck may slide into or out of its spread place, in metres per round second. */
export const SPREAD_SPEED = 3;
const SPREAD_SNAP_S = 0.5;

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

/** Where to draw the live bots: pucks that would overlap are pushed apart, so bots on one spot still count right. */
export function spreadPucks(positions: readonly Point[], alive: readonly boolean[], radius = PUCK_RADIUS_M): Point[] {
  const out = positions.map(([x, y]): Point => [x, y]);
  const live = out.flatMap((_, i) => (alive[i] ? [i] : []));
  const gap = radius * 1.7; // a little overlap keeps each one countable and the group close to where it stands
  for (let pass = 0; pass < 6; pass++) {
    for (const [n, i] of live.entries()) {
      for (const j of live.slice(n + 1)) {
        let [dx, dy] = [out[j][0] - out[i][0], out[j][1] - out[i][1]];
        let d = Math.hypot(dx, dy);
        if (d >= gap) continue;
        // Bots on the very same spot: a fixed direction per pair, so the picture is the same every frame.
        if (d < 1e-6) [dx, dy, d] = [Math.cos(i + j * 2.4), Math.sin(i + j * 2.4), 1];
        const push = (gap - d) / 2 / d;
        out[i] = [out[i][0] - dx * push, out[i][1] - dy * push];
        out[j] = [out[j][0] + dx * push, out[j][1] + dy * push];
      }
    }
  }
  return out;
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
  let offsets: Point[] = round.bots.map(() => [0, 0]);
  return {
    group,
    update(t) {
      if (t === shown) return;
      const dt = Math.abs(t - shown);
      shown = t;
      const snap = snapshotAt(round, t);
      const target = spreadPucks(snap.positions, snap.alive).map(([x, y], i): Point => [x - snap.positions[i][0], y - snap.positions[i][1]]);
      // A puck eases into its spread place, so one bot meeting another doesn't make it jump; a seek or a key moment snaps.
      const most = dt > SPREAD_SNAP_S ? Infinity : SPREAD_SPEED * dt;
      offsets = offsets.map(([ox, oy], i) => {
        const [dx, dy] = [target[i][0] - ox, target[i][1] - oy];
        const d = Math.hypot(dx, dy);
        return d <= most ? target[i] : [ox + (dx * most) / d, oy + (dy * most) / d];
      });
      const now = { ...snap, positions: snap.positions.map(([x, y], i): Point => [x + offsets[i][0], y + offsets[i][1]]) };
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
          const [from, to] = [samples[k + 1].positions[i], samples[k].positions[i]].map(([x, y]) => [x + offsets[i][0], y + offsets[i][1]]);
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
