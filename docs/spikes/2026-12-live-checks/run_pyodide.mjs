// Times Pyodide start, package load, app.rules import and checks on all fixtures.
import { loadPyodide } from "pyodide";
import fs from "node:fs";
import path from "node:path";

const [wt, out] = process.argv.slice(2);
const files = [];
const walk = (dir) => {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) walk(p);
    else files.push(p);
  }
};
const app = path.join(wt, "backend/app");
const wanted = ["__init__.py", "layout.py", "scene/__init__.py", "scene/themes.py", "fixes/__init__.py", "fixes/config.py"].map((f) => path.join(app, f));
walk(path.join(app, "rules"));
const src = [...wanted, ...files.filter((f) => f.endsWith(".py"))];
const t = (s) => performance.now() - s;
let s = performance.now();
const py = await loadPyodide();
const startMs = t(s);
s = performance.now();
await py.loadPackage(["numpy", "scipy", "pydantic"], { messageCallback: () => {} });
const pkgMs = t(s);
for (const f of src) {
  const dest = "/home/pyodide/backend/app/" + path.relative(app, f);
  py.FS.mkdirTree(path.dirname(dest));
  py.FS.writeFile(dest, fs.readFileSync(f));
}
py.FS.mkdirTree("/home/pyodide/config");
for (const c of ["rules.toml", "fix_rounds.toml"]) py.FS.writeFile("/home/pyodide/config/" + c, fs.readFileSync(path.join(wt, "config", c)));
py.FS.writeFile("/home/pyodide/bench.py", fs.readFileSync("bench.py"));
py.globals.set("layouts_json", fs.readFileSync("layouts.json", "utf8"));
s = performance.now();
const result = py.runPython(`
import sys; sys.path[:0] = ["/home/pyodide/backend", "/home/pyodide"]
import bench
bench.run(layouts_json)`);
const benchMs = t(s);
fs.writeFileSync(out, result);
console.log(JSON.stringify({ startMs, pkgMs, benchMs, srcFiles: src.length }));
