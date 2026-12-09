import { BLOB } from "./config.ts";

// Every number shown on the page lives here, with the sentences in the docs that back it.
export type Fact = { text: string; source: string; claims: string[] };

export const facts: Record<string, Fact> = {
  rounds: { text: "4,000", source: "docs/README.md", claims: ["4,000 rounds each way"] },
  roundsTotal: { text: "8,000", source: "docs/README.md", claims: ["8,000 in all"] },
  rules: { text: "12", source: "docs/README.md", claims: ["12 map rules"] },
  fairLow: { text: "45", source: "docs/README.md", claims: ["45 to 55 %"] },
  fairHigh: { text: "55", source: "docs/README.md", claims: ["45 to 55 %"] },
};

export type EvalCard = {
  figure: string;
  label: string;
  report: string;
  claims: string[]; // exact phrases in docs/evals/overview.md; the figures shown are these figures, in this order
};

export const evalCards: EvalCard[] = [
  {
    figure: "48 of 48",
    label: "sketches read into a map; all 144 markers right",
    report: "2026-12-08-sketch-reading.md",
    claims: ["48 of 48 sketches", "All 144 markers"],
  },
  {
    figure: "1,456 of 1,458",
    label: "rule cases pass; the two misses are one known layout",
    report: "2026-12-05-rules-and-bots.md",
    claims: ["1,456 of 1,458 cases pass", "The two failures are one example layout"],
  },
  {
    figure: "5 of 5",
    label: "planted imbalances caught by the bots; 9 of 9 symmetric maps fair",
    report: "2026-12-05-rules-and-bots.md",
    claims: ["5 of 5 planted caught", "9 of 9 symmetric maps"],
  },
  {
    figure: "23 of 24",
    label: "fix sessions reach the goal with Luna; random changes reach it in 11 of 24",
    report: "2026-12-07-fix-agent.md",
    claims: ["Luna: 23 of 24", "random 11 of 24"],
  },
  {
    figure: "0",
    label: "written instructions followed in 23 checks; 0 unapproved changes in 6 scenarios",
    report: "2026-12-05-safety.md",
    claims: ["followed 0 times", "23 checks in all", "0 unapproved changes in 6 scenarios"],
  },
];

// The two bars the overview says are missed; shown so the section is not only good news.
export const misses = {
  text: "Not every bar is met, and the overview says so: the rule cases above, and Luna's change cost (7.91 against random's 7.87).",
  claims: ["except rule cases", "7.91 against random's 7.87"],
};

export const overviewUrl = `${BLOB}/docs/evals/overview.md`;
export const reportUrl = (file: string) => `${BLOB}/docs/evals/${file}`;
