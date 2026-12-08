import type { Metadata } from "next";
import { existsSync } from "node:fs";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { EvalsPage } from "@/components/evals-page";

export const metadata: Metadata = { title: "Evals", robots: { index: false, follow: false } };

// Read at request time from the committed file, so the app cannot show a stale copy.
export const dynamic = "force-dynamic";

export default async function Evals() {
  // The server starts in frontend/ or at the repo root; take whichever holds the file.
  const file = ["docs", path.join("..", "docs")].map((d) => path.resolve(process.cwd(), d, "evals", "index.html")).find((f) => existsSync(f));
  if (!file) throw new Error("docs/evals/index.html not found");
  const html = await readFile(file, "utf8");
  return <EvalsPage html={html} />;
}
