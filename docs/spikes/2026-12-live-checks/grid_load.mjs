// Times fetch + JSON.parse of the grid tables (grid-full.json, grid-compact.json in ./out) in headless Chromium, fast and throttled.
import http from "node:http";
import fs from "node:fs";
import zlib from "node:zlib";
import { chromium } from "playwright";

const server = http.createServer((req, res) => {
  const p = "out" + new URL(req.url, "http://x").pathname;
  if (!fs.existsSync(p)) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { "content-type": p.endsWith(".json") ? "application/json" : "text/html", "content-encoding": "gzip", "cache-control": "no-store" });
  res.end(zlib.gzipSync(fs.readFileSync(p), { level: 9 }));
});
await new Promise((r) => server.listen(8764, r));
fs.writeFileSync("out/index.html", "<html></html>");
const browser = await chromium.launch();
for (const profile of ["fast", "slow-20mbit-4xcpu"]) {
  for (const file of ["grid-full.json", "grid-compact.json"]) {
    for (let i = 0; i < 3; i++) {
      const context = await browser.newContext();
      const page = await context.newPage();
      await page.goto("http://localhost:8764/index.html");
      if (profile !== "fast") {
        const cdp = await context.newCDPSession(page);
        await cdp.send("Network.enable");
        await cdp.send("Network.emulateNetworkConditions", { offline: false, latency: 40, downloadThroughput: 20e6 / 8, uploadThroughput: 5e6 / 8 });
        await cdp.send("Emulation.setCPUThrottlingRate", { rate: 4 });
      }
      const r = await page.evaluate(async (f) => {
        const t0 = performance.now();
        const text = await (await fetch("/" + f)).text();
        const t1 = performance.now();
        const table = JSON.parse(text);
        const t2 = performance.now();
        const rules = Object.values(table.spawn_a)[0].length;
        return { fetch_ms: Math.round(t1 - t0), parse_ms: Math.round(t2 - t1), total_ms: Math.round(t2 - t0), raw_mb: +(text.length / 1e6).toFixed(1), rules };
      }, file);
      console.log(JSON.stringify({ profile, file, run: i, ...r }));
      await context.close();
    }
  }
}
await browser.close();
server.close();
