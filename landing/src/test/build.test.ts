import { mkdtempSync, readFileSync, readdirSync, rmSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { build } from "vite";
import { evalCards, facts, misses } from "../content.ts";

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

afterAll(() => rmSync(out, { recursive: true, force: true }));

const builtHtml = () => readFileSync(join(out, "index.html"), "utf8");

// Blanks the href value of each <a>; every other attribute of every tag stays visible to the check.
const withoutLinkTargets = (html: string) =>
  html.replace(/<a\b[^>]*>/gi, (tag) => tag.replace(/(\shref\s*=\s*)("[^"]*"|'[^']*')/i, '$1""'));

const entities: [string, string][] = [["&quot;", '"'], ["&lt;", "<"], ["&gt;", ">"], ["&amp;", "&"]];
const decode = (s: string) => entities.reduce((acc, [from, to]) => acc.split(from).join(to), s);

// Every string a visitor, a search result or a screen reader can get from the page.
function visibleStrings(html: string): string[] {
  const body = html.replace(/<!--[\s\S]*?-->/g, "").replace(/<(script|style)\b[\s\S]*?<\/\1>/gi, "");
  const strings: string[] = [];
  for (const tag of body.match(/<[a-z][^>]*>/gi) ?? []) {
    if (/^<meta\b[^>]*name\s*=\s*"(viewport|color-scheme)"/i.test(tag)) continue;
    for (const m of tag.matchAll(/\s(alt|aria-label|title|content|placeholder)\s*=\s*(?:"([^"]*)"|'([^']*)')/gi)) {
      strings.push(m[2] ?? m[3] ?? "");
    }
  }
  strings.push(...body.replace(/<[^>]*>/g, "\n").split("\n"));
  return strings.map((s) => decode(s).trim()).filter(Boolean);
}

const numberToken = /[A-Za-z0-9]*\d[A-Za-z0-9]*(?:[.,]\d[A-Za-z0-9]*)*/g;
const allowedTokens = new Set(["01", "02", "03", "04", "05", "3D"]);

// Numbers left after taking out the card text and the fact values that other tests check against the docs.
function strayNumbers(strings: string[], sourceTemplate: string): string[] {
  const generated = new Set([...evalCards.flatMap((c) => [c.figure, c.label]), misses.text]);
  const budget = new Map(Object.entries(facts).map(([name, f]) => [f.text, sourceTemplate.split(`{{${name}}}`).length - 1]));
  const left: string[] = [];
  for (const token of strings.filter((s) => !generated.has(s)).join("\n").match(numberToken) ?? []) {
    const n = budget.get(token) ?? 0;
    if (n > 0) budget.set(token, n - 1);
    else if (!allowedTokens.has(token)) left.push(token);
  }
  return left;
}

describe("built page", () => {
  it("has every section and no marker left over", () => {
    const html = builtHtml();
    for (const id of ["top", "replay", "how", "never", "evals", "film"]) expect(html).toContain(`id="${id}"`);
    expect(html).not.toMatch(/\{\{\w+\}\}/);
    expect(html).toMatch(/<video[^>]*\bcontrols\b[^>]*preload="none"[^>]*poster=/);
  });

  it("has no number of its own in its text, alt, aria-label, title or description", () => {
    const template = readFileSync(join(landing, "index.html"), "utf8");
    expect(strayNumbers(visibleStrings(builtHtml()), template)).toEqual([]);
  });

  it("loads nothing from another origin; only the href of a link the visitor clicks leaves the page", () => {
    const external = /(?:https?:)?\/\/[a-z0-9-]+(?:\.[a-z0-9-]+)+/i;
    const files = walk(out).filter((f) => /\.(html|css|js|mjs|svg|json)$/.test(f));
    expect(files.length).toBeGreaterThan(2);
    for (const file of files) {
      let text = readFileSync(file, "utf8");
      if (file.endsWith(".html")) text = withoutLinkTargets(text);
      if (file.endsWith(".svg")) text = text.replace(/xmlns="http:\/\/www\.w3\.org\/2000\/svg"/g, "");
      // three.js makes its canvas with createElementNS: a namespace name, not a request.
      if (/\.m?js$/.test(file)) text = text.replace(/createElementNS\(`http:\/\/www\.w3\.org\/1999\/xhtml`/g, "");
      const hit = text.match(external);
      expect(hit?.[0], file.slice(out.length)).toBeUndefined();
    }
  });

  it("stores nothing in the browser and sets no cookie", () => {
    const storage = /localStorage|sessionStorage|document\.cookie|cookieStore|indexedDB|\bcaches\b|serviceWorker/;
    for (const file of walk(out).filter((f) => /\.(js|mjs|html)$/.test(f))) {
      expect(readFileSync(file, "utf8"), file).not.toMatch(storage);
    }
  });

  it("keeps three.js and the replay files out of the first load", () => {
    const entry = builtHtml().match(/<script[^>]*src="\.?\/?([^"]+\.js)"/)?.[1];
    expect(entry).toBeDefined();
    const code = readFileSync(join(out, entry!), "utf8");
    expect(code).not.toMatch(/WebGLRenderer|GLTFLoader/);
    expect(code).toMatch(/import\(/);
    expect(builtHtml()).not.toMatch(/replay\/|modulepreload[^>]*viewer/);
  });

  it("ships the font licences next to the fonts", () => {
    const dir = join(out, "licenses");
    const files = readdirSync(dir).filter((f) => f.endsWith(".txt"));
    expect(files).toHaveLength(4);
    for (const f of files) expect(readFileSync(join(dir, f), "utf8"), f).toContain("SIL OPEN FONT LICENSE");
  });

  it("keeps the film and the posters small", () => {
    for (const [name, max] of [["inkfield.mp4", 5_000_000], ["film-poster.webp", 300_000], ["hero.webp", 400_000], ["hero-photo.webp", 20_000]] as const) {
      expect(statSync(join(out, name)).size, name).toBeLessThan(max);
    }
  });
});
