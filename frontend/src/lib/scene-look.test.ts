import { expect, test } from "vitest";
import { mixHex, sceneLook } from "./scene-look";

const luminance = (hex: string) => {
  const n = parseInt(hex.slice(1), 16);
  return 0.2126 * ((n >> 16) & 255) + 0.7152 * ((n >> 8) & 255) + 0.0722 * (n & 255);
};

test.each(["industrial", "desert"])("%s has its own look, and the sky follows dark mode", (theme) => {
  const light = sceneLook(theme, false, "#adbcce");
  const dark = sceneLook(theme, true, "#adbcce");
  expect(light.floorKind).not.toBe("plain");
  expect(dark.floorKind).toBe(light.floorKind);
  expect(luminance(dark.skyHorizon)).toBeLessThan(luminance(light.skyHorizon) / 2);
  expect(luminance(dark.skyTop)).toBeLessThan(luminance(light.skyTop) / 2);
  expect(dark.sun.intensity).toBeLessThan(light.sun.intensity);
});

test("the sky is darker overhead than at the horizon, in both modes", () => {
  for (const theme of ["industrial", "desert"])
    for (const dark of [false, true]) {
      const look = sceneLook(theme, dark, null);
      expect(luminance(look.skyTop)).toBeLessThan(luminance(look.skyHorizon));
    }
});

test("a theme without a look gets a plain one from its sky colour, in light and dark", () => {
  const light = sceneLook("sketch", false, "#c8d0d8");
  const dark = sceneLook("sketch", true, "#c8d0d8");
  expect(light.floorKind).toBe("plain");
  expect(light.skyHorizon).toBe("#c8d0d8");
  expect(luminance(dark.skyHorizon)).toBeLessThan(luminance(light.skyHorizon));
  expect(luminance(light.skyTop)).toBeLessThan(luminance(light.skyHorizon));
  expect(sceneLook("sketch", false, null).skyHorizon).toMatch(/^#[0-9a-f]{6}$/);
});

test("mixing colours moves each channel the given share of the way", () => {
  expect(mixHex("#000000", "#ffffff", 0.5)).toBe("#808080");
  expect(mixHex("#102030", "#102030", 0.7)).toBe("#102030");
});
