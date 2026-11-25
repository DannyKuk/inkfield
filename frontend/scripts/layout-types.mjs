// Generates src/lib/layout/types.ts from docs/layout.schema.json.
// Run: npm run gen:layout-types. A test fails if the committed file is stale.
import { readFile, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { compile } from "json-schema-to-typescript";

export const SCHEMA_PATH = new URL("../../docs/layout.schema.json", import.meta.url);
export const OUTPUT_PATH = new URL("../src/lib/layout/types.ts", import.meta.url);

// The generator reads tuples as draft-07 `items: [...]`, not 2020-12 `prefixItems`,
// and would name every field's type after its title ("A", "SizeM"): adjust both.
function simplify(node) {
  if (Array.isArray(node)) return node.forEach(simplify);
  if (node === null || typeof node !== "object") return;
  if (Array.isArray(node.prefixItems)) {
    node.items = node.prefixItems;
    delete node.prefixItems;
  }
  // Only the string annotation: a property named "title" holds an object.
  if (typeof node.title === "string") delete node.title;
  Object.values(node).forEach(simplify);
}

export async function generate(schema) {
  schema ??= JSON.parse(await readFile(SCHEMA_PATH, "utf8"));
  simplify(schema);
  return compile(schema, "Layout", {
    additionalProperties: false,
    bannerComment:
      "/* Generated from docs/layout.schema.json by `npm run gen:layout-types`. Do not edit. */",
  });
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  await writeFile(OUTPUT_PATH, await generate());
}
