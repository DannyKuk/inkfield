import { resolve } from "node:path";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";
import { renderTemplate } from "./src/template.ts";

const template = (): Plugin => ({
  name: "landing-template",
  // The evals page is a generated copy with no markers; its text may hold {{ }} of its own.
  transformIndexHtml: { order: "pre", handler: (html, ctx) => (ctx.path.startsWith("/evals/") ? html : renderTemplate(html)) },
});

// three.js tests URLs with regex literals like /^https?:\/\//; written \/{2} they match the same and don't read as a link.
const plainSlashes = (): Plugin => ({
  name: "landing-plain-slashes",
  generateBundle(_, bundle) {
    for (const chunk of Object.values(bundle)) {
      if (chunk.type !== "chunk") continue;
      chunk.code = chunk.code.replaceAll("https?:\\/\\//", "https?:\\/{2}/").replaceAll("(https?:)?\\/\\//", "(https?:)?\\/{2}/");
    }
  },
});

export default defineConfig({
  base: "./",
  plugins: [template(), plainSlashes()],
  // The replay's three.js chunk is about 700 kB; it loads only when the panel comes near.
  build: {
    outDir: "dist",
    emptyOutDir: true,
    assetsInlineLimit: 0,
    chunkSizeWarningLimit: 800,
    rollupOptions: { input: { main: resolve(import.meta.dirname, "index.html"), evals: resolve(import.meta.dirname, "evals/index.html") } },
  },
  test: { include: ["src/**/*.test.ts"], testTimeout: 60_000 },
});
