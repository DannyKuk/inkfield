import type { Cover } from "@/lib/layout";
import { dragPreview } from "./drag";
import type { Preview } from "./drag";
import { markerAt, sameDraft } from "./draft";
import { fencePoints } from "./fence";
import { foldsBack, insideMap, same } from "./geometry";
import { eraseTarget, pickItem } from "./pick";
import {
  coverProblemReason,
  coverProblems,
  edgeCrosses,
  markerSpotReason,
  markerUnderCover,
  markerUnderWall,
  REASON,
} from "./rules";
import { gridPoint, snapPoint } from "./snap";
import { MARKER_KEY } from "./types";
import type { Draft, Height, HeightTool, Item, MarkerName, Point, Tool, View } from "./types";

export interface Drag {
  item: Item;
  /** Where the press was, unsnapped. */
  from: Point;
  preview: Draft;
  refused: string | null;
}

export interface EditorState {
  /** The map as committed; while a drag is on, draw `drag.preview` instead (see `shown`). */
  layout: Draft;
  tool: Tool;
  /** Full or Low, kept for each tool that has the choice. */
  heights: Record<HeightTool, Height>;
  /** Points of the wall chain in progress; walls added so far = length - 1. */
  chain: Point[] | null;
  /** Corners of the cover being drawn. */
  cover: Point[] | null;
  selection: Item | null;
  drag: Drag | null;
  past: Draft[];
  future: Draft[];
}

/** A refused edit has `refused` set and its `state` leaves the layout as it was. */
export interface Edit {
  state: EditorState;
  refused: string | null;
}

const ok = (state: EditorState): Edit => ({ state, refused: null });
const refuse = (state: EditorState, reason: string): Edit => ({ state, refused: reason });

export function initEditor(layout: Draft, tool: Tool = "select"): EditorState {
  return { layout, tool, heights: { wall: "full", cover: "full" }, chain: null, cover: null, selection: null, drag: null, past: [], future: [] };
}

/** The map to draw: the drag preview while dragging, else the committed layout. */
export function shown(s: EditorState): Draft {
  return s.drag?.preview ?? s.layout;
}

export const canUndo = (s: EditorState) => s.past.length > 0 || s.chain !== null || s.cover !== null;
export const canRedo = (s: EditorState) => s.future.length > 0;

function commit(s: EditorState, layout: Draft, patch: Partial<EditorState> = {}): EditorState {
  return { ...s, ...patch, layout, past: [...s.past, s.layout], future: [] };
}

const outside = (s: EditorState, p: Point) => !insideMap(p, s.layout.size_m);

function clickMarker(s: EditorState, name: MarkerName, cursor: Point): Edit {
  const d = s.layout;
  if (outside(s, cursor)) return refuse(s, REASON.outside(d));
  const p = gridPoint(d, cursor);
  const old = markerAt(d, name);
  if (old && same(old, p)) return ok(s);
  const reason = markerSpotReason(d, name, p);
  if (reason) return refuse(s, reason);
  return ok(commit(s, { ...d, markers: { ...d.markers, [MARKER_KEY[name]]: p } }));
}

function clickWall(s: EditorState, cursor: Point, view: View): Edit {
  const d = s.layout;
  if (outside(s, cursor)) return refuse(s, REASON.outside(d));
  const p = snapPoint(d, cursor, view);
  if (outside(s, p)) return refuse(s, REASON.outside(d));
  const chain = s.chain;
  if (!chain) return ok({ ...s, chain: [p] });
  const last = chain[chain.length - 1];
  if (same(p, last)) return ok({ ...s, chain: null });
  const walls = chain.length - 1;
  if (walls > 0 && foldsBack(last, chain[walls - 1], p)) return refuse(s, REASON.onLastWall);
  const closing = walls >= 2 && same(p, chain[0]);
  const next = { chain: closing ? null : [...chain, p] };
  if (s.heights.wall === "low") {
    const points = fencePoints(last, p, d.size_m, walls > 0, closing);
    const problem = coverProblems(points)[0];
    if (problem) return refuse(s, coverProblemReason(problem));
    const covered = markerUnderCover(d, points);
    if (covered) return refuse(s, REASON.coverOverMarker(covered));
    const fence = { points: points as Cover["points"], height: "low" as const, fence: true };
    return ok(commit(s, { ...d, covers: [...d.covers, fence] }, next));
  }
  const wall = { a: last, b: p };
  const marker = markerUnderWall(d, wall);
  if (marker) return refuse(s, REASON.wallOverMarker(marker));
  return ok(commit(s, { ...d, walls: [...d.walls, wall] }, next));
}

function clickCover(s: EditorState, cursor: Point, view: View): Edit {
  const d = s.layout;
  if (outside(s, cursor)) return refuse(s, REASON.outside(d));
  const open = s.cover;
  const p = snapPoint(d, cursor, view, { first: open?.[0] });
  if (outside(s, p)) return refuse(s, REASON.outside(d));
  if (!open) return ok({ ...s, cover: [p] });
  if (same(p, open[0])) {
    if (open.length < 3) return refuse(s, REASON.fewCorners);
    const problem = coverProblems(open)[0];
    if (problem) return refuse(s, coverProblemReason(problem));
    const marker = markerUnderCover(d, open);
    if (marker) return refuse(s, REASON.coverOverMarker(marker));
    const height = s.heights.cover;
    return ok(commit(s, { ...d, covers: [...d.covers, { points: open as Cover["points"], height }] }, { cover: null }));
  }
  if (open.some((q) => same(q, p))) return refuse(s, REASON.sameSpot);
  if (edgeCrosses(open, p)) return refuse(s, REASON.crossing);
  return ok({ ...s, cover: [...open, p] });
}

function removeItem(d: Draft, item: Item): Draft {
  switch (item.kind) {
    case "marker": {
      const markers = { ...d.markers };
      delete markers[MARKER_KEY[item.name]];
      return { ...d, markers };
    }
    case "wallEnd":
    case "wall":
      return { ...d, walls: d.walls.filter((_, i) => i !== item.wall) };
    case "coverCorner":
    case "cover":
      return { ...d, covers: d.covers.filter((_, i) => i !== item.cover) };
  }
}

function clickErase(s: EditorState, cursor: Point, view: View): Edit {
  const target = eraseTarget(s.layout, cursor, view);
  if (!target) return ok(s);
  return ok(commit(s, removeItem(s.layout, target), { selection: null }));
}

/** A click with the Wall, cover, A, B, X or Erase tool; the Select tool uses press, move and release. */
export function click(s: EditorState, cursor: Point, view: View): Edit {
  if (s.drag) return ok(s);
  switch (s.tool) {
    case "wall":
      return clickWall(s, cursor, view);
    case "cover":
      return clickCover(s, cursor, view);
    case "A":
    case "B":
    case "X":
      return clickMarker(s, s.tool, cursor);
    case "erase":
      return clickErase(s, cursor, view);
    case "select":
      return ok(s);
  }
}

/** Delete on the selected item: a wall end removes its wall, a cover corner its cover. */
export function deleteSelected(s: EditorState): Edit {
  if (s.drag || !s.selection) return ok(s);
  return ok(commit(s, removeItem(s.layout, s.selection), { selection: null }));
}

/** Press with the Select tool: selects what is under the cursor and starts a drag on it. */
export function press(s: EditorState, cursor: Point, view: View): EditorState {
  if (s.tool !== "select") return s;
  const item = pickItem(s.layout, cursor, view);
  if (!item) return { ...s, selection: null, drag: null };
  return { ...s, selection: item, drag: { item, from: cursor, preview: s.layout, refused: null } };
}

/** Cursor move during a drag; `refused` says why the item shows red at this spot. */
export function moveDrag(s: EditorState, cursor: Point, view: View): Edit {
  if (!s.drag) return ok(s);
  const { item, from } = s.drag;
  const p: Preview = dragPreview(s.layout, item, from, cursor, view);
  return { state: { ...s, drag: { item, from, preview: p.layout, refused: p.refused } }, refused: p.refused };
}

/** Release: a refused spot sends the item back, an unchanged map adds no step, anything else is one step. */
export function release(s: EditorState): Edit {
  const drag = s.drag;
  if (!drag) return ok(s);
  const back = { ...s, drag: null };
  if (drag.refused) return refuse(back, drag.refused);
  if (sameDraft(drag.preview, s.layout)) return ok(back);
  return ok(commit(back, drag.preview));
}

/** Escape: cancel a drag, else drop the shape in progress, else deselect. */
export function escape(s: EditorState): EditorState {
  if (s.drag) return { ...s, drag: null };
  if (s.chain || s.cover) return endShape(s);
  return { ...s, selection: null };
}

/** Ends the wall chain and drops an unfinished cover (right-click). */
export function endShape(s: EditorState): EditorState {
  return s.chain || s.cover ? { ...s, chain: null, cover: null } : s;
}

export function setTool(s: EditorState, tool: Tool): EditorState {
  if (tool === s.tool) return s;
  return { ...s, tool, chain: null, cover: null, drag: null, selection: tool === "select" ? s.selection : null };
}

/** Full or Low for the Wall or Cover tool; any other tool becomes Cover with it. */
export function setHeight(s: EditorState, height: Height): EditorState {
  const tool: HeightTool = s.tool === "wall" ? "wall" : "cover";
  if (s.tool === tool && s.heights[tool] === height) return s;
  return { ...setTool(s, tool), heights: { ...s.heights, [tool]: height }, chain: null, cover: null };
}

/** Undo: during a chain it ends the chain and removes its last wall; during a cover it drops the shape. */
export function undo(s: EditorState): EditorState {
  if (s.drag) return s;
  if (s.chain || s.cover) {
    const walls = s.chain ? s.chain.length - 1 : 0;
    const ended = { ...s, chain: null, cover: null };
    return walls > 0 ? undoStep(ended) : ended;
  }
  return undoStep(s);
}

function undoStep(s: EditorState): EditorState {
  const previous = s.past[s.past.length - 1];
  if (!previous) return s;
  return { ...s, layout: previous, past: s.past.slice(0, -1), future: [s.layout, ...s.future], selection: null };
}

export function redo(s: EditorState): EditorState {
  const next = s.future[0];
  if (s.drag || !next) return s;
  return { ...s, layout: next, chain: null, cover: null, past: [...s.past, s.layout], future: s.future.slice(1), selection: null };
}
