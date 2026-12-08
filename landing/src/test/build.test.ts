import { mkdtempSync, readFileSync, readdirSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { beforeAll, describe, expect, it } from "vitest";
import { build } from "vite";

const landing = resolve(import.meta.dirname, "../..");
const out = mkdtempSync(join(tmpdir(), "landing-dist-"));

const walk = (dir: string): string[] =>
  readdirSync(dir).flatMap((f) => {
    const p = join(dir, f);
    return statSync(p).isDirectory() ? walk(p) : [p];
  });

beforeAll(async () => {
  await build({ root: landing, logLevel: "silent", build: { outDir: out, emptyOutDir: true } });
}, 120_000);

describe("built page", () => {
  it("has every section and no marker left over", () => {
    const html = readFileSync(join(out, "index.html"), "utf8");
    for (const id of ["top", "replay", "how", "never", "evals", "film"]) expect(html).toContain(`id="${id}"`);
    expect(html).not.toMatch(/\{\{\w+\}\}/);
    expect(html).toMatch(/<video[^>]*\bcontrols\b[^>]*preload="none"[^>]*poster=/);
  });

  it("loads nothing from another origin; only links the visitor clicks leave the page", () => {
    const external = /(?:https?:)?\/\/[a-z0-9-]+(?:\.[a-z0-9-]+)+/i;
    const files = walk(out).filter((f) => /\.(html|css|js|mjs|svg|json)$/.test(f));
    expect(files.length).toBeGreaterThan(2);
    for (const file of files) {
      let text = readFileSync(file, "utf8");
      if (file.endsWith(".html")) text = text.replace(/<a\s[^>]*href="[^"]*"[^>]*>/g, "");
      if (file.endsWith(".svg")) text = text.replace(/xmlns="http:\/\/www\.w3\.org\/2000\/svg"/g, "");
      const hit = text.match(external);
      expect(hit?.[0], file.slice(out.length)).toBeUndefined();
    }
  });

  it("stores nothing in the browser and sets no cookie", () => {
    for (const file of walk(out).filter((f) => /\.(js|mjs|html)$/.test(f))) {
      const text = readFileSync(file, "utf8");
      expect(text, file).not.toMatch(/localStorage|sessionStorage|document\.cookie|indexedDB/);
    }
  });

  it("keeps the film and the posters small", () => {
    for (const [name, max] of [["inkfield.mp4", 5_000_000], ["film-poster.webp", 300_000], ["hero.webp", 400_000]] as const) {
      expect(statSync(join(out, name)).size, name).toBeLessThan(max);
    }
  });
});
