import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";
import { renderTemplate } from "./src/template.ts";

const template = (): Plugin => ({
  name: "landing-template",
  transformIndexHtml: { order: "pre", handler: renderTemplate },
});

export default defineConfig({
  base: "./",
  plugins: [template()],
  build: { outDir: "dist", emptyOutDir: true, assetsInlineLimit: 0 },
  test: { include: ["src/**/*.test.ts"], testTimeout: 60_000 },
});
