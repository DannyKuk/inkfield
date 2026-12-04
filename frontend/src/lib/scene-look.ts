/** How a theme's scene is lit and set in the viewer: sky, ground, lights, floor. Unknown themes get a plain look from their sky colour. */

export type FloorKind = "concrete" | "sand" | "plain";

export interface SceneLook {
  skyTop: string;
  skyHorizon: string;
  /** The ground beyond the floor, fading into the horizon. */
  ground: string;
  /** The floor slab's base colour; the texture varies it. */
  floor: string;
  floorKind: FloorKind;
  hemi: { sky: string; ground: string; intensity: number };
  sun: { color: string; intensity: number; from: [number, number, number] };
  /** Strength of the reflected room light that gives metal something to show. */
  env: number;
}

interface Pair {
  light: SceneLook;
  dark: SceneLook;
}

const LOOKS: Record<string, Pair> = {
  industrial: {
    light: {
      skyTop: "#6f93bd",
      skyHorizon: "#d5dde6",
      ground: "#4a4e55",
      floor: "#80838a",
      floorKind: "concrete",
      hemi: { sky: "#e4ecf6", ground: "#7d766a", intensity: 0.55 },
      sun: { color: "#fff1dc", intensity: 1.9, from: [0.45, 0.8, 0.4] },
      env: 0.5,
    },
    dark: {
      skyTop: "#070b17",
      skyHorizon: "#26354d",
      ground: "#1a1e26",
      floor: "#6a6d75",
      floorKind: "concrete",
      hemi: { sky: "#5f78a6", ground: "#2a2a30", intensity: 0.5 },
      sun: { color: "#a9bdf0", intensity: 0.8, from: [0.5, 0.75, 0.3] },
      env: 0.3,
    },
  },
  desert: {
    light: {
      skyTop: "#5c9ad6",
      skyHorizon: "#f7dcb0",
      ground: "#d4b784",
      floor: "#c9a574",
      floorKind: "sand",
      hemi: { sky: "#fff0d8", ground: "#b08a5a", intensity: 0.5 },
      sun: { color: "#ffd6a0", intensity: 2.2, from: [0.75, 0.5, 0.45] },
      env: 0.45,
    },
    dark: {
      skyTop: "#0a0d24",
      skyHorizon: "#4b3254",
      ground: "#3a2d33",
      floor: "#a98b66",
      floorKind: "sand",
      hemi: { sky: "#7565a0", ground: "#3a2a28", intensity: 0.5 },
      sun: { color: "#ff9a64", intensity: 1.2, from: [0.8, 0.28, 0.5] },
      env: 0.3,
    },
  },
};

function channels(hex: string): [number, number, number] {
  const n = parseInt(hex.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

/** `a` moved `share` (0 to 1) of the way to `b`; both `#rrggbb`. */
export function mixHex(a: string, b: string, share: number): string {
  const [ca, cb] = [channels(a), channels(b)];
  const out = ca.map((c, i) => Math.round(c + (cb[i] - c) * share));
  return "#" + out.map((c) => c.toString(16).padStart(2, "0")).join("");
}

/** A plain look for a theme without one of its own: its sky colour at the horizon, darker overhead. */
function fallback(sky: string, dark: boolean): SceneLook {
  const horizon = dark ? mixHex(sky, "#000000", 0.7) : sky;
  return {
    skyTop: mixHex(horizon, dark ? "#000000" : "#4a6a96", dark ? 0.5 : 0.4),
    skyHorizon: horizon,
    ground: mixHex(horizon, "#000000", 0.45),
    floor: dark ? "#6a6a6a" : "#8a8a8a",
    floorKind: "plain",
    hemi: { sky: "#ffffff", ground: "#8c8c8c", intensity: dark ? 0.6 : 0.9 },
    sun: { color: dark ? "#b4c4ee" : "#ffffff", intensity: dark ? 1 : 1.6, from: [0.4, 0.8, 0.6] },
    env: dark ? 0.25 : 0.4,
  };
}

/** The look of `theme` in light or dark mode; `sky` (hex from the scene stage) colours a theme this file doesn't know. */
export function sceneLook(theme: string, dark: boolean, sky: string | null): SceneLook {
  const known = LOOKS[theme];
  if (known) return dark ? known.dark : known.light;
  return fallback(sky ?? "#d4d8dd", dark);
}
