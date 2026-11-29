// @vitest-environment node
import { readFileSync } from "node:fs";
import { expect, test } from "vitest";
import type { Layout } from "@/lib/layout";
import { draftFrom, toLayout } from "./draft";
import { findJoint } from "./joint";
import { click, initEditor, moveDrag, press, release } from "./state";

const FIXTURES = new URL("../../../../backend/tests/fixtures/", import.meta.url);
const layout: Layout = JSON.parse(readFileSync(new URL("digital-sketch.layout.json", FIXTURES), "utf8"));
const view = { reach: 1 };

const ends = layout.walls.flatMap((w, wall) => [
  { wall, end: "a" as const, p: w.a },
  { wall, end: "b" as const, p: w.b },
]);
const at = (x: number, y: number) => {
  const e = ends.find((o) => o.p[0] === x && o.p[1] === y);
  if (!e) throw new Error(`no wall end at ${x}, ${y}`);
  return e;
};

test("digital-sketch wall ends at (7.3, 31.3), (7.2, 31.1), (7.2, 31.5) are one joint", () => {
  const d = draftFrom(layout);
  const joint = findJoint(d, at(7.2, 31.5));
  expect(joint.map((e) => d.walls[e.wall][e.end].join()).sort()).toEqual(["7.2,31.1", "7.2,31.5", "7.3,31.3"]);
  for (const start of [at(7.3, 31.3), at(7.2, 31.1)]) expect(findJoint(d, start)).toHaveLength(3);
});

test("dragging one of them moves all three to one point", () => {
  let s = press(initEditor(draftFrom(layout)), [7.2, 31.5], view);
  s = moveDrag(s, [9.1, 31.4], view).state;
  const r = release(s);
  expect(r.refused).toBeNull();
  const moved = r.state.layout.walls.filter((w) => w.a.join() === "9,31.5" || w.b.join() === "9,31.5");
  expect(moved).toHaveLength(3);
});

test("opening the editor and adding a wall leaves every other point exactly as the reader gave it", () => {
  const d = draftFrom(layout);
  expect(toLayout(d)).toEqual(layout);
  const first = click(initEditor(d, "wall"), [60, 5], view).state;
  const r = click(first, [70, 5], view).state;
  expect(r.layout.walls.slice(0, layout.walls.length)).toEqual(layout.walls);
  expect(r.layout.covers).toEqual(layout.covers);
  expect(r.layout.markers).toEqual(layout.markers);
});

test("dragging a marker changes only that marker", () => {
  let s = press(initEditor(draftFrom(layout)), layout.markers.objective, view);
  s = moveDrag(s, [40.2, 20.1], view).state;
  const r = release(s).state.layout;
  expect(r.markers.objective).toEqual([40, 20]);
  expect(r.markers.spawn_a).toBe(layout.markers.spawn_a);
  expect(r.walls).toBe(layout.walls);
  expect(r.covers).toBe(layout.covers);
});
