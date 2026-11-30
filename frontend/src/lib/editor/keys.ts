export type KeyAction = "save";

type KeyPress = Pick<KeyboardEvent, "key" | "ctrlKey" | "metaKey" | "shiftKey" | "altKey">;

const TYPED = new Set(["text", "search", "email", "url", "tel", "password", "number", ""]);

/** True while the focus is where letters are typed, so a shortcut must leave the key alone. */
export function isTyping(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable || target instanceof HTMLTextAreaElement) return true;
  return target instanceof HTMLInputElement && TYPED.has(target.type);
}

/** The editor action a key press stands for, or null; the one place the editor's shortcuts are read. */
export function keyAction(event: KeyPress): KeyAction | null {
  const command = event.ctrlKey || event.metaKey;
  if (command && !event.shiftKey && !event.altKey && event.key.toLowerCase() === "s") return "save";
  return null;
}
