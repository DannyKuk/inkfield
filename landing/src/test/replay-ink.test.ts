// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { Box3, type Mesh, type Object3D } from "three";
import type { LineMaterial } from "three/addons/lines/LineMaterial.js";
import type { LineSegments2 } from "three/addons/lines/LineSegments2.js";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Layout, Point, Replay } from "../replay/data.ts";
import { buildChange, buildInkModel, FULL_COVER_M, LOW_COVER_M, WALL_HEIGHT_M, WALL_THICKNESS_M, type InkPalette } from "../replay/ink.ts";
import { beatsFor } from "../replay/steps.ts";

const replay = JSON.parse(readFileSync(resolve(import.meta.dirname, "../../public/replay/whiteboard.json"), "utf8")) as Replay;

const PALETTE: InkPalette = {
  paper: "#fbfcfd",
  side: "#d6d8ea",
  ink: "#1a1d3a",
  pencil: "#5f6779",
  change: "#c72c82",
  zone: "#a3329b",
  spawn_a: "#0369a1",
  spawn_b: "#c2410c",
  objective: "#047857",
  onMark: "#ffffff",
  must: "#c2181d",
  should: "#c97006",
};

const named = (model: Object3D, name: string) => {
  const found: Object3D[] = [];
  model.traverse((node) => node.name === name && found.push(node));
  return found;
};
const round = (values: number[]) => values.map((n) => +n.toFixed(3));
const boxOf = (node: Object3D) => {
  const box = new Box3().setFromObject(node);
  return { min: round(box.min.toArray()), max: round(box.max.toArray()) };
};
// Layout (x, y) is (x, z) on the floor.
const floorBox = (points: Point[], height: number) => ({
  min: round([Math.min(...points.map((p) => p[0])), 0, Math.min(...points.map((p) => p[1]))]),
  max: round([Math.max(...points.map((p) => p[0])), height, Math.max(...points.map((p) => p[1]))]),
});
const centroid = (points: Point[]): Point => [
  points.reduce((s, p) => s + p[0], 0) / points.length,
  points.reduce((s, p) => s + p[1], 0) / points.length,
];
/** Each segment's two ends, as the line geometry holds them. */
const positions = (lines: Object3D) => [...((lines as LineSegments2).geometry.attributes.instanceStart as unknown as { data: { array: Float32Array } }).data.array];
const hasPoint = (flat: number[], [x, y, z]: number[]) => {
  for (let i = 0; i < flat.length; i += 3) {
    if (Math.abs(flat[i] - x) < 1e-3 && Math.abs(flat[i + 1] - y) < 1e-3 && Math.abs(flat[i + 2] - z) < 1e-3) return true;
  }
  return false;
};

beforeEach(() => {
  // jsdom has no 2D canvas: the letter badges are left out.
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
});
afterEach(() => vi.restoreAllMocks());

describe("ink model of each saved map", () => {
  it("has all four saved maps", () => {
    expect(Object.keys(replay.maps).sort()).toEqual(["approve_round2_move_x", "approve_round3_add_cover", "as_read", "skip_round3_add_cover"]);
  });

  describe.each(Object.keys(replay.maps))("%s", (name) => {
    const layout: Layout = replay.maps[name];
    let model: Object3D;
    beforeEach(() => {
      model = buildInkModel(layout, PALETTE);
      model.updateMatrixWorld(true);
    });

    it("builds every wall 0.4 m thick and 3.5 m high along its segment, lengthened at both ends", () => {
      const walls = named(model, "wall");
      expect(walls).toHaveLength(layout.walls.length);
      for (const [i, { a, b }] of layout.walls.entries()) {
        const length = Math.hypot(b[0] - a[0], b[1] - a[1]);
        const [ux, uy] = [Math.abs(b[0] - a[0]) / length, Math.abs(b[1] - a[1]) / length];
        const half = WALL_THICKNESS_M / 2;
        const [hx, hz] = [ux * (length / 2 + half) + uy * half, uy * (length / 2 + half) + ux * half];
        const [cx, cz] = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
        expect(boxOf(walls[i])).toEqual({ min: round([cx - hx, 0, cz - hz]), max: round([cx + hx, WALL_HEIGHT_M, cz + hz]) });
      }
    });

    it("stands low and full cover on their outlines at their heights", () => {
      for (const [height, node, metres] of [["low", "low_cover", LOW_COVER_M], ["full", "full_cover", FULL_COVER_M]] as const) {
        const covers = layout.covers.filter((c) => c.height === height);
        const meshes = named(model, node);
        expect(meshes).toHaveLength(covers.length);
        for (const [i, cover] of covers.entries()) expect(boxOf(meshes[i])).toEqual(floorBox(cover.points, metres));
      }
      expect(named(model, "low_cover").length + named(model, "full_cover").length).toBe(layout.covers.length);
    });

    it("puts A, B and X where the layout has them", () => {
      for (const key of ["spawn_a", "spawn_b", "objective"] as const) {
        const [marker, ...more] = model.children.filter((c) => c.name === key);
        expect(more).toHaveLength(0);
        const [x, y] = layout.markers[key];
        expect(round(marker.position.toArray())).toEqual(round([x, 0, y]));
      }
    });
  });
});

describe("change marks on each marked step", () => {
  // Every step that marks a change, by path and step: the maps it compares and what it shows.
  const EXPECTED = [
    { path: "approve", step: "retest-2", before: "as_read", after: "approve_round2_move_x", shows: "x moved" },
    { path: "approve", step: "round-3", before: "approve_round2_move_x", after: "approve_round3_add_cover", shows: "low cover added" },
    { path: "approve", step: "retest-3", before: "approve_round2_move_x", after: "approve_round3_add_cover", shows: "low cover added" },
    { path: "skip", step: "round-3", before: "as_read", after: "skip_round3_add_cover", shows: "low cover added" },
    { path: "skip", step: "retest-3", before: "as_read", after: "skip_round3_add_cover", shows: "low cover added" },
  ] as const;

  it("marks exactly these steps against these maps", () => {
    const marked = (["approve", "skip"] as const).flatMap((path) =>
      beatsFor(replay, path).flatMap((beat) =>
        beat.view.kind === "ink" && beat.view.before ? [{ path, step: beat.id, before: beat.view.before, after: beat.view.map }] : [],
      ),
    );
    expect(marked).toEqual(EXPECTED.map(({ shows: _, ...rest }) => rest));
  });

  it.each(EXPECTED.filter((e) => e.shows === "x moved"))("$path $step: X faded where it stood, a dashed line, a spot where it is", ({ before, after }) => {
    const [from, to] = [replay.maps[before].markers.objective, replay.maps[after].markers.objective];
    expect(from).not.toEqual(to);
    const change = buildChange(replay.maps[before], replay.maps[after], PALETTE);
    const faded = change.children.filter((c) => c.name.endsWith("_before"));
    expect(faded.map((c) => c.name)).toEqual(["objective_before"]);
    expect(round(faded[0].position.toArray())).toEqual(round([from[0], 0, from[1]]));
    const spots = change.children.filter((c) => c.name === "spot");
    expect(spots.map((s) => round([s.position.x, s.position.z]))).toEqual([round(to)]);
    const dashed = change.children.filter((c) => (c as Mesh).material && ((c as Mesh).material as LineMaterial).dashed === true);
    expect(dashed).toHaveLength(1);
    expect(round(positions(dashed[0]))).toEqual(round([from[0], 0.08, from[1], to[0], 0.08, to[1]]));
  });

  it.each(EXPECTED.filter((e) => e.shows === "low cover added"))("$path $step: the one added low cover outlined, with a spot at its centre", ({ before, after }) => {
    const seen = new Set(replay.maps[before].covers.map((c) => JSON.stringify(c)));
    const added = replay.maps[after].covers.filter((c) => !seen.has(JSON.stringify(c)));
    expect(added).toHaveLength(1);
    expect(added[0].height).toBe("low");
    const change = buildChange(replay.maps[before], replay.maps[after], PALETTE);
    expect(change.children.filter((c) => c.name.endsWith("_before"))).toHaveLength(0);
    const spots = change.children.filter((c) => c.name === "spot");
    expect(spots.map((s) => round([s.position.x, s.position.z]))).toEqual([round(centroid(added[0].points))]);
    const solid = change.children.filter((c) => (c as Mesh).material && ((c as Mesh).material as LineMaterial).isLineMaterial && !((c as Mesh).material as LineMaterial).dashed);
    expect(solid).toHaveLength(1);
    const ends = positions(solid[0]);
    for (const [x, y] of added[0].points) {
      expect(hasPoint(ends, [x, 0, y])).toBe(true);
      expect(hasPoint(ends, [x, LOW_COVER_M, y])).toBe(true);
    }
    expect(change.children.some((c) => (c as Mesh).material && ((c as Mesh).material as LineMaterial).dashed === true)).toBe(false);
  });
});
