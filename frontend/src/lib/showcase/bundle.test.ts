import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, test } from "vitest";
import { bundleFiles, bundleProblems, glbJson, pngMetadata, scanStrings, type ShowcaseBundle } from "./bundle";
import { BUNDLES_DIR, loadBundles } from "./load";

const rules = (value: unknown) => scanStrings(value).map(({ rule }) => rule);

describe("scanStrings", () => {
  test.each([
    ["a macOS home path", "/Users/someone/runs/a.png", "absolute-path"],
    ["a Linux path", "/srv/runs/a.png", "absolute-path"],
    ["a home-relative path", "~/runs/a.png", "absolute-path"],
    ["a Windows path", "C:\\Users\\someone\\a.png", "absolute-path"],
    ["a path inside a sentence", "saved in /home/someone/runs", "absolute-path"],
    ["a file link", "file://somewhere/a.png", "absolute-path"],
    ["a temp path inside a sentence", "copied from /tmp/run/a.json", "absolute-path"],
    ["a private path inside a sentence", "saved at /private/var/folders/x", "absolute-path"],
    ["a home path after a colon", "sketch:/Users/x/a.png", "absolute-path"],
    ["a home path after dots", "see.../home/x", "absolute-path"],
    ["a root folder alone inside a sentence", "kept in /tmp", "absolute-path"],
    ["a Windows drive path inside a sentence", "saved at D:\\runs\\a.png", "absolute-path"],
    ["an API key", "sk-abcdefghijklmnopqrstuvwx", "key"],
    ["a GitHub token", "ghp_abcdefghijklmnopqrstuvwx", "key"],
    ["an email", "drawn by someone@example.com", "email"],
    ["a link", "see https://example.com", "link"],
  ])("flags %s", (_, text, rule) => {
    expect(rules({ note: text })).toEqual([rule]);
  });

  test.each([
    ["a relative file", "scenes/neon.glb"],
    ["a rule explanation", "An enemy from spawn B reaches a spot that sees spawn A in only 3.8 s (needs 5.0 s)."],
    ["a ratio", "1/2 of the rounds"],
    ["an approximate number", "~3 m"],
    ["an either-or", "left/right or up/down/diagonal"],
    ["a speed", "walks at 5 m/s, about 1/2 of a sprint"],
  ])("lets %s pass", (_, text) => {
    expect(rules({ note: text })).toEqual([]);
  });

  test("flags a field named like a secret or a person, wherever it sits", () => {
    expect(scanStrings({ steps: [{ api_key: 1 }], meta: { email: "x" } })).toEqual([
      { rule: "personal-field", where: "$.steps[0].api_key" },
      { rule: "personal-field", where: "$.meta.email" },
    ]);
  });
});

describe("bundleProblems", () => {
  const bundle = (over: Partial<ShowcaseBundle> = {}): ShowcaseBundle => ({
    ...loadBundles()[0],
    ...over,
  });

  test("names the sketch and every theme's glb and preview", () => {
    const scene = { layout_version: 1, theme: "neon", themes: [{ name: "neon", glb: "scenes/neon.glb", preview: "scenes/neon.png", sky: "#000000" }] };
    expect(bundleFiles(bundle({ sketch: "sketch.png", scene }))).toEqual(["sketch.png", "scenes/neon.glb", "scenes/neon.png"]);
  });

  test("refuses a file outside the bundle folder or one that is missing, naming the JSON path", () => {
    expect(bundleProblems(bundle({ sketch: "../secret.png" }), () => true)).toEqual([{ rule: "file-name", where: "$.sketch" }]);
    expect(bundleProblems(bundle({ sketch: "sketch.png" }), () => false)).toEqual([{ rule: "missing-file", where: "$.sketch" }]);
    const scene = { layout_version: 1, theme: "neon", themes: [{ name: "neon", glb: "/Users/x/neon.glb", preview: "scenes/neon.png", sky: "#000000" }] };
    expect(bundleProblems(bundle({ scene }), () => true)).toContainEqual({ rule: "file-name", where: "$.scene.themes[0].glb" });
  });

  test("never prints the bad value in any problem", () => {
    const secret = "/Users/x/secret-name.png";
    const scene = { layout_version: 1, theme: "neon", themes: [{ name: "neon", glb: secret, preview: "scenes/neon.png", sky: "#000000" }] };
    for (const problems of [bundleProblems(bundle({ sketch: secret, scene }), () => true), bundleProblems(bundle({ sketch: "gone.png" }), () => false)]) {
      expect(problems.length).toBeGreaterThan(0);
      expect(JSON.stringify(problems)).not.toMatch(/secret-name|Users|gone/);
    }
  });

  test("refuses an unknown format version", () => {
    expect(bundleProblems({ ...bundle(), version: 2 } as unknown as ShowcaseBundle, () => true)).toContainEqual({ rule: "format", where: "$.format" });
  });
});

test("every committed bundle may be published", () => {
  const bundles = loadBundles();
  expect(bundles.length).toBeGreaterThan(0);
  for (const bundle of bundles) {
    const dir = path.join(BUNDLES_DIR, bundle.id);
    expect(bundleProblems(bundle, (file) => existsSync(path.join(dir, file)))).toEqual([]);
    for (const file of bundleFiles(bundle).filter((name) => name.endsWith(".png"))) {
      expect(pngMetadata(readFileSync(path.join(dir, file)))).toEqual([]);
    }
  }
});

describe("pngMetadata", () => {
  const chunk = (type: string, data: Uint8Array) => {
    const out = new Uint8Array(12 + data.length);
    new DataView(out.buffer).setUint32(0, data.length);
    out.set(new TextEncoder().encode(type), 4);
    out.set(data, 8);
    return out;
  };
  const png = (...chunks: Uint8Array[]) => new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, ...chunks.flatMap((c) => [...c])]);

  test("finds text and EXIF chunks, and nothing in a clean image", () => {
    const text = chunk("tEXt", new TextEncoder().encode("Author\0someone"));
    expect(pngMetadata(png(chunk("IHDR", new Uint8Array(13)), text, chunk("IEND", new Uint8Array())))).toEqual(["tEXt"]);
    expect(pngMetadata(png(chunk("IHDR", new Uint8Array(13)), chunk("eXIf", new Uint8Array(4))))).toEqual(["eXIf"]);
    expect(pngMetadata(png(chunk("IHDR", new Uint8Array(13)), chunk("IEND", new Uint8Array())))).toEqual([]);
    expect(pngMetadata(new Uint8Array([1, 2, 3]))).toEqual(["not-png"]);
  });
});

test("glbJson reads the JSON chunk of a glb and refuses other files", () => {
  const json = new TextEncoder().encode(JSON.stringify({ asset: { version: "2.0" } }));
  const glb = new Uint8Array(20 + json.length);
  const view = new DataView(glb.buffer);
  view.setUint32(0, 0x46546c67, true);
  view.setUint32(4, 2, true);
  view.setUint32(8, glb.length, true);
  view.setUint32(12, json.length, true);
  view.setUint32(16, 0x4e4f534a, true);
  glb.set(json, 20);
  expect(glbJson(glb)).toEqual({ asset: { version: "2.0" } });
  expect(glbJson(new Uint8Array(24))).toBeNull();
});
