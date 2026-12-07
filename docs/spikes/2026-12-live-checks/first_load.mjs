// Serves web/ (and the local Pyodide copy) and times a cold and a cached first load in headless Chromium.
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";
import { chromium } from "playwright";

const types = { ".html": "text/html", ".mjs": "text/javascript", ".js": "text/javascript", ".wasm": "application/wasm", ".json": "application/json", ".zip": "application/zip", ".whl": "application/zip", ".py": "text/plain" };
const server = http.createServer((req, res) => {
  const url = new URL(req.url, "http://x");
  const own = ["/layouts.json", "/bench.py"].includes(url.pathname);
  const p = url.pathname.startsWith("/pyodide/") ? path.join("node_modules/pyodide", url.pathname.slice(9)) : path.join(own ? "." : "web", url.pathname);
  if (!fs.existsSync(p)) { res.writeHead(404); return res.end(); }
  const body = fs.readFileSync(p);
  const gz = /\.(wasm|mjs|js|json|html|py)$/.test(p);
  res.writeHead(200, { "content-type": types[path.extname(p)] ?? "application/octet-stream", "cache-control": "max-age=3600", ...(gz ? { "content-encoding": "gzip" } : {}) });
  res.end(gz ? zlib.gzipSync(body) : body);
});
await new Promise((r) => server.listen(8763, r));
const cdn = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";
const throttled = process.env.THROTTLE === "1";
const runs = throttled ? [["cdn-20mbit-4xcpu", cdn]] : [["local", "/pyodide/"], ["cdn", cdn]];
const browser = await chromium.launch();
for (const [name, base] of runs) {
  const context = await browser.newContext();
  for (const visit of ["cold", "cached"]) {
    const page = await context.newPage();
    if (throttled) {
      const cdp = await context.newCDPSession(page);
      await cdp.send("Network.enable");
      await cdp.send("Network.emulateNetworkConditions", { offline: false, latency: 40, downloadThroughput: 20e6 / 8, uploadThroughput: 5e6 / 8 });
      await cdp.send("Emulation.setCPUThrottlingRate", { rate: 4 });
    }
    let bytes = 0;
    page.on("response", async (r) => { try { const s = await r.request().sizes(); bytes += s.responseBodySize + s.responseHeadersSize; } catch {} });
    const t = Date.now();
    await page.goto(`http://localhost:8763/index.html?base=${encodeURIComponent(base)}`);
    await page.waitForFunction(() => window.result, null, { timeout: 300000 });
    const result = await page.evaluate(() => window.result);
    console.log(JSON.stringify({ name, visit, wall_ms: Date.now() - t, transfer_mb: +(bytes / 1e6).toFixed(1), ...result }));
    await page.close();
  }
  await context.close();
}
await browser.close();
server.close();
