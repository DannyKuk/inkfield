import type { Group, InterleavedBufferAttribute, Mesh, MeshStandardMaterial, Object3D } from "three";
import type { LineSegments2 } from "three/addons/lines/LineSegments2.js";
import { expect, test } from "vitest";
import { LIGHT_INK } from "./ink-model";
import { buildRoundFigures } from "./round-figures";
import { ROUND } from "./round-player.fixture";

const figures = (group: Group) => group.children.filter((c) => c.name.startsWith("figure_"));
const named = (group: Group, name: string): Object3D[] => group.children.filter((c) => c.name === name);
const body = (figure: Object3D) => figure.children[0];
const skin = (figure: Object3D) => (body(figure).children[0] as Mesh).material as MeshStandardMaterial;

test("a figure per bot in its side's colour, standing at its place (layout y is depth)", () => {
  const { group, update } = buildRoundFigures(ROUND, LIGHT_INK);
  expect(figures(group).map((f) => f.name)).toEqual(["figure_spawn_a", "figure_spawn_a", "figure_spawn_b", "figure_spawn_b"]);
  update(0.5);
  expect(figures(group)[0].position.toArray()).toEqual([1, 0, 0]);
  expect(figures(group)[1].position.toArray()).toEqual([0, 0, 10]);
  expect(`#${skin(figures(group)[0]).color.getHexString()}`).toBe(LIGHT_INK.spawnA);
  expect(`#${skin(figures(group)[2]).color.getHexString()}`).toBe(LIGHT_INK.spawnB);
});

test("a figure turns to face where it goes", () => {
  const { group, update } = buildRoundFigures(ROUND, LIGHT_INK);
  update(0.5);
  // A1 walks along +x: its nose (+z before turning) turns a quarter to +x.
  expect(figures(group)[0].rotation.y).toBeCloseTo(Math.PI / 2);
  // B1 walks along -x.
  expect(figures(group)[2].rotation.y).toBeCloseTo(-Math.PI / 2);
});

test("a fallen bot lies down, faded, over a cross where it fell", () => {
  const { group, update } = buildRoundFigures(ROUND, LIGHT_INK);
  const crosses = named(group, "kill_mark");
  update(2.9);
  expect(figures(group).every((f) => body(f).rotation.x === 0)).toBe(true);
  expect(crosses.map((c) => c.visible)).toEqual([false, false, false]);
  update(3);
  expect(figures(group).map((f) => body(f).rotation.x)).toEqual([0, 0, Math.PI / 2, 0]);
  expect(skin(figures(group)[2]).opacity).toBeLessThan(1);
  expect(skin(figures(group)[0]).opacity).toBe(1);
  expect(crosses.map((c) => c.visible)).toEqual([true, false, false]);
  expect(crosses[0].position.x).toBe(16);
  expect(crosses[0].position.z).toBe(0);
  // Back on the timeline it stands again.
  update(1);
  expect(body(figures(group)[2]).rotation.x).toBe(0);
  expect(skin(figures(group)[2]).opacity).toBe(1);
});

test("a shot shows as a line between the bots for a moment, a hit apart from a miss", () => {
  const { group, update } = buildRoundFigures(ROUND, LIGHT_INK);
  const [hit, miss] = [named(group, "sight_hit")[0], named(group, "sight_miss")[0]];
  update(1);
  expect([hit.visible, miss.visible]).toEqual([false, false]);
  update(2.1);
  expect([hit.visible, miss.visible]).toEqual([false, true]);
  update(3.1);
  expect([hit.visible, miss.visible]).toEqual([true, true]);
  // The same two line objects all round: no new ones per frame.
  expect(named(group, "sight_hit")).toHaveLength(1);
  expect(named(group, "sight_miss")).toHaveLength(1);
});

test("a shot's line keeps its geometry while the number of shots holds, and follows the bots", () => {
  const { group, update } = buildRoundFigures(ROUND, LIGHT_INK);
  const miss = named(group, "sight_miss")[0] as LineSegments2;
  const ends = (line: LineSegments2) => Array.from((line.geometry.attributes.instanceStart as InterleavedBufferAttribute).data.array as Float32Array);
  update(2.1);
  const geometry = miss.geometry;
  update(2.3);
  expect(miss.geometry).toBe(geometry);
  const fresh = buildRoundFigures(ROUND, LIGHT_INK);
  fresh.update(2.3);
  expect(ends(miss)).toEqual(ends(named(fresh.group, "sight_miss")[0] as LineSegments2));
});
