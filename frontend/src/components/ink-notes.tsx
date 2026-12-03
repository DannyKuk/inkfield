"use client";

import { useCallback, type MutableRefObject } from "react";
import { DOT_PX, type InkDot, type InkNoteLine } from "@/lib/ink-notes";
import { NOTE_LIST_PX } from "@/lib/scene-view";
import { cn } from "@/lib/utils";

const Z_DOT = 1;
const Z_DOT_LIT = 2;

/** What a line or dot tells the viewer when the pointer or focus is on it (a rule id), or leaves it (null). */
type Light = (id: number | null) => void;

// Orbit would take the press as a drag start.
const keepPress = (e: { stopPropagation: () => void }) => e.stopPropagation();

function lightHandlers(id: number, onLight?: Light) {
  return {
    onPointerEnter: () => onLight?.(id),
    onPointerLeave: () => onLight?.(null),
    onFocus: () => onLight?.(id),
    onBlur: () => onLight?.(null),
  };
}

/**
 * The handwritten notes as one list on a paper card, only where the Rules list is not on screen (fullscreen, a narrow window): a line per failed rule (a coloured bar: red must, amber
 * suggest). Each line is a button; pointing at it or focusing it lights its dots, clicking picks the rule.
 */
export function NoteList({
  lines,
  picked,
  lit = null,
  onPick,
  onLight,
}: {
  lines: readonly InkNoteLine[];
  picked: number | null;
  /** The rule whose dot the pointer or focus is on. */
  lit?: number | null;
  onPick?: (id: number) => void;
  onLight?: Light;
}) {
  return (
    <ul
      aria-label="Failed rules on the model"
      data-testid="note-list"
      className="pointer-events-auto max-h-full w-max overflow-y-auto border-2 border-foreground bg-card shadow-sheet-sm"
      style={{ maxWidth: NOTE_LIST_PX }}
    >
      {lines.map((line) => (
        <li key={line.id}>
          <button
            type="button"
            aria-pressed={line.id === picked}
            aria-label={`Rule ${line.id}: ${line.text.replace(/^\d+\.\s*/, "")} (${line.kind})`}
            title={line.text}
            data-note={line.id}
            data-lit={line.id === lit}
            className={cn(
              "hand-note block w-full cursor-pointer truncate border-l-4 px-1.5 py-px text-left text-xs leading-snug outline-none",
              "focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:ring-inset",
              line.kind === "must" ? "border-destructive" : "border-should",
              (line.id === lit || line.id === picked) && "bg-accent",
              line.id === picked && "underline",
            )}
            onClick={() => onPick?.(line.id)}
            onPointerDown={keepPress}
            {...lightHandlers(line.id, onLight)}
          >
            {line.text}
          </button>
        </li>
      ))}
    </ul>
  );
}

/** A rule's own spot: a numbered dot like the 2D map's badge (solid red for a must, dashed amber for a suggestion). */
export function RuleDot({
  dot,
  picked,
  lit = false,
  onPick,
  onLight,
}: {
  dot: InkDot;
  picked: boolean;
  /** Its rule in the Rules list (or on the notes list) has the pointer or focus. */
  lit?: boolean;
  onPick?: (id: number) => void;
  onLight?: Light;
}) {
  const must = dot.kind === "must";
  return (
    <button
      type="button"
      aria-pressed={picked}
      aria-label={`Rule ${dot.id} is here (${dot.kind}): ${dot.name}`}
      title={`${dot.id}. ${dot.name}`}
      data-dot={dot.id}
      data-must={must}
      data-lit={lit}
      className={cn(
        "pointer-events-auto grid -translate-x-1/2 -translate-y-1/2 cursor-pointer place-items-center rounded-full border-[1.5px] font-mono text-[9px] leading-none font-semibold text-foreground outline-none transition-transform",
        "focus-visible:ring-[3px] focus-visible:ring-ring/50",
        must ? "border-destructive" : "border-dashed border-should",
        picked || lit ? (must ? "bg-tint-must" : "bg-tint-should") : "bg-card",
        (picked || lit) && "ring-2 ring-offset-1",
        (picked || lit) && (must ? "ring-destructive" : "ring-should"),
        lit && "scale-125",
      )}
      style={{ width: DOT_PX, height: DOT_PX }}
      onClick={() => onPick?.(dot.id)}
      onPointerDown={keepPress}
      {...lightHandlers(dot.id, onLight)}
    >
      {dot.id}
    </button>
  );
}

/**
 * The dots over the model, as page elements (not drawn by WebGL): readable at any turn and zoom, in both themes.
 * Each box is put on its spot by the scene each frame (`boxes` holds them by key); until then it waits off screen.
 */
export function DotLayer({
  dots,
  picked,
  lit = null,
  onPick,
  onLight,
  boxes,
}: {
  dots: readonly InkDot[];
  picked: number | null;
  lit?: number | null;
  onPick?: (id: number) => void;
  onLight?: Light;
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
    <div data-testid="ink-dots" className="pointer-events-none absolute inset-0 z-10 overflow-hidden">
      {dots.map((dot) => (
        <div
          key={dot.key}
          ref={register(dot.key)}
          className="absolute top-0 left-0"
          style={{
            transform: "translate(-9999px, -9999px)",
            zIndex: dot.id === picked || dot.id === lit ? Z_DOT_LIT : Z_DOT,
          }}
        >
          <RuleDot dot={dot} picked={dot.id === picked} lit={dot.id === lit} onPick={onPick} onLight={onLight} />
        </div>
      ))}
    </div>
  );
}
