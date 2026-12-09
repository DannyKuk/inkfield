import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { spendLine, type Totals, type UsageReport } from "@/lib/usage";
vi.mock("next/navigation", () => ({ usePathname: () => "/usage" }));

import { UsagePage } from "./usage-page";

const fetchMock = vi.fn();
beforeEach(() => vi.stubGlobal("fetch", fetchMock));
afterEach(() => {
  vi.unstubAllGlobals();
  fetchMock.mockReset();
});

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

const sums = (calls: number, cost: number): Totals => ({
  calls,
  prompt_tokens: 1000 * calls,
  completion_tokens: 100 * calls,
  cost_usd: cost,
  seconds: 2 * calls,
  failed: 0,
  refused: 0,
});

const report: UsageReport = {
  totals: { ...sums(7, 0.0079), failed: 2, refused: 1 },
  by_source: [
    { key: "app", ...sums(5, 0.0034) },
    { key: "script", ...sums(2, 0.0045) },
  ],
  by_day: [
    { key: "2026-12-01", ...sums(3, 0.0034) },
    { key: "2026-12-02", ...sums(4, 0.0045) },
  ],
  by_model: [{ key: "openai/gpt-6-luna", ...sums(5, 0.0075) }],
  by_run: [
    { run_id: "eval-fix-memory", tag: null, source: "script", first: "a", last: "b", ...sums(2, 0.0045) },
    { run_id: "run-0123456789abcdef", tag: "fix round 1", source: "app", first: "a", last: "b", ...sums(1, 0.002) },
  ],
  by_error: [{ error: "JevRefused", calls: 1, cost_usd: 0, refused: true }],
  latest: [
    {
      at: "2026-12-03T08:00:00Z",
      run_id: "dev-try",
      tag: null,
      source: "script",
      model: "openai/gpt-6-luna",
      prompt_tokens: 100,
      completion_tokens: 50,
      cost_usd: 0.0005,
      seconds: 1,
      error: null,
    },
  ],
};

test("shows the totals, the groupings and the latest calls", async () => {
  fetchMock.mockResolvedValue(json(report));
  render(<UsagePage />);
  const totals = await screen.findByRole("region", { name: "Totals" });
  expect(within(totals).getByText("$0.0079")).toBeInTheDocument();
  expect(within(totals).getByText("7")).toBeInTheDocument();
  expect(within(totals).getByText("7,000")).toBeInTheDocument();
  expect(screen.getByTitle("eval-fix-memory")).toHaveTextContent(/^eval-fix-memory$/);
  expect(screen.getByTitle("run-0123456789abcdef")).toHaveTextContent("run-0123…");
  expect(screen.getByText("fix round 1")).toBeInTheDocument();
  expect(screen.getByText("JevRefused (refused)")).toBeInTheDocument();
  expect(screen.getByText("2026-12-03 08:00:00")).toBeInTheDocument();
  expect(screen.getByRole("img", { name: "Spend per day" })).toBeInTheDocument();
  expect(fetchMock.mock.calls[0][0]).toMatch(/\/usage\?latest=50$/);
});

test("shows the site header with the Usage link active", async () => {
  fetchMock.mockResolvedValue(json(report));
  render(<UsagePage />);
  expect(screen.getByRole("banner")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Usage" })).toHaveAttribute("aria-current", "page");
  expect(screen.getByRole("link", { name: "Evals" })).not.toHaveAttribute("aria-current");
  expect(screen.getByRole("link", { name: "Usage" }).className).toContain("bg-primary");
  expect(screen.getByRole("link", { name: "Evals" }).className).not.toContain("bg-primary");
  await screen.findByRole("region", { name: "Totals" });
});

test("says the page is off when the backend answers 404", async () => {
  fetchMock.mockResolvedValue(json({ error: { code: "not_found", message: "not found" } }, 404));
  render(<UsagePage />);
  await waitFor(() => expect(screen.getByText("The usage page is off")).toBeInTheDocument());
  expect(screen.getByText(/USAGE_DASHBOARD=on/)).toBeInTheDocument();
});

test("says so when the backend cannot be reached", async () => {
  fetchMock.mockRejectedValue(new TypeError("offline"));
  render(<UsagePage />);
  expect(await screen.findByText("Could not load the usage")).toBeInTheDocument();
});

test("the spend line scales to the dearest day", () => {
  const days = report.by_day;
  expect(spendLine(days, 100, 50)).toEqual([
    [0, 50 - (0.0034 / 0.0045) * 50],
    [100, 0],
  ]);
  expect(spendLine([], 100, 50)).toEqual([]);
});

test("no file of the showcase links to the usage page", () => {
  const files: string[] = [];
  const walk = (dir: string) => {
    for (const name of readdirSync(dir)) {
      const path = join(dir, name);
      if (statSync(path).isDirectory()) walk(path);
      else if (/\.(tsx?|mdx?)$/.test(name) && !name.includes(".test.")) files.push(path);
    }
  };
  const src = join(__dirname, "..");
  walk(join(src, "components", "showcase"));
  walk(join(src, "lib", "showcase"));
  for (const name of readdirSync(join(src, "app"))) if (name.includes(".showcase.")) files.push(join(src, "app", name));
  expect(files.length).toBeGreaterThan(3);
  const linking = files.filter((f) => /["'`]\/usage\b/.test(readFileSync(f, "utf8")));
  expect(linking).toEqual([]);
  const withHeader = files.filter((f) => /site-header|SiteHeader/.test(readFileSync(f, "utf8")));
  expect(withHeader).toEqual([]);
});
