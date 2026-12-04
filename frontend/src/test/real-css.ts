import { compile } from "@tailwindcss/node";
import { readFileSync } from "node:fs";
import path from "node:path";

const appCss = path.resolve(import.meta.dirname, "../app");

/** Compiles the app's real Tailwind CSS for the classes in `root` and adds it to the document, so getComputedStyle sees the real cascade. */
export async function applyRealCss(root: Element): Promise<void> {
  const classes = new Set<string>();
  for (const el of [root, ...root.querySelectorAll("*")]) el.classList.forEach((c) => classes.add(c));
  const compiler = await compile(readFileSync(path.join(appCss, "globals.css"), "utf8"), { base: appCss, onDependency: () => {} });
  const style = document.createElement("style");
  style.textContent = compiler.build([...classes]);
  document.head.append(style);
}
