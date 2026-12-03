import { CylinderGeometry, Group, Mesh, MeshBasicMaterial, type Object3D } from "three";
import type { LineSegments2 } from "three/addons/lines/LineSegments2.js";
import { LineSegmentsGeometry } from "three/addons/lines/LineSegmentsGeometry.js";
import type { RoundFrames } from "@/lib/api";
import { disposeModel, fatLines, mixHex, type InkPalette } from "@/lib/ink-model";
import { activeShots, snapshotAt } from "@/lib/round-player";

const PUCK_RADIUS_M = 1.1;
const PUCK_HEIGHT_M = 1.8;
const SIGHT_HEIGHT_M = 1.5;
const MARK_HALF_M = 0.9;
const STEPS = 24;
const TRAIL_S = 2;
const TRAIL_STEPS = 8;
const TRAIL_PX = 1.6;
const TRAIL_HEIGHT_M = 0.12;

export interface RoundOverlay {
  /** The bots, sight lines and kill marks; add it over the ink model. */
  group: Group;
  /** Moves everything to time `t` seconds into the round. */
  update: (t: number) => void;
}

function ring(y: number): number[] {
  const out: number[] = [];
  for (let i = 0; i < STEPS; i++) {
    const [a, b] = [(i / STEPS) * Math.PI * 2, ((i + 1) / STEPS) * Math.PI * 2];
    out.push(Math.cos(a) * PUCK_RADIUS_M, y, Math.sin(a) * PUCK_RADIUS_M, Math.cos(b) * PUCK_RADIUS_M, y, Math.sin(b) * PUCK_RADIUS_M);
  }
  return out;
}

function width(lines: LineSegments2, px: number): LineSegments2 {
  (lines.material as unknown as { linewidth: number }).linewidth = px;
  return lines;
}

/** A round as ink on the model: a puck per bot in its side's colour, sight lines on shots, a cross where a bot fell. */
export function buildRoundOverlay(round: RoundFrames, palette: InkPalette): RoundOverlay {
  const group = new Group();
  group.name = "round";
  const colour = { spawn_a: palette.spawnA, spawn_b: palette.spawnB };

  const pucks = round.bots.map((bot) => {
    const puck = new Group();
    const body = new Mesh(
      new CylinderGeometry(PUCK_RADIUS_M, PUCK_RADIUS_M, PUCK_HEIGHT_M, STEPS),
      new MeshBasicMaterial({ color: colour[bot.side], toneMapped: false }),
    );
    body.position.y = PUCK_HEIGHT_M / 2;
    puck.add(body, fatLines([...ring(0.02), ...ring(PUCK_HEIGHT_M)], palette.ink, "puck_ink"));
    puck.name = `bot_${bot.side}`;
    group.add(puck);
    return puck;
  });

  const marks = round.kills.map((kill) => {
    const [x, y] = kill.pos;
    const h = MARK_HALF_M;
    const cross = width(fatLines([-h, 0, -h, h, 0, h, -h, 0, h, h, 0, -h], palette.zone, "kill_mark"), 3);
    cross.position.set(x, 0.1, y);
    cross.visible = false;
    group.add(cross);
    return cross;
  });

  const channels = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  // Per side, the colour at each step back in time: the newest is nearly solid, the oldest nearly paper.
  const fade = (colour: string) =>
    Array.from({ length: TRAIL_STEPS + 1 }, (_, k) => channels(mixHex(palette.paper, colour, 0.85 * (1 - k / TRAIL_STEPS))));
  const trailColour = { spawn_a: fade(palette.spawnA), spawn_b: fade(palette.spawnB) };
  const miss = mixHex(palette.paper, palette.ink, 0.45);
  let sight: Object3D[] = []; // rebuilt on every update: sight lines and trails
  const clearSight = () => {
    for (const line of sight) {
      group.remove(line);
      disposeModel(line);
    }
    sight = [];
  };

  // One line object and material for the whole round: a new vertex-colour material every frame would recompile its shader.
  const trail = width(fatLines([0, 0, 0, 0, 0, 0], "#ffffff", "trail"), TRAIL_PX); // white: the vertex colours are the colour
  (trail.material as unknown as { vertexColors: boolean }).vertexColors = true;
  trail.visible = false;
  group.add(trail);

  /** The last TRAIL_S seconds of each live bot, fading into the paper; only the geometry is replaced. */
  function moveTrail(t: number, alive: boolean[]) {
    const samples = Array.from({ length: TRAIL_STEPS + 1 }, (_, j) => snapshotAt(round, Math.max(0, t - (TRAIL_S * j) / TRAIL_STEPS)));
    const [positions, colors]: number[][] = [[], []];
    round.bots.forEach((bot, i) => {
      if (!alive[i]) return;
      for (let k = 0; k < TRAIL_STEPS; k++) {
        const [from, to] = [samples[k + 1].positions[i], samples[k].positions[i]];
        if (from[0] === to[0] && from[1] === to[1]) continue;
        positions.push(from[0], TRAIL_HEIGHT_M, from[1], to[0], TRAIL_HEIGHT_M, to[1]);
        colors.push(...trailColour[bot.side][k + 1], ...trailColour[bot.side][k]);
      }
    });
    trail.visible = positions.length > 0;
    if (!trail.visible) return;
    trail.geometry.dispose();
    const geometry = new LineSegmentsGeometry();
    geometry.setPositions(positions);
    geometry.setColors(colors);
    trail.geometry = geometry;
  }

  return {
    group,
    update(t) {
      const now = snapshotAt(round, t);
      pucks.forEach((puck, i) => {
        puck.visible = now.alive[i];
        puck.position.set(now.positions[i][0], 0, now.positions[i][1]);
      });
      round.kills.forEach((kill, i) => {
        marks[i].visible = now.frame >= kill.frame;
      });
      clearSight();
      const [hits, misses]: number[][] = [[], []];
      for (const shot of activeShots(round, t)) {
        const [from, to] = [now.positions[shot.shooter], now.positions[shot.target]];
        (shot.hit ? hits : misses).push(from[0], SIGHT_HEIGHT_M, from[1], to[0], SIGHT_HEIGHT_M, to[1]);
      }
      moveTrail(t, now.alive);
      if (misses.length) sight.push(width(fatLines(misses, miss, "sight_miss"), 1.2));
      if (hits.length) sight.push(width(fatLines(hits, palette.zone, "sight_hit"), 2.4));
      for (const line of sight) group.add(line);
    },
  };
}
