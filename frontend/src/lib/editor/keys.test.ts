import { expect, test } from "vitest";
import { HEIGHT_KEYS, keyAction, shortcutList, TOOL_KEYS } from "./keys";

const key = (k: string, mods: Partial<Record<"ctrlKey" | "metaKey" | "shiftKey" | "altKey", boolean>> = {}) =>
  keyAction({ key: k, ctrlKey: false, metaKey: false, shiftKey: false, altKey: false, ...mods });

test("each tool has its letter, upper or lower case", () => {
  for (const [tool, letter] of Object.entries(TOOL_KEYS)) {
    expect(key(letter)).toEqual({ tool });
    expect(key(letter.toLowerCase())).toEqual({ tool });
  }
});

test("L and F pick Low and Full, C picks Cover", () => {
  expect(key("c")).toEqual({ tool: "cover" });
  for (const [height, letter] of Object.entries(HEIGHT_KEYS)) {
    expect(key(letter)).toEqual({ height });
    expect(key(letter.toLowerCase())).toEqual({ height });
  }
  expect(key("l", { shiftKey: true })).toBeNull();
});

test("Ctrl or Cmd with Z is undo, with Shift redo; with S it is save", () => {
  expect(key("z", { ctrlKey: true })).toBe("undo");
  expect(key("z", { metaKey: true })).toBe("undo");
  expect(key("Z", { metaKey: true, shiftKey: true })).toBe("redo");
  expect(key("s", { ctrlKey: true })).toBe("save");
  expect(key("S", { metaKey: true })).toBe("save");
  expect(key("s", { ctrlKey: true, shiftKey: true })).toBeNull();
});

test("Delete, Backspace, Esc and ?", () => {
  expect(key("Delete")).toBe("delete");
  expect(key("Backspace")).toBe("delete");
  expect(key("Escape")).toBe("escape");
  expect(key("?", { shiftKey: true })).toBe("help");
});

test("a letter with Ctrl, Cmd, Alt or Shift is not a tool key, and other keys are none", () => {
  for (const mods of [{ ctrlKey: true }, { metaKey: true }, { altKey: true }, { shiftKey: true }]) {
    expect(key("w", mods)).toBeNull();
  }
  expect(key("q")).toBeNull();
  expect(key(" ")).toBeNull(); // Space is the canvas's pan key
});

test("the list names the platform's key and every action once", () => {
  const list = shortcutList("Cmd");
  expect(list.find((row) => row.action === "Undo / Redo")?.keys).toBe("Cmd + Z / Cmd + Shift + Z");
  expect(list.map((row) => row.action)).toContain("Save and re-check");
  expect(list.map((row) => row.keys)).toContain("Delete (or Backspace)");
  expect(new Set(list.map((row) => row.keys)).size).toBe(list.length);
});
