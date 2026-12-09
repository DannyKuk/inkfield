import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { evalsCopy } from "../src/evals-copy.ts";

const landing = resolve(import.meta.dirname, "..");
const source = readFileSync(resolve(landing, "../docs/evals/index.html"), "utf8");
writeFileSync(resolve(landing, "evals/index.html"), evalsCopy(source));
console.log("landing/evals/index.html is up to date with docs/evals/index.html");
