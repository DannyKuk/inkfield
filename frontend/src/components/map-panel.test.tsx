import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Check, Playtest, RuleResult, RunEvent } from "@/lib/api";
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
const api = {
  run: null as unknown,
  check: null as unknown,
  playtest: null as unknown,
  runStatus: 200,
  checkStatus: 200,
  playtestStatus: 200,
};
const fetchMock = vi.fn(async (url: string) => {
  if (url.endsWith("/playtest")) return new Response(JSON.stringify(api.playtest), { status: api.playtestStatus });
  const isCheck = url.endsWith("/check");
  const status = isCheck ? api.checkStatus : api.runStatus;
  return new Response(JSON.stringify(isCheck ? api.check : api.run), { status });
});
const side = (spawn: "spawn_a" | "spawn_b", rate: number, ci: [number, number]) => ({
  spawn,
  rounds: 600,
  a_wins: 300,
  b_wins: 300,
  draws: 0,
  a_win_rate: rate,
  a_win_ci95: ci,
  kills: 10,
  kills_near_x: 0.3,
  first_contact_s: 5,
  first_contact_rounds: 600,
  round_s: 30,
  endings: {},
});
const playtestOf = (layout_version: number, fair = true): Playtest => ({
  layout_version,
  rounds: 600,
  normal: side("spawn_a", 0.52, [0.48, 0.56]),
  swapped: side("spawn_b", 0.49, [0.45, 0.53]),
  spawn_a_win_rate: 0.5,
  spawn_a_win_ci95: [0.47, 0.53],
  kills_near_x: 0.3,
  first_contact_s: 5,
  round_s: 30,
  kill_zones: { cell_m: 10, cols: 8, rows: 6, counts: [[0, 3, 0, 0, 0, 0, 0, 0], [1, 0, 0, 0, 0, 0, 0, 0]] },
  near_x_m: 10,
  batches: [{ seed: 0, rounds: 600 }],
  fair,
});
const killCells = () => document.querySelectorAll('[data-kind="kill-zone"]');
const played = [started("read"), finished("read"), finished("check"), finished("playtest")];
const done: RunEvent[] = [...played, { event: "finished", data: { status: "done", cost_usd: 0 } }]; // only a finished run can be saved
const runBody = (layout: Layout, versions: number[]) => ({
  id: "r1",
  layout,
  versions: versions.map((version) => ({ version, stage: "x", note: "" })),
});

beforeEach(() => {
  fetchMock.mockClear();
  api.runStatus = 200;
  api.checkStatus = 200;
  api.playtestStatus = 200;
  api.run = runBody(layoutV1, [1]);
  api.check = checkOf(1);
  api.playtest = playtestOf(1);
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

test("a drawn map: events start at the check, the map loads at once with Edit map and no sketch text", async () => {
  api.run = { id: "r1", layout: layoutV1, versions: [{ version: 1, stage: "drawn", note: "Drawn" }] };
  render(<MapPanel runId="r1" events={[started("check")]} />);
  expect(screen.getByText("Loading the map…")).toBeInTheDocument();
  expect(screen.queryByText(/sketch/)).not.toBeInTheDocument();
  expect(await screen.findByTestId("map-2d")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Edit map" })).toBeInTheDocument();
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

  expect(screen.queryByText(/^Map version/)).not.toBeInTheDocument();

  api.run = {
    ...runBody(layoutV2, [1, 2]),
    versions: [
      { version: 1, stage: "read", note: "as read" },
      { version: 2, stage: "apply", note: "Move spawn B 4 m up" },
    ],
  };
  view.rerender(<MapPanel runId="r1" events={[...before, started("apply"), finished("apply")]} />);
  await waitFor(() => expect(document.querySelectorAll('[data-kind="wall"]')).toHaveLength(2));
  expect(screen.getByText("Map version 2: Move spawn B 4 m up")).toBeInTheDocument();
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

test("after the playtest: kill zones on the map, a legend entry and the bots line", async () => {
  render(<MapPanel runId="r1" events={played} />);
  const bots = await screen.findByRole("region", { name: "Bots" });
  expect(killCells()).toHaveLength(2);
  expect(bots).toHaveTextContent("Team A wins 52.0% (48.0-56.0%), with the sides swapped 49.0% (45.0-53.0%). 600 rounds each way.");
  expect(within(bots).getByText("fair")).toBeInTheDocument();
  expect(bots).toHaveTextContent("A relative comparison, not a prediction about real players.");
  expect(screen.getByText("Kill zones (darker: more kills)")).toBeInTheDocument();
});

test("an unfair map says so", async () => {
  api.playtest = playtestOf(1, false);
  render(<MapPanel runId="r1" events={played} />);
  const bots = await screen.findByRole("region", { name: "Bots" });
  expect(within(bots).getByText("not fair")).toBeInTheDocument();
});

test("before the playtest finishes: no kill zones, a skeleton for the bots line", async () => {
  render(<MapPanel runId="r1" events={[started("read"), finished("read"), finished("check"), started("playtest")]} />);
  await screen.findByRole("region", { name: "Rule results" });
  expect(await screen.findByText("Waiting for the bots…")).toBeInTheDocument();
  expect(killCells()).toHaveLength(0);
  expect(screen.queryByText(/Kill zones/)).not.toBeInTheDocument();
  expect(fetchMock.mock.calls.some(([u]) => u.endsWith("/playtest"))).toBe(false);
});

test("a playtest of an older layout is not drawn", async () => {
  api.run = runBody(layoutV2, [1, 2]);
  api.playtest = playtestOf(1);
  render(<MapPanel runId="r1" events={[...played, started("apply"), finished("apply")]} />);
  await screen.findByTestId("map-2d");
  await waitFor(() => expect(fetchMock.mock.calls.some(([u]) => u.endsWith("/playtest"))).toBe(true));
  expect(await screen.findByText("Waiting for the bots…")).toBeInTheDocument();
  expect(killCells()).toHaveLength(0);
  expect(screen.queryByRole("region", { name: "Bots" })).not.toBeInTheDocument();
  expect(screen.queryByText(/Kill zones/)).not.toBeInTheDocument();
});

test("a playtest that finished on an older layout says it is out of date, with Try again", async () => {
  api.run = runBody(layoutV2, [1, 2]);
  api.playtest = playtestOf(1);
  const events = [...played, finished("apply"), finished("check"), finished("playtest")];
  render(<MapPanel runId="r1" events={events} />);
  expect(await screen.findByText("Bot results are out of date")).toBeInTheDocument();
  api.playtest = playtestOf(2);
  const alert = screen.getByText("Bot results are out of date").closest('[role="alert"]') as HTMLElement;
  fireEvent.click(within(alert).getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("region", { name: "Bots" })).toBeInTheDocument();
  expect(killCells()).toHaveLength(2);
});

test("a playtest that cannot be loaded shows an alert and the map without kill zones", async () => {
  api.playtestStatus = 404;
  api.playtest = { error: { code: "not_ready", message: "not yet" } };
  render(<MapPanel runId="r1" events={played} />);
  expect(await screen.findByText("Bot playtest failed")).toBeInTheDocument();
  expect(screen.getByTestId("map-2d")).toBeInTheDocument();
  expect(killCells()).toHaveLength(0);
});

test("a playtest stage that failed is an alert, not a skeleton", async () => {
  const events: RunEvent[] = [
    started("read"),
    finished("read"),
    finished("check"),
    started("playtest"),
    { event: "error", data: { stage: "playtest", message: "x" } },
  ];
  render(<MapPanel runId="r1" events={events} />);
  expect(await screen.findByText("Bot playtest failed")).toBeInTheDocument();
  expect(screen.queryByText("Waiting for the bots…")).not.toBeInTheDocument();
});

test("a second pass after an edit waits for its own bots and rule results, not the first pass's", async () => {
  const firstPass = [started("read"), finished("read"), finished("check"), finished("playtest"), { event: "finished", data: { status: "done", cost_usd: 0 } } as RunEvent];
  const view = render(<MapPanel runId="r1" events={firstPass} />);
  await screen.findByRole("region", { name: "Bots" });

  api.run = runBody(layoutV2, [1, 2]);
  const edited: RunEvent = { event: "edited", data: { version: 2 } };
  view.rerender(<MapPanel runId="r1" events={[...firstPass, edited, started("check")]} />);
  await waitFor(() => expect(document.querySelectorAll('[data-kind="wall"]')).toHaveLength(2));
  expect(await screen.findByText("Waiting for the bots…")).toBeInTheDocument();
  expect(screen.getByText("Checking rules…")).toBeInTheDocument();
  expect(screen.queryByText("Rule results are out of date")).not.toBeInTheDocument();
  expect(screen.queryByRole("region", { name: "Bots" })).not.toBeInTheDocument();

  api.check = checkOf(2);
  api.playtest = playtestOf(2);
  view.rerender(
    <MapPanel runId="r1" events={[...firstPass, edited, started("check"), finished("check"), started("playtest"), finished("playtest")]} />,
  );
  expect(await screen.findByRole("region", { name: "Bots" })).toBeInTheDocument();
  expect(screen.queryByText("Waiting for the bots…")).not.toBeInTheDocument();
});

test("a run that stopped before the playtest has no bots skeleton hanging", async () => {
  const events: RunEvent[] = [
    started("read"),
    finished("read"),
    finished("check"),
    { event: "finished", data: { status: "stalled", cost_usd: 0 } },
  ];
  render(<MapPanel runId="r1" events={events} />);
  await screen.findByRole("region", { name: "Rule results" });
  expect(screen.queryByText("Waiting for the bots…")).not.toBeInTheDocument();
});

test("a later playtest: the bots line and kill zones are fetched again for the new layout", async () => {
  const before = [started("read"), finished("read"), finished("check"), finished("playtest")];
  const view = render(<MapPanel runId="r1" events={before} />);
  await screen.findByRole("region", { name: "Bots" });
  expect(killCells()).toHaveLength(2);

  api.run = runBody(layoutV2, [1, 2]);
  api.check = checkOf(2);
  const fixed = [...before, started("apply"), finished("apply"), finished("check")];
  view.rerender(<MapPanel runId="r1" events={fixed} />);
  await waitFor(() => expect(document.querySelectorAll('[data-kind="wall"]')).toHaveLength(2));
  expect(killCells()).toHaveLength(0); // the playtest on version 1 is out of date
  expect(screen.queryByRole("region", { name: "Bots" })).not.toBeInTheDocument();

  api.playtest = {
    ...playtestOf(2, false),
    kill_zones: { cell_m: 10, cols: 8, rows: 6, counts: [[1, 1, 1, 0, 0, 0, 0, 0], [0, 0, 0, 0, 0, 0, 0, 0]] },
  };
  view.rerender(<MapPanel runId="r1" events={[...fixed, finished("playtest")]} />);
  const bots = await screen.findByRole("region", { name: "Bots" });
  expect(within(bots).getByText("not fair")).toBeInTheDocument();
  expect(killCells()).toHaveLength(3);
});

test("Edit map swaps the editor in for the map and rules; Cancel with no edits brings them back", async () => {
  render(<MapPanel runId="r1" events={played} />);
  await screen.findByRole("region", { name: "Rule results" });
  fireEvent.click(screen.getByRole("button", { name: "Edit map" }));
  expect(screen.getByRole("region", { name: "Map editor" })).toBeInTheDocument();
  expect(screen.queryByTestId("map-2d")).not.toBeInTheDocument();
  expect(screen.queryByRole("region", { name: "Rule results" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(await screen.findByTestId("map-2d")).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "Rule results" })).toBeInTheDocument();
});

test("Edit map is off with the reason while an approval or a question waits", async () => {
  const reason = "Approve or skip the round first";
  const { rerender } = render(<MapPanel runId="r1" events={played} lockReason={reason} />);
  await screen.findByRole("region", { name: "Rule results" });
  const button = screen.getByRole("button", { name: "Edit map" });
  expect(button).toBeDisabled();
  expect(button).toHaveAccessibleDescription(reason);
  fireEvent.click(button);
  expect(screen.queryByRole("region", { name: "Map editor" })).not.toBeInTheDocument();
  rerender(<MapPanel runId="r1" events={played} lockReason={null} />);
  expect(screen.getByRole("button", { name: "Edit map" })).toBeEnabled();
  expect(screen.queryByText(reason)).not.toBeInTheDocument();
});

test("no Edit map button before the map is there", () => {
  render(<MapPanel runId="r1" events={[]} />);
  expect(screen.queryByRole("button", { name: "Edit map" })).not.toBeInTheDocument();
});

test("an edit made on the canvas: Cancel asks, Keep editing keeps it, Discard returns to the original map", async () => {
  // The canvas shows -2..82 by -2..62 m across 840 x 640 px: 10 px per metre.
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue({
    left: 0, top: 0, width: 840, height: 640, right: 840, bottom: 640, x: 0, y: 0, toJSON: () => ({}),
  });
  const walls = () => document.querySelectorAll('[data-kind="wall"]');
  const tap = (x: number, y: number) => {
    const at = { clientX: (x + 2) * 10, clientY: (y + 2) * 10, button: 0, pointerId: 1 };
    fireEvent.pointerDown(screen.getByTestId("map-editor-canvas"), at);
    fireEvent.pointerUp(screen.getByTestId("map-editor-canvas"), at);
  };

  render(<MapPanel runId="r1" events={played} />);
  await screen.findByRole("region", { name: "Rule results" });
  expect(walls()).toHaveLength(1);
  fireEvent.click(screen.getByRole("button", { name: "Edit map" }));
  fireEvent.click(screen.getByRole("button", { name: "Wall" }));
  tap(50, 40);
  tap(60, 40);
  expect(walls()).toHaveLength(2);

  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(screen.getByText("Discard your changes?")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
  expect(screen.getByRole("region", { name: "Map editor" })).toBeInTheDocument();
  expect(walls()).toHaveLength(2);

  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  fireEvent.click(screen.getByRole("button", { name: "Discard" }));
  expect(await screen.findByTestId("map-2d")).toBeInTheDocument();
  expect(screen.queryByRole("region", { name: "Map editor" })).not.toBeInTheDocument();
  expect(walls()).toHaveLength(1); // the original layout
  expect(screen.getByRole("region", { name: "Rule results" })).toBeInTheDocument();
  vi.restoreAllMocks();
});

test("the editor traces the run's sheet picture, from <api>/runs/<id>/sketch.png", async () => {
  // jsdom loads no pictures: a stand-in `Image` that loads at once.
  class FakeImage {
    onload: (() => void) | null = null;
    set src(_: string) {
      queueMicrotask(() => this.onload?.());
    }
  }
  vi.stubGlobal("Image", FakeImage);
  render(<MapPanel runId="r1" events={played} baseUrl="http://api.test/" />);
  await screen.findByRole("region", { name: "Rule results" });
  fireEvent.click(screen.getByRole("button", { name: "Edit map" }));
  const photo = await screen.findByTestId("editor-photo");
  expect(photo).toHaveAttribute("href", "http://api.test/runs/r1/sketch.png");
});

test("Save and re-check sends the edit on the version it opened, closes the editor and shows the new version", async () => {
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue({
    left: 0, top: 0, width: 840, height: 640, right: 840, bottom: 640, x: 0, y: 0, toJSON: () => ({}),
  });
  const tap = (x: number, y: number) => {
    const at = { clientX: (x + 2) * 10, clientY: (y + 2) * 10, button: 0, pointerId: 1 };
    fireEvent.pointerDown(screen.getByTestId("map-editor-canvas"), at);
    fireEvent.pointerUp(screen.getByTestId("map-editor-canvas"), at);
  };
  const onSaved = vi.fn();
  const view = render(<MapPanel runId="r1" events={done} baseUrl="http://api.test" onSaved={onSaved} />);
  await screen.findByRole("region", { name: "Rule results" });
  fireEvent.click(screen.getByRole("button", { name: "Edit map" }));
  fireEvent.click(screen.getByRole("button", { name: "Wall" }));
  tap(50, 40);
  tap(60, 40);
  fireEvent.click(screen.getByRole("button", { name: "Save and re-check" }));

  await waitFor(() => expect(onSaved).toHaveBeenCalledOnce());
  expect(screen.queryByRole("region", { name: "Map editor" })).not.toBeInTheDocument();
  const post = fetchMock.mock.calls.find(([url]) => url.endsWith("/runs/r1/layout")) as unknown as [string, RequestInit];
  expect(post[1].method).toBe("POST");
  const body = JSON.parse(String(post[1].body));
  expect(body.base_version).toBe(1);
  expect(body.layout.walls).toHaveLength(2);

  // The server stores the edit and its `edited` event; the panel fetches the layout again.
  api.run = {
    ...runBody(layoutV2, [1, 2]),
    versions: [
      { version: 1, stage: "read", note: "as read" },
      { version: 2, stage: "edit", note: "Edited" },
    ],
  };
  view.rerender(<MapPanel runId="r1" events={[...played, { event: "edited", data: { version: 2 } }]} baseUrl="http://api.test" />);
  expect(await screen.findByText("Map version 2: Edited")).toBeInTheDocument();
  vi.restoreAllMocks();
});

test("a failed save keeps the editor open with the edit", async () => {
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue({
    left: 0, top: 0, width: 840, height: 640, right: 840, bottom: 640, x: 0, y: 0, toJSON: () => ({}),
  });
  const failing = vi.fn(async (url: string) =>
    url.endsWith("/layout")
      ? new Response(JSON.stringify({ error: { code: "conflict", message: "the run is running" } }), { status: 409 })
      : fetchMock(url),
  );
  vi.stubGlobal("fetch", failing);
  const onSaved = vi.fn();
  render(<MapPanel runId="r1" events={done} onSaved={onSaved} />);
  await screen.findByRole("region", { name: "Rule results" });
  fireEvent.click(screen.getByRole("button", { name: "Edit map" }));
  fireEvent.click(screen.getByRole("button", { name: "Erase" }));
  const at = { clientX: 70, clientY: 20, button: 0, pointerId: 1 }; // the wall's middle, (5, 0) m
  fireEvent.pointerDown(screen.getByTestId("map-editor-canvas"), at);
  fireEvent.pointerUp(screen.getByTestId("map-editor-canvas"), at);
  fireEvent.click(screen.getByRole("button", { name: "Save and re-check" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("the run is running");
  expect(screen.getByRole("region", { name: "Map editor" })).toBeInTheDocument();
  expect(onSaved).not.toHaveBeenCalled();
  vi.restoreAllMocks();
});

test.each([
  ["a finished run", { event: "finished", data: { status: "done", cost_usd: 0 } }, false],
  ["a stalled run", { event: "finished", data: { status: "stalled", cost_usd: 0 } }, true],
  ["a failed run", { event: "error", data: { stage: "scene", message: "Boom." } }, true],
] as [string, RunEvent, boolean][])("an unchanged map can be saved on %s only to restart it", async (_name, end, enabled) => {
  render(<MapPanel runId="r1" events={[...played, end]} />);
  await screen.findByRole("region", { name: "Rule results" });
  fireEvent.click(screen.getByRole("button", { name: "Edit map" }));
  const save = screen.getByRole("button", { name: "Save and re-check" });
  if (enabled) expect(save).toBeEnabled();
  else expect(save).toBeDisabled();
});

test("a fence approved in the Openings step waits for its own bots and rule results", async () => {
  const firstPass = [
    ...[started("read"), finished("read"), finished("check"), finished("playtest")],
    ...[finished("openings"), finished("approve_fence")],
  ];
  const view = render(<MapPanel runId="r1" events={firstPass} />);
  await screen.findByRole("region", { name: "Bots" });

  api.run = runBody(layoutV2, [1, 2]);
  const fenced = [...firstPass, started("apply_fence"), finished("apply_fence"), started("check")];
  view.rerender(<MapPanel runId="r1" events={fenced} />);
  await waitFor(() => expect(document.querySelectorAll('[data-kind="wall"]')).toHaveLength(2));
  expect(await screen.findByText("Waiting for the bots…")).toBeInTheDocument();
  expect(screen.getByText("Checking rules…")).toBeInTheDocument();
  expect(screen.queryByText("Rule results are out of date")).not.toBeInTheDocument();

  api.check = checkOf(2);
  api.playtest = playtestOf(2);
  view.rerender(<MapPanel runId="r1" events={[...fenced, finished("check"), started("playtest"), finished("playtest")]} />);
  expect(await screen.findByRole("region", { name: "Bots" })).toBeInTheDocument();
  expect(screen.queryByText("Waiting for the bots…")).not.toBeInTheDocument();
});
