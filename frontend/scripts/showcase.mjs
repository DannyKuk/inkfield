// Builds the showcase to plain static files in out/showcase: checks the bundles, exports the site, copies the bundle files.
import { spawnSync } from "node:child_process";
import { cpSync, existsSync, mkdirSync, readdirSync, readFileSync, statSync } from "node:fs";
import { homedir } from "node:os";
import path from "node:path";
import { bundleFiles, bundleProblems, glbJson, pngMetadata, scanStrings } from "../src/lib/showcase/bundle.ts";

const root = path.resolve(import.meta.dirname, "..");
const bundles = path.join(root, "showcase", "bundles");
const out = path.join(root, "out", "showcase");

function fail(lines) {
  for (const line of lines) console.error(line);
  process.exit(1);
}

// Only what each bundle names ships, and every shipped file is checked; diagnostics never print matched text.
const problems = [];
const shipped = [];
for (const id of readdirSync(bundles).filter((name) => statSync(path.join(bundles, name)).isDirectory()).sort()) {
  const dir = path.join(bundles, id);
  const bundle = JSON.parse(readFileSync(path.join(dir, "bundle.json"), "utf8"));
  const named = bundleFiles(bundle);
  for (const { rule, where } of bundleProblems(bundle, (file) => existsSync(path.join(dir, file)))) problems.push(`${rule}: ${id}/bundle.json ${where}`);
  for (const file of named.filter((name) => existsSync(path.join(dir, name)))) {
    const bytes = readFileSync(path.join(dir, file));
    if (file.endsWith(".png")) for (const chunk of pngMetadata(bytes)) problems.push(`png-metadata: ${id}/${file} ${chunk}`);
    if (file.endsWith(".glb")) {
      const json = glbJson(bytes);
      if (json === null) problems.push(`not-glb: ${id}/${file}`);
      else for (const { rule, where } of scanStrings(json)) problems.push(`${rule}: ${id}/${file} ${where}`);
    }
    if (file.endsWith(".json")) {
      let json = null;
      try {
        json = JSON.parse(bytes.toString("utf8"));
      } catch {
        problems.push(`not-json: ${id}/${file}`);
      }
      for (const { rule, where } of scanStrings(json)) problems.push(`${rule}: ${id}/${file} ${where}`);
    }
  }
  shipped.push({ id, files: ["bundle.json", ...named] });
}
if (problems.length) fail(["Showcase bundles not published:", ...problems]);

const next = spawnSync(path.join(root, "node_modules", ".bin", "next"), ["build"], {
  cwd: root,
  stdio: "inherit",
  env: { ...process.env, SHOWCASE: "1" },
});
if (next.status !== 0) process.exit(next.status ?? 1);

for (const { id, files } of shipped) {
  for (const file of files) {
    const to = path.join(out, "bundles", id, file);
    mkdirSync(path.dirname(to), { recursive: true });
    cpSync(path.join(bundles, id, file), to);
  }
}

// The build must not carry this machine's paths (they name the user).
const local = [homedir(), root].filter((p) => p.length > 1);
const leaks = [];
function scan(dir) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const file = path.join(dir, entry.name);
    if (entry.isDirectory()) scan(file);
    else if (/\.(html|js|css|json|txt|map|svg)$/.test(entry.name)) {
      const text = readFileSync(file, "utf8");
      if (local.some((p) => text.includes(p))) leaks.push(`local-path: ${path.relative(out, file)}`);
    }
  }
}
scan(out);
if (leaks.length) fail(["Build holds local paths:", ...leaks]);
console.log(`Showcase built: ${path.relative(process.cwd(), out) || "."} (${shipped.length} saved run${shipped.length === 1 ? "" : "s"})`);
