import { CapsuleGeometry, CircleGeometry, ConeGeometry, Group, Mesh, MeshBasicMaterial, MeshStandardMaterial, type InterleavedBufferAttribute } from "three";
import type { LineSegments2 } from "three/addons/lines/LineSegments2.js";
import { LineSegmentsGeometry } from "three/addons/lines/LineSegmentsGeometry.js";
import type { RoundFrames } from "@/lib/api";
import { fatLines, mixHex, type InkPalette } from "@/lib/ink-model";
import type { RoundOverlay } from "@/lib/round-overlay";
import { activeShots, facingAt, snapshotAt } from "@/lib/round-player";

export const BODY_RADIUS_M = 0.45;
export const BODY_HEIGHT_M = 1.8;
const NOSE_HEIGHT_M = 1.45;
const BASE_RADIUS_M = 1.3;
const SIGHT_HEIGHT_M = 1.3;
const MARK_HALF_M = 0.8;
const FALLEN_OPACITY = 0.35;

function width(lines: LineSegments2, px: number): LineSegments2 {
  (lines.material as unknown as { linewidth: number }).linewidth = px;
  return lines;
}

/** One line object whose segments are replaced each update, so no material is made per frame. */
function sightLines(colour: string, px: number, name: string) {
  const lines = width(fatLines([0, 0, 0, 0, 0, 0], colour, name), px);
  lines.visible = false;
  lines.frustumCulled = false; // the segments move without the bounding sphere following
  let segments = 0;
  return {
    lines,
    set(positions: number[]) {
      lines.visible = positions.length > 0;
      if (!lines.visible) return;
      if (positions.length / 6 !== segments) {
        // A new count needs a new buffer; the same count just moves the ends.
        lines.geometry.dispose();
        const geometry = new LineSegmentsGeometry();
        geometry.setPositions(positions);
        lines.geometry = geometry;
        segments = positions.length / 6;
        return;
      }
      const buffer = (lines.geometry.attributes.instanceStart as InterleavedBufferAttribute).data;
      (buffer.array as Float32Array).set(positions);
      buffer.needsUpdate = true;
    },
  };
}

/** A round as figures in the 3D scene: a capsule per bot facing where it goes or shoots, a line per shot, and a fallen figure over a cross. */
export function buildRoundFigures(round: RoundFrames, palette: InkPalette): RoundOverlay {
  const group = new Group();
  group.name = "round_figures";
  const colour = { spawn_a: palette.spawnA, spawn_b: palette.spawnB };

  const figures = round.bots.map((bot) => {
    const tint = colour[bot.side];
    const yaw = new Group(); // turns to face; `body` lies down when the bot falls
    yaw.name = `figure_${bot.side}`;
    const body = new Group();
    const skin = new MeshStandardMaterial({ color: tint, emissive: tint, emissiveIntensity: 0.3, roughness: 0.6 });
    const capsule = new Mesh(new CapsuleGeometry(BODY_RADIUS_M, BODY_HEIGHT_M - 2 * BODY_RADIUS_M, 6, 16), skin);
    capsule.position.y = BODY_HEIGHT_M / 2;
    capsule.castShadow = true;
    const nose = new Mesh(new ConeGeometry(0.17, 0.5, 12).rotateX(Math.PI / 2), new MeshStandardMaterial({ color: mixHex(tint, "#000000", 0.45) }));
    nose.position.set(0, NOSE_HEIGHT_M, BODY_RADIUS_M + 0.15);
    body.add(capsule, nose);
    // A disc on the floor under each figure, so a figure is easy to find from above.
    const base = new Mesh(new CircleGeometry(BASE_RADIUS_M, 24).rotateX(-Math.PI / 2), new MeshBasicMaterial({ color: tint, transparent: true, opacity: 0.6, depthWrite: false, toneMapped: false }));
    base.position.y = 0.04;
    base.renderOrder = 1;
    yaw.add(body, base);
    group.add(yaw);
    return { yaw, body, base, skin, heading: 0 };
  });

  const marks = round.kills.map((kill) => {
    const [x, y] = kill.pos;
    const h = MARK_HALF_M;
    const cross = width(fatLines([-h, 0, -h, h, 0, h, -h, 0, h, h, 0, -h], palette.zone, "kill_mark"), 3);
    cross.position.set(x, 0.06, y);
    cross.visible = false;
    group.add(cross);
    return cross;
  });

  const hits = sightLines(palette.zone, 3, "sight_hit");
  const misses = sightLines(mixHex(palette.paper, palette.ink, 0.45), 1.4, "sight_miss");
  group.add(hits.lines, misses.lines);

  return {
    group,
    update(t) {
      const now = snapshotAt(round, t);
      figures.forEach((figure, i) => {
        const [x, y] = now.positions[i];
        const alive = now.alive[i];
        const facing = facingAt(round, i, t);
        // The model's z is the plan's y; the nose points along +z before turning.
        if (facing) figure.heading = Math.atan2(facing[0], facing[1]);
        figure.yaw.position.set(x, 0, y);
        figure.yaw.rotation.y = figure.heading;
        figure.body.rotation.x = alive ? 0 : Math.PI / 2;
        figure.body.position.y = alive ? 0 : BODY_RADIUS_M;
        figure.base.visible = alive;
        if (figure.skin.transparent === alive) {
          figure.skin.transparent = !alive;
          figure.skin.needsUpdate = true;
        }
        figure.skin.opacity = alive ? 1 : FALLEN_OPACITY;
      });
      round.kills.forEach((kill, i) => {
        marks[i].visible = now.frame >= kill.frame;
      });
      const [hit, miss]: number[][] = [[], []];
      for (const shot of activeShots(round, t)) {
        const [from, to] = [now.positions[shot.shooter], now.positions[shot.target]];
        (shot.hit ? hit : miss).push(from[0], SIGHT_HEIGHT_M, from[1], to[0], SIGHT_HEIGHT_M, to[1]);
      }
      hits.set(hit);
      misses.set(miss);
    },
  };
}
