import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { evalsCopy } from "../evals-copy.ts";

const landing = resolve(import.meta.dirname, "../..");
const source = readFileSync(resolve(landing, "../docs/evals/index.html"), "utf8");

describe("evals page copy", () => {
  it("is what the sync would write from docs/evals/index.html (run npm run sync-evals in landing/)", () => {
    expect(readFileSync(resolve(landing, "evals/index.html"), "utf8")).toBe(evalsCopy(source));
  });

  it("uses the landing's fonts, links back, opens the GitHub reports in a new tab, and keeps the rest of the page", () => {
    const copy = evalsCopy(source);
    expect(copy).not.toContain("googleapis");
    expect(copy).toContain('href="../src/fonts.css"');
    expect(copy).toContain('<a href="../">');
    expect(copy).toContain('<a href="${esc(m.href)}" target="_blank" rel="noopener">');
    expect(copy).toContain("const D=");
  });

  it("fails loudly when the source page changes shape", () => {
    expect(() => evalsCopy(source.replace("fonts.googleapis.com", "fonts.example.org"))).toThrow(/font links/);
  });
});
