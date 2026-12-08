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

  it("the figures a card shows are its claims' figures, in the same order", () => {
    const shown = [
      ...evalCards.map((c) => ({ text: `${c.figure} ${c.label}`, claims: c.claims.join(" ") })),
      { text: misses.text, claims: misses.claims.join(" ") },
    ];
    for (const { text, claims } of shown) expect(numbersIn(text), `"${text}"`).toEqual(numbersIn(claims));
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
});
