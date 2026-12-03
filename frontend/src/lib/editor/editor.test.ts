import { describe, expect, test } from "vitest";
import { blankDraft, missingMarkers, toLayout } from "./draft";
import { findJoint } from "./joint";
import { fencePoints } from "./fence";
import { pickItem } from "./pick";
import { snapPoint } from "./snap";
import { canRedo, click, deleteSelected, endShape, escape, initEditor, moveDrag, press, redo, release, setHeight, setTool, shown, undo } from "./state";
import type { Edit, EditorState } from "./state";
import { reachFor } from "./types";
import type { Draft, Height, Point, Tool } from "./types";

const view = { reach: reachFor(10) }; // an 80 m map in an 800 px panel
const zoomed = { reach: reachFor(20) }; // 200% zoom

const map = (patch: Partial<Draft> = {}): Draft => ({ ...blankDraft(), ...patch });
const wall = (a: Point, b: Point) => ({ a, b });
const square = (x0: number, y0: number, x1: number, y1: number): Draft["covers"][number] => ({
  points: [[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
  height: "full",
});

/** "low" and "full" stand for the Cover tool with that height. */
type ToolOrHeight = Tool | Height;
const pick = (s: EditorState, tool: ToolOrHeight): EditorState =>
  tool === "low" || tool === "full" ? setHeight(setTool(s, "cover"), tool) : setTool(s, tool);
const ed = (d: Draft, tool: ToolOrHeight) => pick(initEditor(d), tool);

/** Clicks the points in turn; returns the last edit and every refusal on the way. */
function clicks(s: EditorState, pts: Point[], v = view): { edit: Edit; refusals: (string | null)[] } {
  let edit: Edit = { state: s, refused: null };
  const refusals: (string | null)[] = [];
  for (const p of pts) {
    edit = click(edit.state, p, v);
    refusals.push(edit.refused);
  }
  return { edit, refusals };
}

const dragMoves = (s: EditorState, from: Point, moves: Point[], v = view): Edit => {
  let last: Edit = { state: press(s, from, v), refused: null };
  for (const m of moves) last = moveDrag(last.state, m, v);
  return last;
};

/** Selects what is under the point and lets go. */
const select = (s: EditorState, at: Point): EditorState => release(press(s, at, view)).state;

/** Press, moves, release with the Select tool. */
const drag = (s: EditorState, from: Point, moves: Point[], v = view): Edit => release(dragMoves(s, from, moves, v).state);

describe("Numbers", () => {
  test("grid is 0.5 m and halves round up (12.25 gives 12.5)", () => {
    expect(snapPoint(map(), [12.25, 12.2], view)).toEqual([12.5, 12]);
    expect(snapPoint(map(), [12.24, 12.75], view)).toEqual([12, 13]);
  });

  test("a negative half step rounds up like a positive one (-0.25 gives 0, -0.75 gives -0.5)", () => {
    const d = map({ covers: [square(20, 20, 30, 30)] });
    expect(drag(ed(d, "select"), [25, 25], [[24.75, 24.25]]).state.layout.covers[0].points[0]).toEqual([20, 19.5]);
    expect(drag(ed(d, "select"), [25, 25], [[24.25, 25]]).state.layout.covers[0].points[0]).toEqual([19.5, 20]);
  });

  test("reach is 10 screen pixels: 1 m at 10 px per metre, 0.5 m at 200% zoom", () => {
    expect(view.reach).toBe(1);
    expect(zoomed.reach).toBe(0.5);
    const d = map({ walls: [wall([12, 14], [30, 40])] });
    expect(snapPoint(d, [12.7, 14], view)).toEqual([12, 14]);
    expect(snapPoint(d, [12.7, 14], zoomed)).toEqual([12.5, 14]);
  });

  test("a wall end exactly at reach counts, and slack lets 1.009 m in", () => {
    const d = map({ walls: [wall([12.3, 14.2], [30, 40])] });
    expect(snapPoint(d, [13.3, 14.2], view)).toEqual([12.3, 14.2]);
    expect(snapPoint(d, [13.309, 14.2], view)).toEqual([12.3, 14.2]);
    expect(snapPoint(d, [13.32, 14.2], view)).toEqual([13.5, 14]);
  });

  test("joint: ends under 0.4 m apart, the limit out, 0.395 m out by slack", () => {
    const at = (gap: number) => map({ walls: [wall([10, 10], [10, 30]), wall([10 + gap, 10], [30, 30])] });
    expect(findJoint(at(0.39), { wall: 0, end: "a" })).toHaveLength(1);
    expect(findJoint(at(0.395), { wall: 0, end: "a" })).toHaveLength(1);
    expect(findJoint(at(0.4), { wall: 0, end: "a" })).toHaveLength(1);
    expect(findJoint(at(0.38), { wall: 0, end: "a" })).toHaveLength(2);
  });

  test("inside a wall: 0.2 m from the centre line counts, even with float noise (10.5 - 10.3)", () => {
    const d = map({ walls: [wall([10, 10.3], [20, 10.3])] });
    const r = click(ed(d, "A"), [15, 10.5], view);
    expect(r.refused).toBe("A can't stand inside a wall.");
  });

  test("map edge has no slack: 0 <= x <= width exactly", () => {
    const d = map({ size_m: [80, 53.333333333333336] });
    expect(click(ed(d, "wall"), [40, 53.34], view).refused).toMatch(/outside the map/);
    expect(click(ed(d, "wall"), [40, 53.3333], view).refused).toBeNull();
  });
});

describe("Snapping", () => {
  const withEnd = map({ walls: [wall([12.3, 14.7], [12.3, 30])] });

  test("click near a wall end lands on it: the wall end wins over the grid", () => {
    expect(snapPoint(withEnd, [12.4, 14.6], view)).toEqual([12.3, 14.7]);
  });

  test("nearest wall end 1.7 m away: lands on the grid", () => {
    expect(snapPoint(withEnd, [14, 14.7], view)).toEqual([14, 14.5]);
  });

  test("two wall ends within reach: the nearest wins", () => {
    const d = map({ walls: [wall([12, 14], [12, 40]), wall([12.6, 14], [40, 40])] });
    expect(snapPoint(d, [12.4, 14], view)).toEqual([12.6, 14]);
    expect(snapPoint(d, [12.2, 14], view)).toEqual([12, 14]);
  });

  test("a grid point 1.0 m from a wall end can't be picked; zoom in and it can", () => {
    const d = map({ walls: [wall([12, 14], [30, 40])] });
    expect(snapPoint(d, [13, 14], view)).toEqual([12, 14]);
    expect(snapPoint(d, [13, 14], zoomed)).toEqual([13, 14]);
  });

  test("a cover corner snaps to the grid and to wall ends, like a wall end", () => {
    const s = ed(withEnd, "low");
    const { edit } = clicks(s, [[12.4, 14.6], [20.3, 14.6]]);
    expect(edit.state.cover).toEqual([[12.3, 14.7], [20.5, 14.5]]);
  });

  test("A, B and X snap to the grid only", () => {
    const r = click(ed(withEnd, "A"), [12.6, 14.4], view);
    expect(r.refused).toBeNull();
    expect(r.state.layout.markers.spawn_a).toEqual([12.5, 14.5]);
  });

  test("cover corners and markers near the cursor attract nothing", () => {
    const d = map({ covers: [square(20, 20, 24, 24)], markers: { spawn_a: [40.3, 30.3] } });
    expect(snapPoint(d, [20.3, 20.3], view)).toEqual([20.5, 20.5]);
    expect(snapPoint(d, [40.4, 30.4], view)).toEqual([40.5, 30.5]);
  });

  test("the first corner of the cover being drawn closes it, and wins over a wall end", () => {
    const d = map({ walls: [wall([11.5, 10], [11.5, 40])] });
    const { edit } = clicks(ed(d, "low"), [[10, 10], [20, 10], [20, 20], [10.8, 10]]);
    expect(edit.refused).toBeNull();
    expect(edit.state.layout.covers).toHaveLength(1);
    expect(edit.state.layout.covers[0].points[0]).toEqual([10, 10]);
  });

  test("dragging a wall end never snaps to the same wall's other end", () => {
    const d = map({ walls: [wall([10, 10], [14.2, 10.1])] });
    const r = drag(ed(d, "select"), [10, 10], [[14.2, 10.1]]);
    expect(r.refused).toBeNull();
    expect(r.state.layout.walls[0].a).toEqual([14, 10]);
  });

  test("dragging a wall end never snaps to the ends being dragged", () => {
    const d = map({ walls: [wall([10, 10], [14, 10]), wall([10.2, 10.1], [10, 30])] });
    const r = drag(ed(d, "select"), [10, 10], [[10.3, 10.1]]);
    expect(r.state.layout.walls[0].a).toEqual([10.5, 10]);
    expect(r.state.layout.walls[1].a).toEqual([10.5, 10]);
  });

  test("equal distances go to the item drawn last, in snapping and in picking", () => {
    const d = map({ walls: [wall([12, 14], [12, 40]), wall([13, 14], [40, 40])] });
    expect(snapPoint(d, [12.5, 14], view)).toEqual([13, 14]);
    expect(press(ed(d, "select"), [12.5, 14], view).selection).toEqual({ kind: "wallEnd", wall: 1, end: "a" });
  });

  test("Select picks a cover from inside only, not from just outside its edge", () => {
    const d = map({ covers: [square(20, 20, 30, 30)] });
    expect(press(ed(d, "select"), [30.3, 25], view).selection).toBeNull();
    expect(press(ed(d, "select"), [29.7, 25], view).selection).toEqual({ kind: "cover", cover: 0 });
  });

  test("a wall dragged by its line is refused when a joined end of another wall would leave the map", () => {
    const d = map({ walls: [wall([10, 0.5], [20, 0.5]), wall([10.1, 0.2], [10.1, 20])] });
    const r = drag(ed(d, "select"), [15, 0.5], [[15, 0.1]]);
    expect(r.refused).toBe("That's outside the map (80 × 60 m).");
    expect(r.state.layout).toBe(d);
  });

  test("a click that snaps onto a wall end lying off the map is refused", () => {
    const d = map({ walls: [wall([80.5, 10], [70, 10])] });
    expect(click(ed(d, "wall"), [79.9, 10], view).refused).toBe("That's outside the map (80 × 60 m).");
  });

  test("a cover that already has a problem can still be dragged by a corner that adds none", () => {
    const d = map({ covers: [{ points: [[10, 10], [20, 10], [10, 20], [20, 20]], height: "low" }] });
    const r = drag(ed(d, "select"), [10, 10], [[11, 10]]);
    expect(r.refused).toBeNull();
    expect(r.state.layout.covers[0].points[0]).toEqual([11, 10]);
  });

  test("moving a whole cover snaps the move in 0.5 m steps and keeps the shape", () => {
    const d = map({ covers: [{ points: [[20.3, 15.1], [24.3, 15.1], [24.3, 19.1]], height: "low" }] });
    const r = drag(ed(d, "select"), [22, 16], [[24.2, 15.9]]);
    expect(r.refused).toBeNull();
    expect(r.state.layout.covers[0].points[0]).toEqual([22.3, 15.1]);
    expect(r.state.layout.covers[0].points[1]).toEqual([26.3, 15.1]);
  });

  test("cursor inside, snapped point past the edge: clamped to the edge", () => {
    const d = map({ size_m: [80, 53.333333333333336] });
    const r = click(ed(d, "wall"), [40, 53.3], view);
    expect(r.state.chain).toEqual([[40, 53.333333333333336]]);
    expect(r.state.chain?.[0][1]).toBeLessThanOrEqual(53.333333333333336);
    const m = click(ed(d, "A"), [40, 53.3], view);
    expect(m.state.layout.markers.spawn_a).toEqual([40, 53.333333333333336]);
  });

  test("cursor outside the map: refused", () => {
    expect(click(ed(map(), "wall"), [80.4, 10], view).refused).toBe("That's outside the map (80 × 60 m).");
  });

  test("a whole-shape move whose step pushes a point past the edge is cut to land on it", () => {
    const d = map({ size_m: [80, 53.333333333333336], covers: [{ points: [[20, 50], [24, 50], [24, 52.9]], height: "low" }] });
    const r = drag(ed(d, "select"), [23, 51], [[23, 51.4]]);
    expect(r.refused).toBeNull();
    expect(r.state.layout.covers[0].points[2][1]).toBe(53.333333333333336);
    expect(r.state.layout.covers[0].points[0][1]).toBeLessThan(53.333333333333336);
  });

  test("a whole wall or cover dragged with the cursor off the map is refused", () => {
    const d = map({ walls: [wall([10, 59.5], [20, 59.5])], covers: [square(30, 50, 40, 59.5)] });
    const w = drag(ed(d, "select"), [15, 59.9], [[15, 60.3]]);
    expect(w.refused).toBe("That's outside the map (80 × 60 m).");
    expect(w.state.layout).toBe(d);
    const c = drag(ed(d, "select"), [35, 55], [[35, 60.3]]);
    expect(c.refused).toBe("That's outside the map (80 × 60 m).");
  });

  test("a whole-shape move that leaves the map unsnapped is refused", () => {
    const d = map({ covers: [{ points: [[20, 50], [24, 50], [24, 59.8]], height: "low" }] });
    const r = drag(ed(d, "select"), [23, 51], [[23, 51.4]]);
    expect(r.refused).toBe("That's outside the map (80 × 60 m).");
    expect(r.state.layout).toBe(d);
  });

  test("a point at (79.9, 10) is inside and snaps onto the edge", () => {
    const r = click(ed(map(), "wall"), [79.9, 10], view);
    expect(r.refused).toBeNull();
    expect(r.state.chain).toEqual([[80, 10]]);
  });
});

describe("Wall chains", () => {
  test("first click starts a chain and adds nothing", () => {
    const r = click(ed(map(), "wall"), [10, 10], view);
    expect(r.state.chain).toEqual([[10, 10]]);
    expect(r.state.layout.walls).toEqual([]);
    expect(r.state.past).toHaveLength(0);
  });

  test("each next click adds a wall from the last point, and the chain goes on", () => {
    const { edit } = clicks(ed(map(), "wall"), [[10, 10], [20, 10], [20, 20]]);
    expect(edit.state.layout.walls).toEqual([wall([10, 10], [20, 10]), wall([20, 10], [20, 20])]);
    expect(edit.state.chain).toEqual([[10, 10], [20, 10], [20, 20]]);
  });

  test("a click on the first point after 2 or more walls closes the room and ends the chain", () => {
    const { edit } = clicks(ed(map(), "wall"), [[10, 10], [20, 10], [20, 20], [10, 10]]);
    expect(edit.state.layout.walls).toHaveLength(3);
    expect(edit.state.layout.walls[2]).toEqual(wall([20, 20], [10, 10]));
    expect(edit.state.chain).toBeNull();
  });

  test("a click on the first point after 1 wall folds back: refused, the chain goes on", () => {
    const { edit } = clicks(ed(map(), "wall"), [[10, 10], [20, 10], [10, 10]]);
    expect(edit.refused).toBe("That wall would lie on top of the last one.");
    expect(edit.state.layout.walls).toHaveLength(1);
    expect(edit.state.chain).toEqual([[10, 10], [20, 10]]);
  });

  test("a click on the previous point folds back along the last wall", () => {
    const { edit } = clicks(ed(map(), "wall"), [[10, 10], [20, 10], [20, 20], [20, 10]]);
    expect(edit.refused).toBe("That wall would lie on top of the last one.");
    expect(edit.state.layout.walls).toHaveLength(2);
  });

  test("a click on another wall end adds the wall joined to that end, and the chain goes on", () => {
    const d = map({ walls: [wall([30, 30], [40, 30])] });
    const { edit } = clicks(ed(d, "wall"), [[10, 10], [30.3, 30.2]]);
    expect(edit.state.layout.walls[1]).toEqual(wall([10, 10], [30, 30]));
    expect(edit.state.chain).toEqual([[10, 10], [30, 30]]);
  });

  test("a click on the last point again (a double-click) ends the chain without adding a wall", () => {
    const { edit } = clicks(ed(map(), "wall"), [[10, 10], [20, 10], [20, 10]]);
    expect(edit.refused).toBeNull();
    expect(edit.state.chain).toBeNull();
    expect(edit.state.layout.walls).toHaveLength(1);
    expect(edit.state.past).toHaveLength(1);
  });

  test("a double-click right after the first click ends the chain", () => {
    const { edit } = clicks(ed(map(), "wall"), [[10, 10], [10.1, 10.1]]);
    expect(edit.state.chain).toBeNull();
    expect(edit.state.layout.walls).toHaveLength(0);
  });

  test("Esc, right-click or another tool ends the chain; the walls already added stay", () => {
    const s = clicks(ed(map(), "wall"), [[10, 10], [20, 10]]).edit.state;
    expect(escape(s).chain).toBeNull();
    expect(escape(s).layout.walls).toHaveLength(1);
    expect(endShape(s).chain).toBeNull();
    expect(setTool(s, "erase").chain).toBeNull();
    expect(setTool(s, "erase").layout.walls).toHaveLength(1);
  });

  test("undo during a chain ends it and removes its last wall", () => {
    const s = clicks(ed(map(), "wall"), [[10, 10], [20, 10], [20, 20]]).edit.state;
    const u = undo(s);
    expect(u.chain).toBeNull();
    expect(u.layout.walls).toEqual([wall([10, 10], [20, 10])]);
  });

  test("undo during a chain with no wall yet only ends the chain", () => {
    const placed = click(ed(map(), "A"), [30, 30], view).state;
    const s = clicks(setTool(placed, "wall"), [[10, 10]]).edit.state;
    const u = undo(s);
    expect(u.chain).toBeNull();
    expect(u.layout.markers.spawn_a).toEqual([30, 30]);
  });

  test("an end near the middle of another wall does not snap to it", () => {
    const d = map({ walls: [wall([10, 10], [30, 10])] });
    expect(snapPoint(d, [20.3, 10.6], view)).toEqual([20.5, 10.5]);
  });

  test("a wall may cross a wall or a cover", () => {
    const d = map({ walls: [wall([20, 10], [20, 40])], covers: [square(25, 20, 30, 30)] });
    const { refusals, edit } = clicks(ed(d, "wall"), [[10, 25], [40, 25]]);
    expect(refusals).toEqual([null, null]);
    expect(edit.state.layout.walls).toHaveLength(2);
  });
});

describe("Wall Low (fence lines)", () => {
  const fenceTool = () => setHeight(ed(map(), "wall"), "low");

  test("Wall is Full until Low is picked; a full wall is a wall", () => {
    expect(initEditor(map(), "wall").heights.wall).toBe("full");
    const { edit } = clicks(ed(map(), "wall"), [[10, 10], [20, 10]]);
    expect(edit.state.layout.walls).toHaveLength(1);
    expect(edit.state.layout.covers).toEqual([]);
  });

  test("a click after the first adds a low cover with fence, the same corners as the fix rounds' fence", () => {
    const { edit } = clicks(fenceTool(), [[10, 10], [20, 10]]);
    expect(edit.state.layout.walls).toEqual([]);
    expect(edit.state.layout.covers).toEqual([
      { points: [[10, 9.801], [20, 9.801], [20, 10.199], [10, 10.199]], height: "low", fence: true },
    ]);
    expect(edit.state.chain).toEqual([[10, 10], [20, 10]]);
  });

  test("a slanted fence has the corners the backend gives it", () => {
    const { edit } = clicks(fenceTool(), [[10, 10], [20, 20]]);
    expect(edit.state.layout.covers[0].points).toEqual([[10.141, 9.859], [20.141, 19.859], [19.859, 20.141], [9.859, 10.141]]);
    const back = clicks(fenceTool(), [[30.5, 12], [24, 18.5]]).edit.state.layout.covers[0].points;
    expect(back).toEqual([[30.641, 12.141], [24.141, 18.641], [23.859, 18.359], [30.359, 11.859]]);
  });

  test("each fence is one undo step; undo during a chain removes the last one", () => {
    const { edit } = clicks(fenceTool(), [[10, 10], [20, 10], [20, 20]]);
    expect(edit.state.layout.covers).toHaveLength(2);
    expect(edit.state.past).toHaveLength(2);
    const back = undo(edit.state);
    expect(back.chain).toBeNull();
    expect(back.layout.covers).toHaveLength(1);
  });

  test("the next fence runs on half a fence past the corner, so the corner is closed", () => {
    const { edit } = clicks(fenceTool(), [[10, 10], [20, 10], [20, 20]]);
    expect(edit.state.layout.covers[1].points).toEqual([[20.199, 9.801], [20.199, 20], [19.801, 20], [19.801, 9.801]]);
  });

  test("a fence along the map edge is held inside the map", () => {
    const { edit } = clicks(fenceTool(), [[0, 0], [30, 0]]);
    expect(edit.state.layout.covers[0].points).toEqual([[0, 0], [30, 0], [30, 0.199], [0, 0.199]]);
  });

  test("a piece that runs on from a map corner diagonally keeps four distinct corners", () => {
    const { edit, refusals } = clicks(fenceTool(), [[0, 10], [0, 0], [10, 10]]);
    expect(refusals).toEqual([null, null, null]);
    expect(edit.state.layout.covers[1].points).toEqual([[0.141, 0], [10.141, 9.859], [9.859, 10.141], [0, 0.141]]);
  });

  test("a closing piece that ends at a map corner diagonally is accepted", () => {
    const { edit, refusals } = clicks(fenceTool(), [[0, 0], [10, 0], [10, 10], [0, 0]]);
    expect(refusals).toEqual([null, null, null, null]);
    expect(edit.state.chain).toBeNull();
    expect(edit.state.layout.covers[2].points).toEqual([[10, 10.281], [0, 0.141], [0.141, 0], [10.281, 10]]);
  });

  test("a wall end in reach wins over the grid, as for a wall", () => {
    const d = map({ walls: [wall([10.3, 10], [10.3, 20])] });
    const s = setHeight(ed(d, "wall"), "low");
    const { edit } = clicks(s, [[10.2, 20.1], [30, 20]]);
    expect(edit.state.chain?.[0]).toEqual([10.3, 20]);
  });

  test("a fence over a marker is refused, with the cover words", () => {
    const d = map({ markers: { spawn_a: [15, 10] } });
    const { edit, refusals } = clicks(setHeight(ed(d, "wall"), "low"), [[10, 10], [20, 10]]);
    expect(refusals[1]).toBe("That would put A inside a cover.");
    expect(edit.state.layout.covers).toEqual([]);
    expect(edit.state.past).toHaveLength(0);
  });

  test("closing a chain of 3 fences ends it, as for walls; a fold-back is refused", () => {
    const { edit } = clicks(fenceTool(), [[10, 10], [20, 10], [20, 20], [10, 10]]);
    expect(edit.state.chain).toBeNull();
    expect(edit.state.layout.covers).toHaveLength(3);
    const fold = clicks(fenceTool(), [[10, 10], [20, 10], [10, 10]]);
    expect(fold.refusals[2]).toBe("That wall would lie on top of the last one.");
  });

  test("changing Full / Low ends the chain; each tool keeps its own choice", () => {
    const mid = clicks(ed(map(), "wall"), [[10, 10], [20, 10]]).edit.state;
    const low = setHeight(mid, "low");
    expect(low.chain).toBeNull();
    expect(low.heights).toEqual({ wall: "low", cover: "full" });
    expect(setTool(low, "cover").heights.cover).toBe("full");
    expect(setHeight(low, "low")).toBe(low);
  });

  test("Low from a tool with no choice becomes Cover with Low", () => {
    const s = setHeight(initEditor(map(), "A"), "low");
    expect(s.tool).toBe("cover");
    expect(s.heights).toEqual({ wall: "full", cover: "low" });
  });

  test("a fence is erased like a cover", () => {
    const { edit } = clicks(fenceTool(), [[10, 10], [20, 10]]);
    const erased = click(setTool(edit.state, "erase"), [15, 10], view).state;
    expect(erased.layout.covers).toEqual([]);
  });
});

describe("Cover shapes", () => {
  const draw = (pts: Point[], tool: ToolOrHeight = "low", d: Draft = map()) => clicks(ed(d, tool), pts);

  test("each click adds a corner; the first corner with 3 or more closes it as one step", () => {
    const { edit } = draw([[10, 10], [20, 10], [20, 20]]);
    expect(edit.state.cover).toEqual([[10, 10], [20, 10], [20, 20]]);
    expect(edit.state.past).toHaveLength(0);
    const closed = click(edit.state, [10, 10], view);
    expect(closed.refused).toBeNull();
    expect(closed.state.layout.covers).toEqual([{ points: [[10, 10], [20, 10], [20, 20]], height: "low" }]);
    expect(closed.state.cover).toBeNull();
    expect(closed.state.past).toHaveLength(1);
  });

  test("the first corner with fewer than 3 corners: refused", () => {
    const { edit } = draw([[10, 10], [20, 10], [10, 10]]);
    expect(edit.refused).toBe("A cover needs at least 3 corners.");
    expect(edit.state.cover).toEqual([[10, 10], [20, 10]]);
  });

  test("a corner on a corner already placed: refused", () => {
    const { edit } = draw([[10, 10], [20, 10], [20, 20], [20, 10]]);
    expect(edit.refused).toBe("Two corners can't be in the same spot.");
    expect(edit.state.cover).toHaveLength(3);
  });

  test("a new edge that touches a non-neighbour edge: refused", () => {
    const { edit } = draw([[10, 10], [30, 10], [30, 20], [20, 20], [20, 10]]);
    expect(edit.refused).toBe("Cover edges can't cross each other.");
  });

  test("a new edge that crosses a non-neighbour edge: refused", () => {
    const { edit } = draw([[10, 10], [30, 10], [30, 20], [20, 20], [20, 5]]);
    expect(edit.refused).toBe("Cover edges can't cross each other.");
  });

  test("a new edge that folds back along its neighbour: refused", () => {
    const { edit } = draw([[10, 10], [20, 10], [15, 10]]);
    expect(edit.refused).toBe("Cover edges can't cross each other.");
  });

  test("the closing edge crosses an edge: refused", () => {
    const { edit } = draw([[10, 10], [20, 10], [10, 20], [20, 20], [10, 10]]);
    expect(edit.refused).toBe("Cover edges can't cross each other.");
    expect(edit.state.layout.covers).toHaveLength(0);
  });

  test("closing a line of corners: no area, not a crossing", () => {
    const { edit } = draw([[10, 10], [14, 10], [18, 10], [10, 10]]);
    expect(edit.refused).toBe("This cover has no area: its corners are in a line.");
  });

  test("the line (0, 0), (1, 0), (2, 0) closed gets no area (at a zoom where 1 m is out of reach)", () => {
    const { edit } = clicks(ed(map(), "low"), [[0, 0], [1, 0], [2, 0], [0, 0]], { reach: 0.25 });
    expect(edit.refused).toBe("This cover has no area: its corners are in a line.");
  });

  test("Esc or another tool drops the unfinished shape", () => {
    const s = draw([[10, 10], [20, 10]]).edit.state;
    expect(escape(s).cover).toBeNull();
    expect(pick(s, "full").cover).toBeNull();
  });

  test("Low and Full: same rules, only height differs", () => {
    const pts: Point[] = [[10, 10], [20, 10], [20, 20], [10, 10]];
    const low = draw(pts, "low").edit.state.layout.covers[0];
    const full = draw(pts, "full").edit.state.layout.covers[0];
    expect(low.height).toBe("low");
    expect(full.height).toBe("full");
    expect(low.points).toEqual(full.points);
  });
});

describe("Dragging", () => {
  test("what a press picks: a marker before a wall end", () => {
    const d = map({ walls: [wall([20, 20], [30, 20])], markers: { spawn_a: [20.6, 20] } });
    expect(press(ed(d, "select"), [20.1, 20], view).selection).toEqual({ kind: "marker", name: "A" });
  });

  test("what a press picks: a wall end or cover corner before a wall line before inside a cover", () => {
    const d = map({ walls: [wall([20, 20], [30, 20])], covers: [square(15, 15, 35, 25)] });
    const s = ed(d, "select");
    expect(press(s, [20.2, 20], view).selection).toEqual({ kind: "wallEnd", wall: 0, end: "a" });
    expect(press(s, [25, 20.3], view).selection).toEqual({ kind: "wall", wall: 0 });
    expect(press(s, [25, 24], view).selection).toEqual({ kind: "cover", cover: 0 });
    expect(press(s, [15.3, 15.2], view).selection).toEqual({ kind: "coverCorner", cover: 0, corner: 0 });
    expect(press(s, [60, 40], view).selection).toBeNull();
  });

  test("a marker's badge picks it from further away than reach", () => {
    const d = map({ markers: { spawn_a: [20, 20] } });
    const s = ed(d, "select");
    expect(press(s, [21.5, 20], view).selection).toBeNull();
    expect(press(s, [21.5, 20], { ...view, badge: 2 }).selection).toEqual({ kind: "marker", name: "A" });
  });

  test("a wall end drags the whole joint: three ends 0.22 m from the first all move to one point", () => {
    const d = map({
      walls: [wall([14.3, 30.6], [7.3, 31.3]), wall([7.2, 24.1], [7.2, 31.1]), wall([7.9, 38.7], [7.2, 31.5])],
    });
    expect(findJoint(d, { wall: 2, end: "b" })).toHaveLength(3);
    const r = drag(ed(d, "select"), [7.2, 31.5], [[9.1, 31.4]]);
    expect(r.refused).toBeNull();
    const w = r.state.layout.walls;
    expect(w[0].b).toEqual([9, 31.5]);
    expect(w[1].b).toEqual([9, 31.5]);
    expect(w[2].b).toEqual([9, 31.5]);
    expect(w[0].a).toEqual([14.3, 30.6]);
  });

  test("a joint never takes the grabbed wall's other end: a short wall is dragged by its nearer end", () => {
    const d = map({ walls: [wall([10, 10], [10.3, 10]), wall([30, 30], [10.1, 10.1])] });
    expect(findJoint(d, { wall: 0, end: "a" }).filter((e) => e.wall === 0)).toHaveLength(1);
    const r = drag(ed(d, "select"), [10, 10], [[10, 15]]);
    expect(r.state.layout.walls[0].a).toEqual([10, 15]);
    expect(r.state.layout.walls[0].b).toEqual([10.3, 10]);
    expect(r.state.layout.walls[1].b).toEqual([10, 15]);
  });

  test("a zero-length wall from the reader is dragged by its nearer end and the other stays", () => {
    const d = map({ walls: [wall([10, 10], [10, 10])] });
    const r = drag(ed(d, "select"), [10, 10], [[12, 12]]);
    expect(r.refused).toBeNull();
    expect(new Set([r.state.layout.walls[0].a.join(), r.state.layout.walls[0].b.join()])).toEqual(new Set(["10,10", "12,12"]));
  });

  test("a wall end dragged onto another wall end snaps there and from then on they are one joint", () => {
    const d = map({ walls: [wall([10, 10], [20, 10]), wall([30, 30], [40, 40])] });
    const r = drag(ed(d, "select"), [20, 10], [[30.4, 29.8]]);
    expect(r.state.layout.walls[0].b).toEqual([30, 30]);
    expect(findJoint(r.state.layout, { wall: 0, end: "b" })).toHaveLength(2);
  });

  test("a wall dragged by its line moves in 0.5 m steps; joined ends keep their small offset", () => {
    const d = map({ walls: [wall([10, 10], [20, 10]), wall([10.1, 30], [10.2, 10.1])] });
    const r = drag(ed(d, "select"), [15, 10], [[17.2, 10.3]]);
    expect(r.refused).toBeNull();
    const w = r.state.layout.walls;
    expect(w[0]).toEqual(wall([12, 10.5], [22, 10.5]));
    expect(w[1].b[0]).toBeCloseTo(12.2, 9);
    expect(w[1].b[1]).toBeCloseTo(10.6, 9);
    expect(w[1].a).toEqual([10.1, 30]);
  });

  test("a cover corner drags alone and snaps; the others stay", () => {
    const d = map({ covers: [{ points: [[20.3, 15.1], [30, 15], [30, 25]], height: "low" }] });
    const r = drag(ed(d, "select"), [20.3, 15.1], [[18.2, 12.1]]);
    expect(r.state.layout.covers[0].points).toEqual([[18, 12], [30, 15], [30, 25]]);
  });

  test("an approved fence keeps its fence flag when moved, reshaped and saved", () => {
    const d = map({ covers: [{ points: [[9, 13.8], [15, 13.8], [15, 14.2], [9, 14.2]], height: "low", fence: true }] });
    const moved = drag(ed(d, "select"), [12, 14], [[14, 16.1]]);
    expect(moved.refused).toBeNull();
    expect(moved.state.layout.covers[0].points[0]).toEqual([11, 15.8]);
    expect(moved.state.layout.covers[0].fence).toBe(true);
    const reshaped = drag(ed(d, "select"), [9, 13.8], [[8.2, 12.1]]);
    expect(reshaped.refused).toBeNull();
    expect(reshaped.state.layout.covers[0].points[0]).toEqual([8, 12]);
    expect(reshaped.state.layout.covers[0].fence).toBe(true);
    const saved = toLayout({ ...moved.state.layout, markers: { spawn_a: [1, 1], spawn_b: [2, 2], objective: [3, 3] } });
    expect(saved?.covers[0].fence).toBe(true);
  });

  test("a cover corner dragged onto another corner: refused (same spot)", () => {
    const d = map({ covers: [square(20, 20, 30, 30)] });
    const r = drag(ed(d, "select"), [30, 30], [[30.1, 20.1]]);
    expect(r.refused).toBe("Two corners can't be in the same spot.");
    expect(r.state.layout).toBe(d);
  });

  test("a cover corner dragged so all corners are in a line: refused (no area)", () => {
    const d = map({ covers: [{ points: [[20, 20], [30, 20], [25, 30]], height: "low" }] });
    const r = drag(ed(d, "select"), [25, 30], [[25, 20]]);
    expect(r.refused).toBe("This cover has no area: its corners are in a line.");
  });

  test("a cover corner dragged across the opposite edge: refused (crossing)", () => {
    const d = map({ covers: [square(20, 20, 30, 30)] });
    const r = drag(ed(d, "select"), [30, 30], [[30, 10]]);
    expect(r.refused).toBe("Cover edges can't cross each other.");
  });

  test("a drag inside a cover moves it in 0.5 m steps", () => {
    const d = map({ covers: [square(20, 20, 30, 30)] });
    const r = drag(ed(d, "select"), [25, 25], [[27.3, 24.8]]);
    expect(r.state.layout.covers[0].points[0]).toEqual([22.5, 20]);
  });

  test("a drag that returns to its press point leaves a reader-precision item exactly as it was, with no undo step", () => {
    const d = map({
      walls: [wall([7.3, 31.3], [20, 31.3]), wall([7.2, 31.1], [7.2, 24.1]), wall([7.2, 31.5], [7.9, 38.7])],
      covers: [{ points: [[20.3, 15.1], [30, 15], [30, 25]], height: "low" }],
      markers: { spawn_a: [10.3, 10.3] },
    });
    const s = ed(d, "select");
    for (const [from, via] of [
      [[10.3, 10.3], [10.31, 10.3]],
      [[7.2, 31.5], [7.21, 31.5]],
      [[20.3, 15.1], [20.31, 15.1]],
      [[25, 31.3], [25.4, 31.3]],
      [[25, 20], [25.4, 20]],
    ] as [Point, Point][]) {
      const r = drag(s, from, [via, from]);
      expect(r.refused).toBeNull();
      expect(r.state.layout).toBe(d);
      expect(r.state.past).toHaveLength(0);
    }
  });

  test("a click with a tiny pointer move and no return still snaps the moved item", () => {
    const d = map({ markers: { spawn_a: [10.3, 10.3] } });
    const r = drag(ed(d, "select"), [10.3, 10.3], [[10.31, 10.3]]);
    expect(r.state.layout.markers.spawn_a).toEqual([10.5, 10.5]);
  });

  test("a marker grabbed on its badge off-centre does not jump; the move carries the grab offset", () => {
    const d = map({ markers: { spawn_a: [20, 20] } });
    const s = ed(d, "select");
    const badge = { ...view, badge: 2 };
    const first = dragMoves(s, [20.9, 20], [[20.95, 20]], badge);
    expect(shown(first.state).markers.spawn_a).toEqual([20, 20]);
    const r = drag(s, [20.9, 20], [[23.9, 22]], badge);
    expect(r.state.layout.markers.spawn_a).toEqual([23, 22]);
  });

  test("an off-grid item moved snaps its own position, not the cursor", () => {
    const d = map({ covers: [{ points: [[20.3, 15.1], [30, 15], [30, 25]], height: "low" }] });
    const r = drag(ed(d, "select"), [20.9, 15.1], [[24.9, 15.1]]);
    expect(r.state.layout.covers[0].points[0]).toEqual([24.5, 15]);
  });

  test("a drag onto a refused spot shows the reason, and released there the item goes back", () => {
    const d = map({ walls: [wall([10, 10], [20, 10])], markers: { spawn_a: [15, 30] } });
    const mid = dragMoves(ed(d, "select"), [15, 30], [[15, 10]]);
    expect(mid.refused).toBe("A can't stand inside a wall.");
    expect(mid.state.drag?.refused).toBe("A can't stand inside a wall.");
    const r = release(mid.state);
    expect(r.refused).toBe("A can't stand inside a wall.");
    expect(r.state.layout.markers.spawn_a).toEqual([15, 30]);
    expect(r.state.past).toHaveLength(0);
    expect(r.state.drag).toBeNull();
  });

  test("Esc during a drag puts the item back", () => {
    const d = map({ markers: { spawn_a: [15, 30] } });
    const mid = dragMoves(ed(d, "select"), [15, 30], [[20, 30]]);
    expect(shown(mid.state).markers.spawn_a).toEqual([20, 30]);
    const s = escape(mid.state);
    expect(s.drag).toBeNull();
    expect(s.layout).toBe(d);
  });

  test("a marker drags onto the grid only, never onto a wall end", () => {
    const d = map({ walls: [wall([20.3, 10.7], [20.3, 40])], markers: { spawn_a: [30, 30] } });
    const r = drag(ed(d, "select"), [30, 30], [[20.8, 10.6]]);
    expect(r.state.layout.markers.spawn_a).toEqual([21, 10.5]);
  });
});

describe("Erasing", () => {
  const line = map({ walls: [wall([10, 10], [20, 10])] });

  test("a click 0.8 m, or exactly 1.0 m, from a wall's line erases the wall", () => {
    expect(click(ed(line, "erase"), [15, 10.8], view).state.layout.walls).toHaveLength(0);
    expect(click(ed(line, "erase"), [15, 11], view).state.layout.walls).toHaveLength(0);
  });

  test("a click 1.2 m from everything does nothing: no message, no undo step", () => {
    const s = ed(line, "erase");
    const r = click(s, [15, 11.2], view);
    expect(r.refused).toBeNull();
    expect(r.state).toBe(s);
  });

  test("reach follows the zoom: 0.8 m is out at 200%", () => {
    expect(click(ed(line, "erase"), [15, 10.8], zoomed).state.layout.walls).toHaveLength(1);
  });

  test("a click erases the first match: a marker, then a wall, then a cover", () => {
    const d = map({ walls: [wall([10, 10], [20, 10])], covers: [square(8, 8, 22, 12)], markers: { spawn_a: [15, 10.4] } });
    const first = click(ed(d, "erase"), [15, 10.2], view).state;
    expect(first.layout.markers.spawn_a).toBeUndefined();
    expect(first.layout.walls).toHaveLength(1);
    const second = click(first, [15, 10.2], view).state;
    expect(second.layout.walls).toHaveLength(0);
    const third = click(second, [15, 10.2], view).state;
    expect(third.layout.covers).toHaveLength(0);
  });

  test("a click inside one cover and within reach of another erases the one it is in", () => {
    const d = map({ covers: [square(10, 10, 20, 20), square(20.5, 10, 30, 20)] });
    const r = click(ed(d, "erase"), [19.8, 15], view).state.layout;
    expect(r.covers).toEqual([square(20.5, 10, 30, 20)]);
  });

  test("a click within reach of two covers' edges erases the nearer; on a tie the last drawn", () => {
    const d = map({ covers: [square(10, 10, 20, 20), square(21, 10, 30, 20)] });
    expect(click(ed(d, "erase"), [20.75, 15], view).state.layout.covers).toEqual([square(10, 10, 20, 20)]);
    expect(click(ed(d, "erase"), [20.25, 15], view).state.layout.covers).toEqual([square(21, 10, 30, 20)]);
    expect(click(ed(d, "erase"), [20.5, 15], view).state.layout.covers).toEqual([square(10, 10, 20, 20)]);
  });

  test("a cover is erased by a corner, an edge or the inside", () => {
    const d = map({ covers: [square(20, 20, 30, 30)] });
    for (const at of [[20.4, 20.4], [25, 30.6], [25, 25]] as Point[]) {
      expect(click(ed(d, "erase"), at, view).state.layout.covers).toHaveLength(0);
    }
  });

  test("a click on a joint erases only the wall whose line is nearest; on a tie the last drawn", () => {
    const d = map({ walls: [wall([10, 10], [20, 10]), wall([10.1, 10.1], [10.1, 30])] });
    const near = click(ed(d, "erase"), [10.3, 10], view).state.layout;
    expect(near.walls).toEqual([wall([10.1, 10.1], [10.1, 30])]);
    const tie = map({ walls: [wall([10, 10], [20, 10]), wall([10, 10], [10, 30])] });
    expect(click(ed(tie, "erase"), [10, 10], view).state.layout.walls).toEqual([wall([10, 10], [20, 10])]);
  });

  test("erasing A, B or X is allowed; the map goes back to markers missing", () => {
    const d = map({ markers: { spawn_a: [10, 10], spawn_b: [20, 10], objective: [30, 10] } });
    expect(toLayout(d)).not.toBeNull();
    const r = click(ed(d, "erase"), [10, 10], view).state;
    expect(r.layout.markers.spawn_a).toBeUndefined();
    expect(missingMarkers(r.layout)).toEqual(["A"]);
    expect(toLayout(r.layout)).toBeNull();
  });

  test("Delete on a selected wall end removes its wall, not the joint's other walls", () => {
    const d = map({ walls: [wall([10, 10], [20, 10]), wall([10.1, 10.1], [10.1, 30])] });
    const s = select(ed(d, "select"), [10, 10]);
    const r = deleteSelected(s).state;
    expect(r.layout.walls).toEqual([wall([10.1, 10.1], [10.1, 30])]);
    expect(r.selection).toBeNull();
  });

  test("Delete on a selected cover corner removes the cover", () => {
    const d = map({ covers: [square(20, 20, 30, 30)] });
    const s = select(ed(d, "select"), [20.2, 20.1]);
    expect(s.selection).toEqual({ kind: "coverCorner", cover: 0, corner: 0 });
    expect(deleteSelected(s).state.layout.covers).toHaveLength(0);
  });

  test("Delete with nothing selected does nothing", () => {
    const s = ed(line, "select");
    expect(deleteSelected(s).state).toBe(s);
  });
});

describe("Refused, with the words shown", () => {
  const markers = { spawn_a: [10, 30], spawn_b: [20, 30], objective: [30, 30] } as Draft["markers"];

  test("A, B or X with that marker already placed moves it", () => {
    const d = map({ markers });
    const a = click(ed(d, "A"), [50, 50], view);
    expect(a.refused).toBeNull();
    expect(a.state.layout.markers).toEqual({ ...markers, spawn_a: [50, 50] });
    expect(click(ed(d, "B"), [50.2, 50], view).state.layout.markers.spawn_b).toEqual([50, 50]);
    expect(click(ed(d, "X"), [50, 50.3], view).state.layout.markers.objective).toEqual([50, 50.5]);
  });

  test("moving a marker is one undo step, and undo puts it back", () => {
    const d = map({ markers });
    const moved = click(ed(d, "A"), [50, 50], view).state;
    expect(moved.past).toHaveLength(1);
    expect(undo(moved).layout.markers).toEqual(markers);
  });

  test("a click on the marker's own spot changes nothing and is no undo step", () => {
    const d = map({ markers });
    const r = click(ed(d, "A"), [10.1, 30.1], view);
    expect(r.refused).toBeNull();
    expect(r.state.layout).toBe(d);
    expect(r.state.past).toHaveLength(0);
  });

  test("moving a marker keeps the placing checks: outside, inside a wall, inside a cover", () => {
    const d = map({ markers, walls: [wall([40, 10], [50, 10])], covers: [square(60, 10, 64, 14)] });
    const s = ed(d, "A");
    expect(click(s, [200, 10], view).refused).toBe("That's outside the map (80 × 60 m).");
    expect(click(s, [45, 10], view).refused).toBe("A can't stand inside a wall.");
    expect(click(s, [62, 12], view).refused).toBe("A can't stand inside a cover.");
    expect(click(s, [45, 10], view).state.layout).toBe(d);
  });

  test("outside the map beats a marker spot problem", () => {
    const d = map({ walls: [wall([79, 10], [95, 10])] });
    expect(click(ed(d, "A"), [90, 10], view).refused).toBe("That's outside the map (80 × 60 m).");
  });

  test("a wall end dragged onto the grid point of its other end: a wall needs two different ends", () => {
    const d = map({ walls: [wall([10, 10], [20, 10])] });
    const r = drag(ed(d, "select"), [20, 10], [[10.1, 10]]);
    expect(r.refused).toBe("A wall needs two different ends.");
    expect(r.state.layout).toBe(d);
  });

  test("a wall end dragged onto the other end of a joined wall: that wall would be zero-length", () => {
    const d = map({ walls: [wall([10, 10], [20, 10]), wall([30, 30], [10.2, 10.1])] });
    const r = drag(ed(d, "select"), [20, 10], [[30, 30]]);
    expect(r.refused).toBeNull();
    const zero = drag(ed(d, "select"), [10, 10], [[30, 30]]);
    expect(zero.refused).toBe("A wall needs two different ends.");
  });

  test("a marker inside a wall: refused at the centre line, fine 0.5 m away", () => {
    const d = map({ walls: [wall([10, 10], [20, 10])] });
    expect(click(ed(d, "A"), [15, 10], view).refused).toBe("A can't stand inside a wall.");
    expect(click(ed(d, "A"), [15, 10.5], view).refused).toBeNull();
  });

  test("a marker inside a cover, on its edge, and just outside", () => {
    const d = map({ covers: [square(20, 15, 24, 19)] });
    expect(click(ed(d, "A"), [22, 17], view).refused).toBe("A can't stand inside a cover.");
    expect(click(ed(d, "A"), [24, 17], view).refused).toBe("A can't stand inside a cover.");
    expect(click(ed(d, "A"), [24.5, 17], view).refused).toBeNull();
  });

  test("a wall drawn through a marker", () => {
    const d = map({ markers: { spawn_a: [15, 10] } });
    const { edit } = clicks(ed(d, "wall"), [[10, 10], [20, 10]]);
    expect(edit.refused).toBe("That would put A inside a wall.");
    expect(edit.state.layout.walls).toHaveLength(0);
  });

  test("a wall dragged through a marker", () => {
    const d = map({ walls: [wall([10, 20], [20, 20])], markers: { spawn_a: [15, 10] } });
    const r = drag(ed(d, "select"), [15, 20], [[15, 10]]);
    expect(r.refused).toBe("That would put A inside a wall.");
    expect(r.state.layout).toBe(d);
  });

  test("a cover closed around a marker", () => {
    const d = map({ markers: { objective: [15, 15] } });
    const { edit } = clicks(ed(d, "full"), [[10, 10], [20, 10], [20, 20], [10, 10]]);
    expect(edit.refused).toBe("That would put X inside a cover.");
    expect(edit.state.layout.covers).toHaveLength(0);
  });

  test("a cover dragged over a marker", () => {
    const d = map({ covers: [square(10, 10, 14, 14)], markers: { spawn_b: [30, 30] } });
    const r = drag(ed(d, "select"), [12, 12], [[30, 30]]);
    expect(r.refused).toBe("That would put B inside a cover.");
  });

  test("a problem already on the map is left to the rule checks: moving another wall past a marker on a stroke is fine", () => {
    const d = map({
      walls: [wall([10, 10], [20, 10]), wall([40, 40], [50, 40])],
      markers: { spawn_a: [15, 10] },
    });
    const r = drag(ed(d, "select"), [45, 40], [[45, 41]]);
    expect(r.refused).toBeNull();
  });

  test("a reader wall that already covers a marker can still be moved by an end", () => {
    const d = map({ walls: [wall([10, 10], [20, 10])], markers: { spawn_a: [15, 10.1] } });
    const r = drag(ed(d, "select"), [20, 10], [[20, 12]]);
    expect(r.refused).toBeNull();
  });

  test("the first refusal in order is the one shown: a cover with a line of corners is no-area, not crossing", () => {
    const { edit } = clicks(ed(map(), "low"), [[10, 10], [14, 10], [18, 10], [10, 10]]);
    expect(edit.refused).toBe("This cover has no area: its corners are in a line.");
  });

  test("the outside-map message prints the size of the map", () => {
    const d = map({ size_m: [80, 53.333333333333336] });
    expect(click(ed(d, "wall"), [-1, 10], view).refused).toBe("That's outside the map (80 × 53.3 m).");
  });
});

describe("Blank map and missing markers", () => {
  test("blank map is 80 x 60 m with nothing on it", () => {
    expect(blankDraft()).toEqual({ version: 1, size_m: [80, 60], walls: [], covers: [], markers: {}, theme: null, outside: [] });
  });

  test("no layout is produced until A, B and X are all placed; the third marker makes one", () => {
    let s = ed(blankDraft(), "A");
    expect(toLayout(s.layout)).toBeNull();
    s = click(s, [10, 10], view).state;
    s = click(setTool(s, "B"), [20, 10], view).state;
    expect(missingMarkers(s.layout)).toEqual(["X"]);
    expect(toLayout(s.layout)).toBeNull();
    s = click(setTool(s, "X"), [30, 10], view).state;
    expect(missingMarkers(s.layout)).toEqual([]);
    expect(toLayout(s.layout)?.markers).toEqual({ spawn_a: [10, 10], spawn_b: [20, 10], objective: [30, 10] });
  });
});

describe("Undo and redo", () => {
  test("every finished edit is one step: wall, closed cover, marker, drag, erase", () => {
    let s = ed(map(), "wall");
    s = clicks(s, [[10, 10], [20, 10]]).edit.state;
    s = clicks(pick(s, "low"), [[30, 10], [40, 10], [40, 20], [30, 10]]).edit.state;
    s = click(setTool(s, "A"), [60, 40], view).state;
    s = drag(setTool(s, "select"), [60, 40], [[61, 40], [62, 41], [63, 41]]).state;
    s = click(setTool(s, "erase"), [15, 10], view).state;
    expect(s.past).toHaveLength(5);
    const back = [1, 2, 3, 4, 5].reduce((acc) => undo(acc), s);
    expect(back.layout).toEqual(map());
    expect(redo(redo(back)).layout.walls).toHaveLength(1);
  });

  test("a whole drag with many moves is one step", () => {
    const d = map({ markers: { spawn_a: [10, 10] } });
    const r = drag(ed(d, "select"), [10, 10], [[11, 10], [12, 10], [13, 11], [14, 12], [15, 12]]);
    expect(r.state.past).toHaveLength(1);
    expect(r.state.layout.markers.spawn_a).toEqual([15, 12]);
    expect(undo(r.state).layout).toBe(d);
  });

  test("redo puts an undone edit back", () => {
    const s = click(ed(map(), "A"), [10, 10], view).state;
    const u = undo(s);
    expect(u.layout.markers.spawn_a).toBeUndefined();
    expect(canRedo(u)).toBe(true);
    expect(redo(u).layout.markers.spawn_a).toEqual([10, 10]);
  });

  test("a new edit clears redo", () => {
    const s = click(ed(map(), "A"), [10, 10], view).state;
    const u = setTool(undo(s), "B");
    expect(canRedo(u)).toBe(true);
    expect(canRedo(click(u, [20, 10], view).state)).toBe(false);
  });

  test("a refused edit, a missed erase and a drag that ends where it started keep the steps and redo", () => {
    const placed = click(ed(map({ walls: [wall([10, 10], [20, 10])] }), "A"), [40, 40], view).state;
    const undone = undo(placed);
    expect(canRedo(undone)).toBe(true);
    const refused = click(setTool(undone, "wall"), [-5, 10], view);
    expect(refused.refused).not.toBeNull();
    expect(refused.state.past).toHaveLength(0);
    expect(canRedo(refused.state)).toBe(true);
    const missed = click(setTool(undone, "erase"), [60, 55], view).state;
    expect(canRedo(missed)).toBe(true);
    const still = drag(setTool(undone, "select"), [15, 10.1], [[15, 10.2]]).state;
    expect(still.layout).toBe(undone.layout);
    expect(canRedo(still)).toBe(true);
  });

  test("undo and redo drop the selection, so Delete never hits a shifted item", () => {
    const d = map({ walls: [wall([10, 10], [20, 10]), wall([30, 30], [40, 30])] });
    let s = select(ed(d, "select"), [35, 30]);
    expect(s.selection).not.toBeNull();
    s = click(setTool(s, "erase"), [15, 10], view).state;
    expect(s.selection).toBeNull();
    s = select(setTool(undo(s), "select"), [35, 30]);
    s = undo(click(setTool(s, "erase"), [15, 10], view).state);
    expect(s.selection).toBeNull();
    expect(redo(s).selection).toBeNull();
  });

  test("undo on a chain with no wall yet does not pop an unrelated earlier edit", () => {
    const placed = click(ed(map(), "A"), [10, 10], view).state;
    const chain = click(setTool(placed, "wall"), [30, 30], view).state;
    const u = undo(chain);
    expect(u.layout.markers.spawn_a).toEqual([10, 10]);
    expect(u.past).toHaveLength(1);
    expect(undo(u).layout.markers.spawn_a).toBeUndefined();
  });

  test("undo while a cover is half drawn drops the shape and keeps the layout", () => {
    const placed = click(ed(map(), "A"), [10, 10], view).state;
    const open = clicks(pick(placed, "low"), [[30, 30], [40, 30]]).edit.state;
    const u = undo(open);
    expect(u.cover).toBeNull();
    expect(u.layout).toBe(open.layout);
  });

  test("redo drops a chain or a half-drawn cover in progress, then redoes", () => {
    const undone = undo(click(ed(map(), "A"), [10, 10], view).state);
    const chain = click(setTool(undone, "wall"), [30, 30], view).state;
    expect(chain.chain).not.toBeNull();
    const r = redo(chain);
    expect(r.chain).toBeNull();
    expect(r.layout.markers.spawn_a).toEqual([10, 10]);
    const cover = click(pick(undone, "low"), [30, 30], view).state;
    expect(redo(cover).cover).toBeNull();
  });

  test("undo and redo during a drag do nothing", () => {
    const d = map({ markers: { spawn_a: [10, 10] } });
    const mid = dragMoves(ed(d, "select"), [10, 10], [[12, 12]]).state;
    expect(undo(mid)).toBe(mid);
    expect(redo(mid)).toBe(mid);
  });
});

describe("Select on a thin fence", () => {
  const fenceMap = (a: Point, b: Point) => map({ covers: [{ points: fencePoints(a, b, [80, 53.3]) as Draft["covers"][number]["points"], height: "low" }] });

  test("a straight fence is picked from 0.9 m beside its middle, not from 1.5 m", () => {
    const d = fenceMap([10, 10], [30, 10]);
    expect(pickItem(d, [20, 10.9], view)).toEqual({ kind: "cover", cover: 0 });
    expect(pickItem(d, [20, 11.5], view)).toBeNull();
  });

  test("a slanted fence is picked from beside its middle", () => {
    const d = fenceMap([10, 10], [30, 30]);
    expect(pickItem(d, [20.6, 19.4], view)).toEqual({ kind: "cover", cover: 0 });
    expect(pickItem(d, [22.5, 17.5], view)).toBeNull();
  });

  test("a thick cover is still picked from inside only", () => {
    const d = map({ covers: [square(20, 20, 30, 30)] });
    expect(pickItem(d, [30.5, 25], view)).toBeNull();
  });

  test("a large cover with one short edge is not picked from outside", () => {
    const d = map({ covers: [{ points: [[20, 20], [30, 20], [30, 20.3], [20, 28]], height: "full" }] });
    expect(pickItem(d, [25, 19.5], view)).toBeNull();
    expect(pickItem(d, [25, 23], view)).toEqual({ kind: "cover", cover: 0 });
  });

  test("a wall line still wins over a fence edge in reach", () => {
    const d = { ...fenceMap([10, 10], [30, 10]), walls: [wall([5, 11.5], [40, 11.5])] };
    expect(pickItem(d, [20, 10.9], view)).toEqual({ kind: "wall", wall: 0 });
  });
});
