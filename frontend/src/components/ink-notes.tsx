"use client";

import { useCallback, type MutableRefObject } from "react";
import { CHIP_WIDTH_PX, DOT_PX, LINE_HEIGHT_PX, PIN_PX, type InkDot, type InkNote } from "@/lib/ink-notes";
import { cn } from "@/lib/utils";

const Z_BASE = 5;
const Z_PICKED = 9; // the picked note over its neighbours; the layer itself stays under the toolbar
const Z_DOT = 12; // dots over the chips: they say where a rule is
const Z_DOT_PICKED = 14;

/**
 * A paper chip with one handwritten line per failed rule (a coloured bar: red must, amber suggest) and a
 * pin down to the spot. Each line is a button, so it works with the keyboard too. Inside a `group` box
 * marked `data-flip="down"` the chip hangs below its spot instead of standing above it.
 */
export function NoteChip({
  note,
  picked,
  onPick,
}: {
  note: InkNote;
  /** The picked rule's id, if it is one of this note's. */
  picked: number | null;
  onPick?: (id: number) => void;
}) {
  return (
    <div className="flex -translate-x-1/2 -translate-y-full flex-col items-center group-data-[flip=down]:translate-y-0 group-data-[flip=down]:flex-col-reverse">
      <div
        className="pointer-events-auto overflow-y-auto border-2 border-foreground bg-card shadow-sheet-sm"
        style={{ maxWidth: CHIP_WIDTH_PX + 40, maxHeight: "var(--note-max, none)" }}
      >
        {note.lines.map((line) => (
          <button
            key={line.id}
            type="button"
            aria-pressed={line.id === picked}
            aria-label={`Rule ${line.id}: ${line.text.replace(/^\d+\.\s*/, "")} (${line.kind})`}
            data-note={line.id}
            className={cn(
              "hand-note block w-full cursor-pointer border-l-4 px-1.5 text-left text-xs leading-snug whitespace-nowrap outline-none",
              "focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:ring-inset",
              line.kind === "must" ? "border-destructive" : "border-should",
              line.id === picked && "bg-accent underline",
            )}
            style={{ height: LINE_HEIGHT_PX }}
            onClick={() => onPick?.(line.id)}
            // Orbit would take the press as a drag start.
            onPointerDown={(e) => e.stopPropagation()}
          >
            {line.text}
          </button>
        ))}
      </div>
      <span aria-hidden style={{ height: PIN_PX }} className="w-0 border-l-2 border-dashed border-foreground" />
      <span aria-hidden className="size-2 rounded-full border-2 border-foreground bg-card" />
    </div>
  );
}

/** A rule's own spot: a numbered dot like the 2D map's badge (solid red for a must, dashed amber for a suggestion). */
export function RuleDot({ dot, picked, onPick }: { dot: InkDot; picked: boolean; onPick?: (id: number) => void }) {
  const must = dot.kind === "must";
  return (
    <button
      type="button"
      aria-pressed={picked}
      aria-label={`Rule ${dot.id} is here (${dot.kind})`}
      data-dot={dot.id}
      data-must={must}
      className={cn(
        "pointer-events-auto grid -translate-x-1/2 -translate-y-1/2 cursor-pointer place-items-center rounded-full border-[1.5px] font-mono text-[9px] leading-none font-semibold text-foreground outline-none",
        "focus-visible:ring-[3px] focus-visible:ring-ring/50",
        must ? "border-destructive" : "border-dashed border-should",
        picked ? (must ? "bg-tint-must" : "bg-tint-should") : "bg-card",
        picked && "ring-2 ring-offset-1",
        picked && (must ? "ring-destructive" : "ring-should"),
      )}
      style={{ width: DOT_PX, height: DOT_PX }}
      onClick={() => onPick?.(dot.id)}
      // Orbit would take the press as a drag start.
      onPointerDown={(e) => e.stopPropagation()}
    >
      {dot.id}
    </button>
  );
}

/**
 * The notes over the model, as page elements (not drawn by WebGL): readable at any turn and zoom, in both themes.
 * Each box is put on its spot by the scene each frame (`boxes` holds them by key); until then it waits off screen.
 */
export function InkNoteLayer({
  notes,
  dots = [],
  picked,
  onPick,
  boxes,
}: {
  notes: readonly InkNote[];
  /** Each failed rule's own spot. */
  dots?: readonly InkDot[];
  picked: number | null;
  onPick?: (id: number) => void;
  boxes: MutableRefObject<Map<string, HTMLElement>>;
}) {
  const register = useCallback(
    (key: string) => (el: HTMLElement | null) => {
      if (el) boxes.current.set(key, el);
      else boxes.current.delete(key);
    },
    [boxes],
  );
  return (
    <div data-testid="ink-notes" className="pointer-events-none absolute inset-0 z-10 overflow-hidden">
      {notes.map((note) => (
        <div
          key={note.key}
          ref={register(note.key)}
          data-flip="up"
          className="group absolute top-0 left-0"
          style={{
            transform: "translate(-9999px, -9999px)",
            zIndex: note.lines.some((line) => line.id === picked) ? Z_PICKED : Z_BASE,
          }}
        >
          <NoteChip note={note} picked={picked} onPick={onPick} />
        </div>
      ))}
      {dots.map((dot) => (
        <div
          key={dot.key}
          ref={register(dot.key)}
          className="absolute top-0 left-0"
          style={{ transform: "translate(-9999px, -9999px)", zIndex: dot.id === picked ? Z_DOT_PICKED : Z_DOT }}
        >
          <RuleDot dot={dot} picked={dot.id === picked} onPick={onPick} />
        </div>
      ))}
    </div>
  );
}
