import type { FixAction } from "@/lib/api";
import type { Layout } from "@/lib/layout";

/** The card under the pointer and the card holding focus; either may be none. */
export interface CardPointer {
  hovered: string | null;
  focused: string | null;
}

export const NO_CARD: CardPointer = { hovered: null, focused: null };

export type CardEvent =
  | { type: "enter" | "focus"; id: string }
  | { type: "leave" | "blur"; id: string }
  | { type: "drop_focus" };

/**
 * The next pointer state; leaving or blurring a card clears it only if that card is the one held.
 * Dropping focus forgets the focused card, for when its button is disabled and may never blur.
 */
export function pointAt(state: CardPointer, event: CardEvent): CardPointer {
  switch (event.type) {
    case "enter":
      return { ...state, hovered: event.id };
    case "focus":
      return { ...state, focused: event.id };
    case "leave":
      return state.hovered === event.id ? { ...state, hovered: null } : state;
    case "blur":
      return state.focused === event.id ? { ...state, focused: null } : state;
    case "drop_focus":
      return state.focused === null ? state : { ...state, focused: null };
  }
}

/** What the 3D model shows instead of the map as it is: one card's After layout. */
export interface ModelPreview {
  id: string;
  label: string;
  layout: Layout;
  /** The map as it is, so the model can mark what the card removes. */
  before?: Layout;
  /** The card's changes: which covers it removes. */
  actions?: readonly FixAction[];
}

/** The hovered card wins over the focused one; no card held, no preview (the model shows Now). */
export function previewOf(
  state: CardPointer,
  options: readonly { id: string; label: string; before?: Layout; after: Layout; actions?: readonly FixAction[] }[],
): ModelPreview | null {
  const id = state.hovered ?? state.focused;
  const option = id === null ? undefined : options.find((o) => o.id === id);
  return option ? { id: option.id, label: option.label, layout: option.after, before: option.before, actions: option.actions } : null;
}

/** The layout the ink model draws: the previewed card's After, else the map as it is. */
export function modelLayout(now: Layout | null, preview: ModelPreview | null | undefined): Layout | null {
  return preview?.layout ?? now;
}
