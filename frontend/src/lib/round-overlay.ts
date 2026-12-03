import { CylinderGeometry, Group, Mesh, MeshBasicMaterial, type Object3D } from "three";
import type { LineSegments2 } from "three/addons/lines/LineSegments2.js";
import type { RoundFrames } from "@/lib/api";
import { disposeModel, fatLines, mixHex, type InkPalette } from "@/lib/ink-model";
import { activeShots, snapshotAt } from "@/lib/round-player";

const PUCK_RADIUS_M = 1.1;
const PUCK_HEIGHT_M = 1.8;
const SIGHT_HEIGHT_M = 1.5;
const MARK_HALF_M = 0.9;
const STEPS = 24;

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

  const miss = mixHex(palette.paper, palette.ink, 0.45);
  let sight: Object3D[] = [];
  const clearSight = () => {
    for (const line of sight) {
      group.remove(line);
      disposeModel(line);
    }
    sight = [];
  };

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
      if (misses.length) sight.push(width(fatLines(misses, miss, "sight_miss"), 1.2));
      if (hits.length) sight.push(width(fatLines(hits, palette.zone, "sight_hit"), 2.4));
      for (const line of sight) group.add(line);
    },
  };
}
