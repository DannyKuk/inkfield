import type { Group, Mesh, Object3D } from "three";
import { expect, test } from "vitest";
import { LIGHT_INK } from "./ink-model";
import { buildRoundOverlay } from "./round-overlay";
import { ROUND } from "./round-player.fixture";

const named = (group: Group, name: string): Object3D[] => group.children.filter((c) => c.name === name);
const pucks = (group: Group) => group.children.filter((c) => c.name.startsWith("bot_"));

test("a puck per bot, each at its place on the floor (layout y is depth)", () => {
  const { group, update } = buildRoundOverlay(ROUND, LIGHT_INK);
  expect(pucks(group)).toHaveLength(4);
  update(0.5);
  expect(pucks(group)[0].position.toArray()).toEqual([1, 0, 0]);
  expect(pucks(group)[1].position.toArray()).toEqual([0, 0, 10]);
  expect(pucks(group).map((p) => p.name)).toEqual(["bot_spawn_a", "bot_spawn_a", "bot_spawn_b", "bot_spawn_b"]);
});

test("a bot that fell has no puck, and a cross shows where it fell", () => {
  const { group, update } = buildRoundOverlay(ROUND, LIGHT_INK);
  const crosses = named(group, "kill_mark");
  update(2.9);
  expect(pucks(group).every((p) => p.visible)).toBe(true);
  expect(crosses.map((c) => c.visible)).toEqual([false, false, false]);
  update(3);
  expect(pucks(group).map((p) => p.visible)).toEqual([true, true, false, true]);
  expect(crosses.map((c) => c.visible)).toEqual([true, false, false]);
  expect(crosses[0].position.toArray()).toEqual([16, 0.1, 0]);
  update(4);
  expect(crosses.map((c) => c.visible)).toEqual([true, true, true]);
});

test("sight lines are there for a shot's moment, hits apart from misses, then go", () => {
  const { group, update } = buildRoundOverlay(ROUND, LIGHT_INK);
  update(1);
  expect(named(group, "sight_miss")).toHaveLength(0);
  update(2);
  expect(named(group, "sight_miss")).toHaveLength(1);
  expect(named(group, "sight_hit")).toHaveLength(0);
  update(3);
  expect(named(group, "sight_miss")).toHaveLength(1);
  expect(named(group, "sight_hit")).toHaveLength(1);
  update(3.6);
  expect(named(group, "sight_miss")).toHaveLength(0);
  expect(named(group, "sight_hit")).toHaveLength(0);
});

test("a bot that moves leaves a trail, drawn by one line and material that are kept", () => {
  const { group, update } = buildRoundOverlay(ROUND, LIGHT_INK);
  const [trail] = named(group, "trail") as Mesh[];
  const material = trail.material;
  update(0);
  expect(trail.visible).toBe(false);
  update(2);
  expect(trail.visible).toBe(true); // A1 and B1 walked; one line holds them all
  const before = group.children.length;
  for (const t of [2.1, 2.2, 2.3, 4]) update(t);
  expect(named(group, "trail")).toEqual([trail]);
  expect(trail.material).toBe(material); // a new material would recompile its shader every frame
  expect(group.children.length).toBeLessThanOrEqual(before);
});
