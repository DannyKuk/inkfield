"use client";

import { useCallback, type MutableRefObject } from "react";
import { CHIP_WIDTH_PX, LINE_HEIGHT_PX, PIN_PX, type InkNote } from "@/lib/ink-notes";
import { cn } from "@/lib/utils";

const Z_BASE = 5;
const Z_PICKED = 9; // the picked note over its neighbours; the layer itself stays under the toolbar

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

/**
 * The notes over the model, as page elements (not drawn by WebGL): readable at any turn and zoom, in both themes.
 * Each box is put on its spot by the scene each frame (`boxes` holds them by key); until then it waits off screen.
 */
export function InkNoteLayer({
  notes,
  picked,
  onPick,
  boxes,
}: {
  notes: readonly InkNote[];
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
    </div>
  );
}
