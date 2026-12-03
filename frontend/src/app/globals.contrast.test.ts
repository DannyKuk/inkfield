import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, test } from "vitest";
import { MARKERS } from "@/components/map-shapes";
import { KILL_OPACITY, killOpacity } from "@/lib/map-2d";

type Oklch = [number, number, number];
type Rgb = [number, number, number];

const css = readFileSync(path.join(__dirname, "globals.css"), "utf8");

// Tokens are written as hex or oklch; both come back as 8-bit sRGB.
function tokens(selector: string): Record<string, Rgb> {
  const start = css.indexOf(`${selector} {`);
  const body = css.slice(start, css.indexOf("}", start));
  const out: Record<string, Rgb> = {};
  for (const m of body.matchAll(/--([a-z-]+):\s*#([0-9a-f]{6});/g)) {
    out[m[1]] = [0, 2, 4].map((i) => parseInt(m[2].slice(i, i + 2), 16)) as Rgb;
  }
  for (const m of body.matchAll(/--([a-z-]+):\s*oklch\(([\d.]+)\s+([\d.]+)\s+([\d.]+)\)/g)) {
    out[m[1]] = toRgb([Number(m[2]), Number(m[3]), Number(m[4])]);
  }
  return out;
}

// Gamma-encoded and rounded to 8 bits like a browser; out-of-gamut colours are clipped.
function toRgb([L, C, h]: Oklch): Rgb {
  const a = C * Math.cos((h * Math.PI) / 180);
  const b = C * Math.sin((h * Math.PI) / 180);
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
  const linear = [
    4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
  ].map((x) => Math.min(1, Math.max(0, x)));
  return linear.map((x) => Math.round((x <= 0.0031308 ? 12.92 * x : 1.055 * x ** (1 / 2.4) - 0.055) * 255)) as Rgb;
}

function luminance(rgb: Rgb): number {
  const [r, g, bl] = rgb.map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
}

function ratio(a: Rgb, b: Rgb): number {
  const [x, y] = [luminance(a), luminance(b)];
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
}

// `top` at `alpha` over `bottom`, mixed in encoded sRGB like a browser composites.
const over = (top: Rgb, bottom: Rgb, alpha: number): Rgb => top.map((v, i) => Math.round(v * alpha + bottom[i] * (1 - alpha))) as Rgb;

// Text needs 4.5; marks and edges that are not text need 3.
const pairs: [string, string, number][] = [
  ["foreground", "background", 4.5],
  ["foreground", "card", 4.5],
  ["foreground", "muted", 4.5],
  ["foreground", "accent", 4.5], // hover and pressed states
  ["popover-foreground", "popover", 4.5], // dialog text
  ["card", "foreground", 4.5], // tooltip
  ["muted-foreground", "background", 4.5],
  ["muted-foreground", "card", 4.5],
  ["muted-foreground", "muted", 4.5],
  ["muted-foreground", "accent", 4.5],
  ["primary-foreground", "primary", 4.5],
  ["primary", "background", 4.5], // links and handwritten notes
  ["primary", "card", 4.5],
  ["secondary-foreground", "secondary", 4.5],
  ["accent-foreground", "accent", 4.5],
  ["destructive", "background", 4.5],
  ["destructive", "card", 4.5],
  ["destructive", "tint-must", 4.5],
  ["foreground", "tint-must", 4.5],
  ["muted-foreground", "tint-must", 4.5],
  ["foreground", "tint-should", 4.5],
  ["muted-foreground", "tint-should", 4.5],
  ["ok", "card", 4.5],
  ["ok", "background", 4.5],
  ["primary", "accent", 4.5], // a selected choice
  ["ring", "background", 3],
  ["ring", "card", 3],
  ["foreground", "grid-strong", 3], // progress indicator on its track
  ["should", "background", 3],
  ["should", "card", 3],
  ["should", "tint-should", 3],
];

for (const [name, selector] of [["light", ":root"], ["dark", ".dark"]] as const) {
  test(`${name} tokens meet WCAG AA`, () => {
    const t = tokens(selector);
    for (const [fg, bg, min] of pairs) {
      expect(t[fg], `--${fg} missing`).toBeDefined();
      expect(t[bg], `--${bg} missing`).toBeDefined();
      expect(ratio(t[fg], t[bg]), `${fg} on ${bg}`).toBeGreaterThanOrEqual(min);
    }
  });
}

// The map's own layers. Tailwind's palette shades the markers use, as oklch.
const palette: Record<string, Oklch> = {
  "sky-700": [0.5, 0.134, 242.749],
  "sky-500": [0.685, 0.169, 237.323],
  "orange-700": [0.553, 0.195, 38.402],
  "orange-500": [0.705, 0.213, 47.604],
  "emerald-700": [0.508, 0.118, 165.612],
  "emerald-500": [0.696, 0.17, 162.48],
};

for (const [name, selector, dark] of [["light", ":root", false], ["dark", ".dark", true]] as const) {
  test(`${name} map layers keep 3:1 against the walls and the map`, () => {
    const t = tokens(selector);
    const mapBackground = t.card; // the plan is drawn on the sheet itself
    const wall = t.foreground;
    const busiest = over(t.zone, mapBackground, killOpacity(1));
    expect(killOpacity(1)).toBe(KILL_OPACITY.max);
    expect(ratio(wall, busiest), "wall over the busiest kill zone").toBeGreaterThanOrEqual(3);
    expect(ratio(t.zone, mapBackground), "zone on the map").toBeGreaterThanOrEqual(3);
    expect(ratio(t.should, mapBackground), "should mark on the map").toBeGreaterThanOrEqual(3);
    for (const [other, label] of [[wall, "wall ink"], [mapBackground, "map"], [t.background, "page"]] as const) {
      expect(ratio(t.change, other), `change highlight on the ${label}`).toBeGreaterThanOrEqual(3);
    }
    // A failed rule is a coloured ring; the letter on each marker is read as text.
    expect(ratio(t.destructive, mapBackground), "must ring on the map").toBeGreaterThanOrEqual(3);
    for (const { name: marker, fill } of MARKERS) {
      const shade = fill.split(" ").find((c) => c.startsWith(dark ? "dark:fill-" : "fill-"))?.replace(/^(dark:)?fill-/, "");
      expect(palette[shade ?? ""], `${marker} fill ${shade} is not in the test palette`).toBeDefined();
      expect(ratio(t["on-mark"], toRgb(palette[shade!])), `letter on ${marker}`).toBeGreaterThanOrEqual(4.5);
    }
  });
}
