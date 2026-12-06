"use client";

import { useEffect, useRef, useState } from "react";
import type { PointerEvent as ReactPointerEvent } from "react";
import type { LeftOutInk } from "@/lib/api";
import { CoverShape, MARKERS, MarkerGlyph, WALL_M, WallLine, pointsAttr } from "@/components/map-shapes";
import {
  click,
  endShape,
  escape,
  moveDrag,
  press,
  reachFor,
  release,
  shown,
  snapPoint,
} from "@/lib/editor";
import type { Draft, EditorState, Item, Point, View } from "@/lib/editor";
import { gridPoint, wallEnds } from "@/lib/editor/snap";
import { insideMap } from "@/lib/editor/geometry";
import { eraseTarget } from "@/lib/editor/pick";
import { panBy, toMetres, windowOf, zoomAt } from "@/lib/editor/view";
import type { Viewport } from "@/lib/editor/view";
import { cn } from "@/lib/utils";

/** Pixels across the drawing before it has been measured. */
const FALLBACK_PX = 800;
const REFUSAL_MS = 2500;

interface Refusal {
  text: string;
  x: number;
  y: number;
}

interface Pan {
  x: number;
  y: number;
  from: Viewport;
}

type Tone = "select" | "refuse";

function Highlight({ item, d, radius, tone }: { item: Item; d: Draft; radius: number; tone: Tone }) {
  const stroke = tone === "refuse" ? "stroke-destructive" : "stroke-ring";
  const ring = (p: Point, r: number) => (
    <circle cx={p[0]} cy={p[1]} r={r} strokeWidth={0.3} className={`fill-none ${stroke}`} pointerEvents="none" />
  );
  switch (item.kind) {
    case "marker": {
      const p = d.markers[MARKERS.find((m) => m.label === item.name)!.key];
      return p ? ring(p, radius * 1.4) : null;
    }
    case "wallEnd": {
      const w = d.walls[item.wall];
      return w ? ring(w[item.end], radius * 0.6) : null;
    }
    case "wall": {
      const w = d.walls[item.wall];
      return w ? (
        <line
          x1={w.a[0]}
          y1={w.a[1]}
          x2={w.b[0]}
          y2={w.b[1]}
          strokeWidth={WALL_M * 2.2}
          strokeLinecap="round"
          strokeOpacity={0.55}
          className={stroke}
          pointerEvents="none"
        />
      ) : null;
    }
    case "coverCorner": {
      const p = d.covers[item.cover]?.points[item.corner];
      return p ? ring(p, radius * 0.6) : null;
    }
    case "cover": {
      const c = d.covers[item.cover];
      return c ? (
        <polygon
          points={pointsAttr(c.points)}
          strokeWidth={0.5}
          strokeLinejoin="round"
          className={`fill-none ${stroke}`}
          pointerEvents="none"
        />
      ) : null;
    }
  }
}

export const LEFT_OUT_LABELS: Record<string, string> = {
  specks: "left out: pen dots",
  note: "left out: note",
};
const LEFT_OUT_OTHER = "left out";
const LEFT_OUT_PAD_M = 0.3; // a pen dot is a few pixels: its box is drawn this much larger

/** Greyed boxes round the ink the reader left off the map; the first box of each kind carries its label. */
function LeftOutLayer({ ink, fontSize, size }: { ink: readonly LeftOutInk[]; fontSize: number; size: [number, number] }) {
  const labelled = new Set<string>();
  return (
    <g data-testid="left-out" pointerEvents="none">
      {ink.map((item, i) => {
        const [x, y, w, h] = item.box;
        const text = LEFT_OUT_LABELS[item.kind] ?? LEFT_OUT_OTHER;
        const first = !labelled.has(item.kind);
        labelled.add(item.kind);
        const top = y - LEFT_OUT_PAD_M;
        // Above the box; below it when the box is at the top edge of the map.
        const above = top - fontSize * 0.3 >= fontSize;
        const labelY = above ? top - fontSize * 0.3 : y + h + LEFT_OUT_PAD_M + fontSize;
        const labelX = Math.min(Math.max(x - LEFT_OUT_PAD_M, 0.2), Math.max(0.2, size[0] - text.length * fontSize * 0.6));
        return (
          <g key={`${item.kind}-${i}`} data-kind={item.kind} aria-label={text}>
            <rect
              x={x - LEFT_OUT_PAD_M}
              y={top}
              width={w + 2 * LEFT_OUT_PAD_M}
              height={h + 2 * LEFT_OUT_PAD_M}
              strokeWidth={0.15}
              strokeDasharray="0.5 0.4"
              className="fill-muted-foreground/15 stroke-muted-foreground"
            />
            {first && (
              <text x={labelX} y={labelY} fontSize={fontSize} className="fill-muted-foreground">
                {text}
              </text>
            )}
          </g>
        );
      })}
    </g>
  );
}

/** The map as an SVG the tools draw on: pointer input goes through the editor state, zoom and pan through the viewport. */
export function EditorCanvas({
  state,
  onState,
  viewport,
  onViewport,
  onCursor,
  photo,
  leftOut = [],
}: {
  /** A picture drawn under the map, stretched over the whole of it. */
  photo?: { url: string; opacity: number };
  /** Ink the reader left off the map, drawn greyed; it cannot be picked, moved or erased. */
  leftOut?: readonly LeftOutInk[];
  state: EditorState;
  onState: (next: EditorState) => void;
  viewport: Viewport;
  onViewport: (next: Viewport) => void;
  /** Where the cursor would land in metres, null when it is off the map. */
  onCursor: (at: Point | null) => void;
}) {
  const svgRef = useRef<SVGSVGElement>(null);
  const wrapRef = useRef<HTMLDivElement>(null);
  const [px, setPx] = useState(FALLBACK_PX);
  const [hover, setHover] = useState<{ at: Point; view: View } | null>(null);
  const [refusal, setRefusal] = useState<Refusal | null>(null);
  const [panning, setPanning] = useState(false);
  const pan = useRef<Pan | null>(null);
  const space = useRef(false);
  const over = useRef(false);
  const swallowed = useRef(false);

  const d = shown(state);
  const size = d.size_m;
  const box = windowOf(size, viewport);
  const unit = Math.max(size[0], size[1]);
  const markerR = unit / 60;
  const reach = reachFor(px / box.w);

  useEffect(() => {
    const svg = svgRef.current;
    if (!svg) return;
    const measure = () => setPx(svg.getBoundingClientRect().width || FALLBACK_PX);
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(measure);
    observer.observe(svg);
    return () => observer.disconnect();
  }, []);

  // Scroll zooms around the cursor; a native listener, since React's wheel handler can't stop the page scrolling.
  useEffect(() => {
    const svg = svgRef.current;
    if (!svg) return;
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      const at = toMetres(windowOf(size, viewport), svg.getBoundingClientRect(), event.clientX, event.clientY);
      onViewport(zoomAt(size, viewport, viewport.zoom * Math.exp(-event.deltaY / 400), at));
    };
    svg.addEventListener("wheel", onWheel, { passive: false });
    return () => svg.removeEventListener("wheel", onWheel);
  }, [size, viewport, onViewport]);

  // Space held down turns a drag into a pan. Over the map it is the pan key only: it neither scrolls the page nor
  // presses the focused button; elsewhere, and while typing, it is left alone.
  useEffect(() => {
    const typing = (target: EventTarget | null) =>
      target instanceof HTMLElement && (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName));
    const onDown = (event: KeyboardEvent) => {
      if (event.code !== "Space" || typing(event.target)) return;
      space.current = true;
      if (over.current || pan.current) {
        swallowed.current = true;
        event.preventDefault();
      }
    };
    const onUp = (event: KeyboardEvent) => {
      if (event.code !== "Space") return;
      space.current = false;
      if (swallowed.current) {
        swallowed.current = false;
        event.preventDefault();
      }
    };
    const stop = () => {
      space.current = false;
      swallowed.current = false;
    };
    const onHidden = () => document.visibilityState === "hidden" && stop();
    window.addEventListener("keydown", onDown);
    window.addEventListener("keyup", onUp);
    window.addEventListener("blur", stop);
    document.addEventListener("visibilitychange", onHidden);
    return () => {
      window.removeEventListener("keydown", onDown);
      window.removeEventListener("keyup", onUp);
      window.removeEventListener("blur", stop);
      document.removeEventListener("visibilitychange", onHidden);
    };
  }, []);

  useEffect(() => {
    if (!refusal || state.drag) return;
    const timer = setTimeout(() => setRefusal(null), REFUSAL_MS);
    return () => clearTimeout(timer);
  }, [refusal, state.drag]);

  function measure(event: { clientX: number; clientY: number }) {
    const rect = svgRef.current!.getBoundingClientRect();
    const at = toMetres(box, rect, event.clientX, event.clientY);
    const view: View = { reach: reachFor((rect.width || FALLBACK_PX) / box.w), badge: markerR };
    const wrap = wrapRef.current!.getBoundingClientRect();
    return { rect, at, view, local: { x: event.clientX - wrap.left, y: event.clientY - wrap.top } };
  }

  /** Where a click with the current tool would land: snapped for the placing tools, the cursor itself otherwise. */
  function landing(at: Point, view: View): Point | null {
    if (!insideMap(at, size)) return null;
    switch (state.tool) {
      case "wall":
        return snapPoint(d, at, view);
      case "cover":
        return snapPoint(d, at, view, { first: state.cover?.[0] });
      case "A":
      case "B":
      case "X":
        return gridPoint(d, at);
      default:
        return at;
    }
  }

  function refuse(reason: string | null, local: { x: number; y: number }) {
    setRefusal(reason ? { text: reason, ...local } : null);
  }

  function onPointerDown(event: ReactPointerEvent<SVGSVGElement>) {
    const wantsPan = event.button === 1 || (event.button === 0 && space.current);
    if (event.button !== 0 && !wantsPan) return;
    const { at, view, local } = measure(event);
    event.currentTarget.setPointerCapture?.(event.pointerId);
    if (wantsPan) {
      event.preventDefault();
      pan.current = { x: event.clientX, y: event.clientY, from: viewport };
      setPanning(true);
      return;
    }
    if (state.tool === "select") {
      const next = press(state, at, view);
      onState(next);
      refuse(null, local);
      // Pressing empty ground while zoomed in drags the map along.
      if (!next.drag && viewport.zoom > 1) {
        pan.current = { x: event.clientX, y: event.clientY, from: viewport };
        setPanning(true);
      }
      return;
    }
    const edit = click(state, at, view);
    onState(edit.state);
    refuse(edit.refused, local);
  }

  function onPointerMove(event: ReactPointerEvent<SVGSVGElement>) {
    const { rect, at, view, local } = measure(event);
    if (pan.current) {
      const { x, y, from } = pan.current;
      const to = windowOf(size, from);
      const dx = ((event.clientX - x) / (rect.width || FALLBACK_PX)) * to.w;
      const dy = ((event.clientY - y) / (rect.height || FALLBACK_PX)) * to.h;
      onViewport(panBy(size, from, -dx, -dy));
      return;
    }
    over.current = true;
    setHover({ at, view });
    onCursor(insideMap(at, size) ? at : null);
    if (state.drag) {
      const edit = moveDrag(state, at, view);
      onState(edit.state);
      refuse(edit.refused, local);
    }
  }

  function onPointerUp(event: ReactPointerEvent<SVGSVGElement>) {
    event.currentTarget.releasePointerCapture?.(event.pointerId);
    if (pan.current) {
      pan.current = null;
      setPanning(false);
      return;
    }
    if (!state.drag) return;
    const { local } = measure(event);
    const edit = release(state);
    onState(edit.state);
    refuse(edit.refused, local);
  }

  function onPointerCancel(event: ReactPointerEvent<SVGSVGElement>) {
    event.currentTarget.releasePointerCapture?.(event.pointerId);
    pan.current = null;
    setPanning(false);
    setRefusal(null);
    if (state.drag) onState(escape(state));
  }

  function onPointerLeave() {
    over.current = false;
    if (state.drag || pan.current) return;
    setHover(null);
    onCursor(null);
  }

  const at = hover && landing(hover.at, hover.view);
  const placing = state.tool !== "select" && state.tool !== "erase";
  const erasing = state.tool === "erase" && hover && !state.drag ? eraseTarget(d, hover.at, hover.view) : null;
  const chain = state.chain;
  const cover = state.cover;
  const handleR = reach * 0.4;
  const marker = MARKERS.find((m) => m.label === state.tool);

  return (
    <div ref={wrapRef} className="relative">
      {/* The border is on the wrapper, so the svg's box is exactly the area its viewBox maps onto. */}
      {/* Capped so the whole map fits the window height; the rest of the page takes about 15rem. */}
      <div
        className="mx-auto overflow-hidden rounded-lg border bg-muted/40"
        style={{ maxWidth: `max(22rem, calc((100dvh - 15rem) * ${box.w / box.h}))` }}
      >
        <svg
          ref={svgRef}
          viewBox={`${box.x} ${box.y} ${box.w} ${box.h}`}
          style={{ aspectRatio: `${box.w} / ${box.h}` }}
          role="group"
          aria-label={`Map editor, ${size[0]} by ${size[1]} metres, ${d.walls.length} walls, ${d.covers.length} covers`}
          className={cn(
            "block w-full touch-none text-foreground select-none",
            panning ? "cursor-grabbing" : state.tool === "select" ? "cursor-default" : "cursor-crosshair",
          )}
          data-testid="map-editor-canvas"
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={onPointerCancel}
          onPointerLeave={onPointerLeave}
          onContextMenu={(event) => {
            event.preventDefault();
            onState(endShape(state));
          }}
        >
          <defs>
            <pattern id="editor-grid" width={10} height={10} patternUnits="userSpaceOnUse">
              <path d="M 10 0 H 0 V 10" className="fill-none stroke-border" strokeWidth={0.1} />
            </pattern>
          </defs>
          {photo && (
            <image
              href={photo.url}
              x={0}
              y={0}
              width={size[0]}
              height={size[1]}
              preserveAspectRatio="none"
              opacity={photo.opacity}
              pointerEvents="none"
              data-testid="editor-photo"
            />
          )}
          <rect width={size[0]} height={size[1]} fill="url(#editor-grid)" pointerEvents="none" />
          <rect width={size[0]} height={size[1]} className="fill-none stroke-border" strokeWidth={0.2} pointerEvents="none" />

          {leftOut.length > 0 && <LeftOutLayer ink={leftOut} fontSize={unit / 70} size={size} />}

          <g pointerEvents="none">
            {d.covers.map((c, i) => (
              <CoverShape key={`cover-${i}`} cover={c} />
            ))}
            {d.walls.map((w, i) => (
              <WallLine key={`wall-${i}`} wall={w} />
            ))}
            {MARKERS.map((m) => {
              const p = d.markers[m.key];
              return p ? <MarkerGlyph key={m.key} marker={m} at={p} radius={markerR} /> : null;
            })}
          </g>

          {state.tool === "select" && (
            <g data-kind="handles" pointerEvents="none">
              {wallEnds(d).map((e) => (
                <circle key={`${e.wall}-${e.end}`} cx={e.p[0]} cy={e.p[1]} r={handleR} strokeWidth={0.15} className="fill-card stroke-foreground/70" />
              ))}
              {d.covers.flatMap((c, i) =>
                c.points.map((p, j) => (
                  <circle key={`${i}-${j}`} cx={p[0]} cy={p[1]} r={handleR} strokeWidth={0.15} className="fill-card stroke-foreground/70" />
                )),
              )}
            </g>
          )}

          {state.selection && (
            <Highlight item={state.selection} d={d} radius={markerR} tone={state.drag?.refused ? "refuse" : "select"} />
          )}
          {erasing && <Highlight item={erasing} d={d} radius={markerR} tone="refuse" />}

          {chain && (
            <g data-kind="chain" pointerEvents="none">
              <polyline points={pointsAttr(at ? [...chain, at] : chain)} strokeWidth={WALL_M} strokeLinecap="round" strokeLinejoin="round" strokeDasharray="0.8 0.6" className="fill-none stroke-foreground/50" />
              {chain.map(([x, y], i) => (
                <circle key={i} cx={x} cy={y} r={handleR} className="fill-ring" />
              ))}
            </g>
          )}
          {cover && (
            <g data-kind="cover-draft" pointerEvents="none">
              <polyline points={pointsAttr(at ? [...cover, at] : cover)} strokeWidth={0.2} strokeLinejoin="round" strokeDasharray="0.6 0.4" className="fill-none stroke-foreground/70" />
              {cover.map(([x, y], i) => (
                <circle key={i} cx={x} cy={y} r={i === 0 ? handleR * 1.4 : handleR} className="fill-ring" />
              ))}
            </g>
          )}

          {at && placing && !state.drag && (
            <g data-kind="snap-point" pointerEvents="none">
              {marker ? (
                <g opacity={0.5} aria-hidden="true">
                  <MarkerGlyph marker={marker} at={at} radius={markerR} />
                </g>
              ) : (
                <circle cx={at[0]} cy={at[1]} r={handleR} strokeWidth={0.15} className="fill-none stroke-ring" />
              )}
            </g>
          )}
        </svg>
      </div>
      {refusal && (
        <div
          role="status"
          className="pointer-events-none absolute z-10 max-w-60 -translate-y-full rounded-md bg-foreground px-2.5 py-1 text-xs text-background shadow"
          style={{ left: refusal.x + 12, top: refusal.y - 8 }}
        >
          {refusal.text}
        </div>
      )}
    </div>
  );
}
