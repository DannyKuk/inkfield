import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Check, RuleResult, RunEvent } from "@/lib/api";
import type { Layout } from "@/lib/layout";
import { MapPanel } from "./map-panel";

const layoutV1: Layout = {
  version: 1,
  size_m: [80, 60],
  walls: [{ a: [0, 0], b: [10, 0] }],
  covers: [{ points: [[20, 15], [24, 15], [24, 19], [20, 19]], height: "low" }],
  markers: { spawn_a: [18, 26], spawn_b: [47, 19], objective: [44, 29] },
};
const layoutV2: Layout = { ...layoutV1, walls: [...layoutV1.walls, { a: [10, 0], b: [10, 8] }] };

const rule = (id: number, over: Partial<RuleResult> = {}): RuleResult => ({
  id,
  name: `Name ${id}`,
  kind: "must",
  passed: false,
  value: 1,
  threshold: 0,
  unit: "m",
  explanation: `Explanation ${id}.`,
  location: [[30, 30]],
  ...over,
});
const checkOf = (layout_version: number): Check => ({
  layout_version,
  passed: false,
  rules: [
    rule(2, { location: [[10, 40], [30, 40]] }),
    rule(4, { kind: "suggest", location: [[60, 40]] }),
    rule(1, { passed: true, location: [[5, 5]] }),
  ],
});

const started = (stage: string): RunEvent => ({ event: "stage_started", data: { stage } });
const finished = (stage: string): RunEvent => ({ event: "stage_finished", data: { stage } });

// What the API answers right now; each test sets it.
const api = { run: null as unknown, check: null as unknown, runStatus: 200, checkStatus: 200 };
const fetchMock = vi.fn(async (url: string) => {
  const isCheck = url.endsWith("/check");
  const status = isCheck ? api.checkStatus : api.runStatus;
  return new Response(JSON.stringify(isCheck ? api.check : api.run), { status });
});
const runBody = (layout: Layout, versions: number[]) => ({
  id: "r1",
  layout,
  versions: versions.map((version) => ({ version, stage: "x", note: "" })),
});

beforeEach(() => {
  fetchMock.mockClear();
  api.runStatus = 200;
  api.checkStatus = 200;
  api.run = runBody(layoutV1, [1]);
  api.check = checkOf(1);
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => vi.unstubAllGlobals());

const markerIds = () =>
  [...document.querySelectorAll('[data-kind="rule-marker"]')].map((m) => m.getAttribute("data-rule"));

test("before the sketch is read: the empty text and no request", () => {
  render(<MapPanel runId="r1" events={[]} />);
  expect(screen.getByText("The map appears here once the sketch is read.")).toBeInTheDocument();
  expect(fetchMock).not.toHaveBeenCalled();
});

test("while Read runs: a skeleton, the same text", () => {
  render(<MapPanel runId="r1" events={[started("read")]} />);
  expect(screen.getByRole("status", { name: "Loading the map" })).toBeInTheDocument();
  expect(screen.getByText("The map appears here once the sketch is read.")).toBeInTheDocument();
  expect(fetchMock).not.toHaveBeenCalled();
});

test("after Read the map is drawn and the rules are still being checked", async () => {
  render(<MapPanel runId="r1" events={[started("read"), finished("read"), started("check")]} />);
  expect(await screen.findByTestId("map-2d")).toBeInTheDocument();
  expect(document.querySelectorAll('[data-kind="wall"]')).toHaveLength(1);
  expect(screen.getByText("Checking rules…")).toBeInTheDocument();
  expect(markerIds()).toEqual([]);
  expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([expect.stringMatching(/\/runs\/r1$/)]);
});

test("when Check finishes: markers on the map and the failing rules listed, must first", async () => {
  const events = [started("read"), finished("read"), started("check"), finished("check")];
  render(<MapPanel runId="r1" events={events} />);
  const list = await screen.findByRole("region", { name: "Rule results" });
  expect(screen.getByText("2 need work")).toBeInTheDocument();
  const items = within(list).getAllByRole("button", { name: /^Rule/ });
  expect(items.map((i) => i.dataset.rule)).toEqual(["2", "4", "1"]); // failing must, failing suggest, holds
  expect(list).toHaveTextContent("Rule 2: Name 2");
  expect(list).toHaveTextContent("Explanation 2.");
  expect(within(list).getAllByText("must")).toHaveLength(1);
  expect(within(list).getAllByText("suggest")).toHaveLength(1);
  expect(list).toHaveTextContent("1 rule holds");
  expect(markerIds().sort()).toEqual(["2", "4"]);
});

test("results made on an older layout are not drawn, and the message does not hang", async () => {
  api.run = runBody(layoutV2, [1, 2]);
  api.check = checkOf(1);
  const events = [started("read"), finished("read"), finished("apply"), finished("check")];
  render(<MapPanel runId="r1" events={events} />);
  await screen.findByTestId("map-2d");
  await waitFor(() => expect(fetchMock.mock.calls.some(([u]) => u.endsWith("/check"))).toBe(true));
  expect(document.querySelectorAll('[data-kind="wall"]')).toHaveLength(2); // the new layout
  expect(markerIds()).toEqual([]);
  expect(screen.queryByRole("region", { name: "Rule results" })).not.toBeInTheDocument();
  // Check is done and nothing is coming: it says so, with a way to ask again.
  expect(await screen.findByText("Rule results are out of date")).toBeInTheDocument();
  expect(screen.queryByText("Checking rules…")).not.toBeInTheDocument();
  api.check = checkOf(2);
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("region", { name: "Rule results" })).toBeInTheDocument();
  expect(markerIds().sort()).toEqual(["2", "4"]);
});

test("a read that stops for a question has no layout yet: a skeleton, not an error", async () => {
  api.run = { id: "r1", layout: null, versions: [] };
  const asked: RunEvent = {
    event: "question",
    data: { interrupt_id: "q", round: 0, question: "Which?", options: [], skip: "skip" },
  };
  const events = [started("read"), finished("read"), started("read_question"), asked];
  const view = render(<MapPanel runId="r1" events={events} />);
  await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
  expect(await screen.findByRole("status", { name: "Loading the map" })).toBeInTheDocument();
  expect(screen.queryByText("The map couldn't be loaded")).not.toBeInTheDocument();

  // The answer comes, Read runs again and finishes with a layout.
  api.run = runBody(layoutV1, [1]);
  view.rerender(
    <MapPanel
      runId="r1"
      events={[...events, finished("read_question"), started("read"), finished("read")]}
    />,
  );
  expect(await screen.findByTestId("map-2d")).toBeInTheDocument();
});

test.each([
  ["fails", { event: "error", data: { stage: "read", message: "The photo could not be read." } }],
  ["is stopped", { event: "finished", data: { status: "stalled", cost_usd: 0 } }],
] as [string, RunEvent][])("when the read that asked a question %s, the skeleton goes away", async (_name, ending) => {
  api.run = { id: "r1", layout: null, versions: [] };
  const asked: RunEvent = {
    event: "question",
    data: { interrupt_id: "q", round: 0, question: "Which?", options: [], skip: "skip" },
  };
  const events: RunEvent[] = [started("read"), finished("read"), started("read_question"), asked];
  const view = render(<MapPanel runId="r1" events={events} />);
  expect(await screen.findByRole("status", { name: "Loading the map" })).toBeInTheDocument();

  view.rerender(<MapPanel runId="r1" events={[...events, started("read"), ending]} />);
  await waitFor(() => expect(screen.queryByRole("status", { name: "Loading the map" })).not.toBeInTheDocument());
  expect(screen.getByText("The map appears here once the sketch is read.")).toBeInTheDocument();
  expect(screen.queryByText("The map couldn't be loaded")).not.toBeInTheDocument();
});

test("if the layout cannot be refreshed after a fix, the old map stays with an error and Try again", async () => {
  const before = [started("read"), finished("read"), finished("check")];
  const view = render(<MapPanel runId="r1" events={before} />);
  await screen.findByRole("region", { name: "Rule results" });

  api.runStatus = 500;
  api.run = { error: { code: "boom", message: "no" } };
  api.check = { ...checkOf(2), rules: [rule(4, { kind: "suggest" })] };
  view.rerender(
    <MapPanel
      runId="r1"
      events={[...before, finished("apply"), started("check"), finished("check")]}
    />,
  );
  expect(await screen.findByText("The map couldn't be refreshed")).toBeInTheDocument();
  expect(screen.getByTestId("map-2d")).toBeInTheDocument();
  await waitFor(() => expect(screen.queryByText("Checking rules…")).not.toBeInTheDocument());

  api.runStatus = 200;
  api.run = runBody(layoutV2, [1, 2]);
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await waitFor(() => expect(markerIds()).toEqual(["4"]));
  expect(screen.queryByText("The map couldn't be refreshed")).not.toBeInTheDocument();
});

test("a fix: the layout is fetched again, and the markers return when the new check lands", async () => {
  const before = [started("read"), finished("read"), finished("check")];
  const view = render(<MapPanel runId="r1" events={before} />);
  await screen.findByRole("region", { name: "Rule results" });
  expect(markerIds().sort()).toEqual(["2", "4"]);

  api.run = runBody(layoutV2, [1, 2]);
  view.rerender(<MapPanel runId="r1" events={[...before, started("apply"), finished("apply")]} />);
  await waitFor(() => expect(document.querySelectorAll('[data-kind="wall"]')).toHaveLength(2));
  expect(markerIds()).toEqual([]); // the check on version 1 is out of date
  expect(screen.getByText("Checking rules…")).toBeInTheDocument();

  api.check = { ...checkOf(2), rules: [rule(4, { kind: "suggest" })] };
  view.rerender(
    <MapPanel
      runId="r1"
      events={[...before, started("apply"), finished("apply"), started("check"), finished("check")]}
    />,
  );
  await waitFor(() => expect(markerIds()).toEqual(["4"]));
  expect(screen.getByText("1 need work")).toBeInTheDocument();
});

test("clicking a rule in the list picks it", async () => {
  render(<MapPanel runId="r1" events={[finished("read"), finished("check")]} />);
  const item = await screen.findByRole("button", { name: /^Rule 2:/ });
  expect(item).toHaveAttribute("aria-pressed", "false");
  fireEvent.click(item);
  expect(item).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(item);
  expect(item).toHaveAttribute("aria-pressed", "false");
});

test("all rules holding says so", async () => {
  api.check = { layout_version: 1, passed: true, rules: [rule(1, { passed: true })] };
  render(<MapPanel runId="r1" events={[finished("read"), finished("check")]} />);
  expect(await screen.findByText("All rules hold")).toBeInTheDocument();
  expect(markerIds()).toEqual([]);
});

test("a layout that cannot be loaded shows an alert, and Try again asks again", async () => {
  api.runStatus = 500;
  api.run = { error: { code: "boom", message: "no" } };
  render(<MapPanel runId="r1" events={[finished("read")]} />);
  expect(await screen.findByText("The map couldn't be loaded")).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledTimes(1);

  api.runStatus = 200;
  api.run = runBody(layoutV1, [1]);
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByTestId("map-2d")).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledTimes(2);
});

test("a layout that cannot be drawn shows an alert, the page keeps working", async () => {
  api.run = runBody({ ...layoutV1, size_m: [0, 0] }, [1]);
  render(<MapPanel runId="r1" events={[finished("read")]} />);
  expect(await screen.findByText("The map couldn't be drawn")).toBeInTheDocument();
});

test("a failed check stage shows 'Rule check failed' and keeps the map", async () => {
  const events: RunEvent[] = [
    started("read"),
    finished("read"),
    started("check"),
    { event: "error", data: { stage: "check", message: "x" } },
  ];
  render(<MapPanel runId="r1" events={events} />);
  expect(await screen.findByText("Rule check failed")).toBeInTheDocument();
  expect(screen.getByTestId("map-2d")).toBeInTheDocument();
});

test("a check that cannot be loaded shows 'Rule check failed' with Try again", async () => {
  api.checkStatus = 404;
  api.check = { error: { code: "not_ready", message: "not yet" } };
  render(<MapPanel runId="r1" events={[finished("read"), finished("check")]} />);
  expect(await screen.findByText("Rule check failed")).toBeInTheDocument();
  api.checkStatus = 200;
  api.check = checkOf(1);
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("region", { name: "Rule results" })).toBeInTheDocument();
});
