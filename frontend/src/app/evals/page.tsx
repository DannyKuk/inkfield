import type { Metadata } from "next";
import { existsSync } from "node:fs";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { EvalsPage } from "@/components/evals-page";
import { SiteHeader } from "@/components/site-header";

export const metadata: Metadata = { title: "Evals", robots: { index: false, follow: false } };

// Read at request time from the committed file, so the app cannot show a stale copy.
export const dynamic = "force-dynamic";

export default async function Evals() {
  // EVALS_PAGE_PATH first; else the server starts in frontend/ or at the repo root, take whichever holds the file.
  const candidates = ["docs", path.join("..", "docs")].map((d) => path.resolve(process.cwd(), d, "evals", "index.html"));
  if (process.env.EVALS_PAGE_PATH) candidates.unshift(path.resolve(process.env.EVALS_PAGE_PATH));
  const file = candidates.find((f) => existsSync(f));
  if (!file) {
    return (
      <div className="flex h-dvh flex-col">
        <SiteHeader />
        <p className="p-6 text-sm text-muted-foreground">The eval page isn&apos;t available here.</p>
      </div>
    );
  }
  return <EvalsPage html={await readFile(file, "utf8")} />;
}
