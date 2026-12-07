import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import type { ShowcaseBundle } from "@/lib/showcase/bundle";

/** The saved-run bundles, one folder each; read at build time only. */
export const BUNDLES_DIR = path.join(process.cwd(), "showcase", "bundles");

/** Every bundle, sorted by folder name. */
export function loadBundles(dir = BUNDLES_DIR): ShowcaseBundle[] {
  return readdirSync(dir, { withFileTypes: true })
    .filter((entry) => entry.isDirectory())
    .map((entry) => entry.name)
    .sort()
    .map((name) => JSON.parse(readFileSync(path.join(dir, name, "bundle.json"), "utf8")) as ShowcaseBundle);
}
