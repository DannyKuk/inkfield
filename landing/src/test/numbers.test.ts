import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { evalCards, facts, misses } from "../content.ts";

const root = resolve(import.meta.dirname, "../../..");
const read = (p: string) => readFileSync(resolve(root, p), "utf8");
const flat = (s: string) => s.replace(/\s+/g, " ").toLowerCase();

const numbersIn = (s: string) => s.match(/\d[\d,.]*\d|\d/g) ?? [];

describe("numbers on the page come from the docs", () => {
  const overview = flat(read("docs/evals/overview.md"));

  it("every eval card claim is a sentence in the evals overview", () => {
    for (const card of evalCards) {
      for (const claim of card.claims) expect(overview, claim).toContain(flat(claim));
    }
    for (const claim of misses.claims) expect(overview, claim).toContain(flat(claim));
  });

  it("every number a card or the misses line shows is in one of its claims", () => {
    const shown = [
      ...evalCards.map((c) => ({ text: `${c.figure} ${c.label}`, claims: c.claims.join(" ") })),
      { text: misses.text, claims: misses.claims.join(" ") },
    ];
    for (const { text, claims } of shown) {
      for (const n of numbersIn(text)) expect(numbersIn(claims), `${n} in "${text}"`).toContain(n);
    }
  });

  it("every fact is a sentence in its source doc", () => {
    for (const [name, fact] of Object.entries(facts)) {
      const doc = flat(read(fact.source));
      for (const claim of fact.claims) expect(doc, `${name}: ${claim}`).toContain(flat(claim));
      const inClaims = fact.claims.flatMap(numbersIn);
      expect(inClaims, name).toContain(fact.text);
    }
  });

  it("the report each card links to exists", () => {
    for (const card of evalCards) expect(() => read(`docs/evals/${card.report}`), card.report).not.toThrow();
  });

  it("the page template has no number of its own", () => {
    const html = readFileSync(resolve(import.meta.dirname, "../../index.html"), "utf8");
    const text = html
      .replace(/<!--[\s\S]*?-->/g, "")
      .replace(/<(script|style)[\s\S]*?<\/\1>/g, "")
      .replace(/<[^>]*>/g, " ")
      .replace(/\{\{\w+\}\}/g, " ");
    const allowed = new Set(["01", "02", "03", "04", "05", "3", "3D"]);
    const found = (text.match(/\w*\d\w*/g) ?? []).filter((t) => !allowed.has(t));
    expect(found).toEqual([]);
  });
});
