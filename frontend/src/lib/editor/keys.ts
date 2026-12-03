import type { Height, Tool } from "./types";

export type KeyAction = "save" | "undo" | "redo" | "delete" | "escape" | "help" | { tool: Tool } | { height: Height };

type KeyPress = Pick<KeyboardEvent, "key" | "ctrlKey" | "metaKey" | "shiftKey" | "altKey">;

const TYPED = new Set(["text", "search", "email", "url", "tel", "password", "number", ""]);

/** The key that picks each tool. */
export const TOOL_KEYS: Record<Tool, string> = {
  select: "V",
  wall: "W",
  cover: "C",
  A: "A",
  B: "B",
  X: "X",
  erase: "E",
};

/** The keys that pick Full or Low for the Wall or Cover tool; from any other tool they pick Cover. */
export const HEIGHT_KEYS: Record<Height, string> = { low: "L", full: "F" };

/** True while the focus is where letters are typed, so a shortcut must leave the key alone. */
export function isTyping(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable || target instanceof HTMLTextAreaElement) return true;
  return target instanceof HTMLInputElement && TYPED.has(target.type);
}

/**
 * True when a key press is meant for the editor: not while the pointer is locked in the 3D view, not
 * while any dialog is open, and only with the focus inside the editor or on the page itself.
 */
export function keysBelongToEditor(target: EventTarget | null, editor: HTMLElement | null): boolean {
  if (document.pointerLockElement || document.querySelector('[role="dialog"]')) return false;
  if (!(target instanceof Node) || target === document.body || target === document.documentElement) return true;
  return !!editor && editor.contains(target);
}

/** The editor action a key press stands for, or null; the one place the editor's shortcuts are read. */
export function keyAction(event: KeyPress): KeyAction | null {
  const key = event.key.toLowerCase();
  if (event.ctrlKey || event.metaKey) {
    if (event.altKey) return null;
    if (key === "s" && !event.shiftKey) return "save";
    if (key === "z") return event.shiftKey ? "redo" : "undo";
    return null;
  }
  if (event.altKey) return null;
  if (key === "escape") return "escape";
  if (key === "delete" || key === "backspace") return "delete";
  if (event.key === "?") return "help";
  if (event.shiftKey) return null;
  const tool = (Object.keys(TOOL_KEYS) as Tool[]).find((t) => TOOL_KEYS[t].toLowerCase() === key);
  if (tool) return { tool };
  const height = (Object.keys(HEIGHT_KEYS) as Height[]).find((h) => HEIGHT_KEYS[h].toLowerCase() === key);
  return height ? { height } : null;
}

/** "Cmd" on a Mac, else "Ctrl", for text that names the key. */
export function modifierName(): string {
  const mac = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);
  return mac ? "Cmd" : "Ctrl";
}

/** The list the shortcuts dialog shows. */
export function shortcutList(mod: string): { keys: string; action: string }[] {
  return [
    { keys: "V / W / C", action: "Select / Wall / Cover" },
    { keys: "L / F", action: "Low / Full for Wall or Cover (from another tool: Cover)" },
    { keys: "A / B / X", action: "Place or move spawn A / spawn B / objective X" },
    { keys: "E", action: "Erase" },
    { keys: "Delete (or Backspace)", action: "Delete the selected item" },
    { keys: `${mod} + Z / ${mod} + Shift + Z`, action: "Undo / Redo" },
    { keys: "Space + drag, scroll", action: "Pan, zoom" },
    { keys: "Esc", action: "Cancel the current shape; with nothing in progress, deselect" },
    { keys: `${mod} + S`, action: "Save and re-check" },
    { keys: "?", action: "Show this list" },
  ];
}
