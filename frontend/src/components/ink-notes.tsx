"use client";

import { Html } from "@react-three/drei";
import type { InkNote } from "@/lib/ink-notes";
import { cn } from "@/lib/utils";

const LIFTS = [10, 34, 58];

/** A paper chip with the rule in handwriting, and a pin down to the spot; a button, so it works with the keyboard too. */
export function NoteChip({
  note,
  picked,
  onPick,
  lift = 12,
}: {
  note: InkNote;
  picked: boolean;
  onPick?: (id: number) => void;
  /** The pin's height in pixels; neighbours get different ones so their chips don't sit on each other. */
  lift?: number;
}) {
  const tone = note.kind === "must" ? "border-destructive" : "border-should";
  return (
    <div className="flex -translate-y-full flex-col items-center">
      <button
        type="button"
        aria-pressed={picked}
        aria-label={`Rule ${note.id}: ${note.text.replace(/^\d+\.\s*/, "")} (${note.kind})`}
        data-note={note.id}
        // The chip is on paper with ink text in both themes, so it reads over any floor.
        className={cn(
          "hand-note cursor-pointer border-2 bg-card px-1.5 py-0 text-center text-xs leading-snug whitespace-nowrap shadow-sheet-sm outline-none",
          "focus-visible:ring-[3px] focus-visible:ring-ring/50",
          tone,
          picked && "bg-accent ring-2 ring-foreground",
        )}
        onClick={() => onPick?.(note.id)}
        // Orbit would take the press as a drag start.
        onPointerDown={(e) => e.stopPropagation()}
      >
        {note.text}
      </button>
      <span aria-hidden style={{ height: lift }} className={cn("w-0 border-l-2 border-dashed", tone)} />
      <span aria-hidden className={cn("size-2 rounded-full border-2 bg-card", tone)} />
    </div>
  );
}

/** The notes on the map, screen-facing and the same size at any zoom or turn. */
export function InkNoteLabels({
  notes,
  picked,
  onPick,
}: {
  notes: readonly InkNote[];
  picked: number | null;
  onPick?: (id: number) => void;
}) {
  return (
    <>
      {notes.map((note, i) => (
        <Html
          key={note.id}
          position={[note.x, 0.05, note.y]}
          // under the toolbar, over the canvas; the picked note over its neighbours
          zIndexRange={picked === note.id ? [19, 16] : [15, 0]}
          style={{ transform: "translate(-50%, 0)" }}
        >
          <NoteChip note={note} picked={picked === note.id} onPick={onPick} lift={LIFTS[i % LIFTS.length]} />
        </Html>
      ))}
    </>
  );
}
