// @vitest-environment node
import { readFileSync } from "node:fs";
import Ajv2020 from "ajv/dist/2020";
import { describe, expect, test } from "vitest";
import { generate, OUTPUT_PATH, SCHEMA_PATH } from "../../../scripts/layout-types.mjs";
import type { Layout } from "./types";

const FIXTURES = new URL("../../../../backend/tests/fixtures/", import.meta.url);
const schema = JSON.parse(readFileSync(SCHEMA_PATH, "utf8"));
const validate = new Ajv2020({ strict: false }).compile<Layout>(schema);

test("committed types match docs/layout.schema.json", async () => {
  expect(readFileSync(OUTPUT_PATH, "utf8")).toBe(await generate());
});

describe.each(["digital-sketch", "paper-sketch"])("%s fixture", (name) => {
  const data: unknown = JSON.parse(readFileSync(new URL(`${name}.layout.json`, FIXTURES), "utf8"));

  test("validates against the schema", () => {
    expect(validate(data), JSON.stringify(validate.errors)).toBe(true);
  });

  test("is typed as Layout", () => {
    if (!validate(data)) throw new Error("invalid");
    const layout: Layout = data;
    expect(layout.version).toBe(1);
    expect(layout.walls.length).toBeGreaterThan(0);
    expect(layout.markers.objective).toHaveLength(2);
  });
});

test("a property named title (or prefixItems) survives generation", async () => {
  const out = await generate({
    type: "object",
    title: "Thing",
    properties: { title: { type: "string" }, prefixItems: { type: "number" } },
    required: ["title", "prefixItems"],
  });
  expect(out).toMatch(/title: string;/);
  expect(out).toMatch(/prefixItems: number;/);
});

test("the schema rejects a bad layout", () => {
  expect(validate({ version: 2 })).toBe(false);
});
