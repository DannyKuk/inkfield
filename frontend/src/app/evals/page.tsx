import type { Metadata } from "next";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { EvalsPage } from "@/components/evals-page";

export const metadata: Metadata = { title: "Evals", robots: { index: false, follow: false } };

// Read at request time from the committed file, so the app cannot show a stale copy.
export const dynamic = "force-dynamic";

export default async function Evals() {
  const html = await readFile(path.join(process.cwd(), "..", "docs", "evals", "index.html"), "utf8");
  return <EvalsPage html={html} />;
}
