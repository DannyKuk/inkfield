import { beforeEach, expect, test, vi } from "vitest";
import { themeInitScript } from "./theme";

function run({ stored, systemDark, storageThrows = false }: { stored?: string; systemDark: boolean; storageThrows?: boolean }) {
  vi.stubGlobal("localStorage", {
    getItem: () => {
      if (storageThrows) throw new Error("blocked");
      return stored ?? null;
    },
  });
  vi.stubGlobal("matchMedia", () => ({ matches: systemDark }));
  new Function(themeInitScript)();
  return document.documentElement.classList.contains("dark");
}

beforeEach(() => {
  document.documentElement.classList.remove("dark");
  vi.unstubAllGlobals();
});

test("a saved choice wins over the system setting", () => {
  expect(run({ stored: "light", systemDark: true })).toBe(false);
  expect(run({ stored: "dark", systemDark: false })).toBe(true);
});

test("an invalid saved value falls back to the system setting", () => {
  expect(run({ stored: "purple", systemDark: true })).toBe(true);
  expect(run({ stored: "purple", systemDark: false })).toBe(false);
});

test("blocked storage still falls back to the system setting", () => {
  expect(run({ storageThrows: true, systemDark: true })).toBe(true);
  expect(run({ storageThrows: true, systemDark: false })).toBe(false);
});
