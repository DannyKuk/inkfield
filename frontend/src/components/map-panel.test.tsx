import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { RunEvent } from "@/lib/api";
import {
  RunMap as MapPanel,
  api,
  checkOf,
  fetchMock,
  finished,
  killCells,
  layoutV1,
  layoutV2,
  playtestOf,
  played,
  rule,
  runBody,
  setupMapApi,
  started,
} from "./map-panel.fixtures";

setupMapApi();

const showZones = () => fireEvent.click(screen.getByRole("button", { name: "Kill zones on the plan" }));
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
  expect(list).toHaveTextContent("1 rule passes");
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
  expect(screen.getByText("Map v2")).toBeInTheDocument();
  expect(screen.getByText("Move spawn B 4 m up")).toBeInTheDocument();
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

test("when the page keeps the pick (the 3D notes share it), the list shows it and asks the page to change it", async () => {
  const onPick = vi.fn();
  const events = [finished("read"), finished("check")];
  const { rerender } = render(<MapPanel runId="r1" events={events} picked={2} onPick={onPick} />);
  const item = await screen.findByRole("button", { name: /^Rule 2:/ });
  expect(item).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(item);
  expect(onPick).toHaveBeenCalledWith(2);
  expect(item).toHaveAttribute("aria-pressed", "true"); // the page decides
  rerender(<MapPanel runId="r1" events={events} picked={null} onPick={onPick} />);
  expect(item).toHaveAttribute("aria-pressed", "false");
});

test("all rules holding says so", async () => {
  api.check = { layout_version: 1, passed: true, rules: [rule(1, { passed: true })] };
  render(<MapPanel runId="r1" events={[finished("read"), finished("check")]} />);
  expect(await screen.findByText("All rules pass")).toBeInTheDocument();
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

test("after the playtest: fairness bars for both sides, and kill zones behind a toggle with their legend entry", async () => {
  render(<MapPanel runId="r1" events={played} />);
  const bots = await screen.findByRole("region", { name: "Bots" });
  expect(within(bots).getByText("fair")).toBeInTheDocument(); // Bots say: fair
  const bars = [...bots.querySelectorAll("[data-fairness]")];
  expect(bars.map((b) => b.getAttribute("data-fairness"))).toEqual(["Fair", "Fair"]);
  expect(bars[0]).toHaveTextContent("Team A wins");
  expect(bars[0]).toHaveTextContent("52.0%likely 48.0-56.0%");
  expect(bars[1]).toHaveTextContent("Sides swapped");
  expect(bars[1]).toHaveTextContent("49.0%likely 45.0-53.0%");
  expect(bots).toHaveTextContent("50% is even; fair is 45-55% from both sides");
  expect(bots).toHaveTextContent("after 600 rounds each way. A relative comparison, not a prediction about real players.");

  expect(killCells()).toHaveLength(0); // off by default, so the walls read first
  expect(screen.queryByText("Kill zones (darker: more kills)")).not.toBeInTheDocument();
  showZones();
  expect(killCells()).toHaveLength(2);
  expect(screen.getByText("Kill zones (darker: more kills)")).toBeInTheDocument();
});

test("an unfair map says so", async () => {
  api.playtest = playtestOf(1, false);
  render(<MapPanel runId="r1" events={played} />);
  const bots = await screen.findByRole("region", { name: "Bots" });
  expect(within(bots).getByText("not fair")).toBeInTheDocument();
});

test("rule 12 joins the Rules list when the bots find the map unfair, and is left out when fair", async () => {
  api.playtest = { ...playtestOf(1, false), spawn_a_win_rate: 0.69 };
  const { unmount } = render(<MapPanel runId="r1" events={played} />);
  const list = await screen.findByRole("region", { name: "Rule results" });
  const item = await within(list).findByRole("button", { name: /^Rule 12: Bots say fair \(must\)/ });
  expect(item).toHaveTextContent("Bots: leans A");
  unmount();
  api.playtest = playtestOf(1);
  render(<MapPanel runId="r1" events={played} />);
  const fairList = await screen.findByRole("region", { name: "Rule results" });
  await screen.findByRole("region", { name: "Bots" });
  expect(within(fairList).queryByText("Bots say fair")).not.toBeInTheDocument();
});

test("the rule 12 chip, the Bots panel and the backend text read the same pooled number", async () => {
  const base = playtestOf(1, false);
  api.playtest = { ...base, normal: { ...base.normal, a_win_rate: 0.648 }, swapped: { ...base.swapped, a_win_rate: 0.353 }, spawn_a_win_rate: 0.6473 };
  render(<MapPanel runId="r1" events={played} />);
  const list = await screen.findByRole("region", { name: "Rule results" });
  const bots = await screen.findByRole("region", { name: "Bots" });
  const item = await within(list).findByRole("button", { name: /^Rule 12: Bots say fair/ });
  expect(item).toHaveTextContent("Bots: leans A, 64.7%");
  const lean = within(bots).getByText("leans A, 64.7% over both arrangements");
  expect(lean).toBeInTheDocument();
  expect(lean).toHaveClass("ink-text");
  expect(lean).not.toHaveClass("font-hand");
});

test("after an approved card the Bots panel says it is a fresh run and shows the card's numbers", async () => {
  api.run = {
    ...runBody(layoutV2, [1, 2]),
    versions: [
      { version: 1, stage: "read", note: "as read" },
      { version: 2, stage: "apply", note: "Move spawn B 4 m up", tested: { normal: 0.504, swapped: 0.491, spawn_a_win_rate: 0.5065 } },
    ],
  };
  api.playtest = { ...playtestOf(2), normal: { ...playtestOf(2).normal, a_win_rate: 0.509 }, swapped: { ...playtestOf(2).swapped, a_win_rate: 0.487 } };
  render(<MapPanel runId="r1" events={played} />);
  const bots = await screen.findByRole("region", { name: "Bots" });
  expect(within(bots).getByText("50.9%")).toBeInTheDocument();
  expect(within(bots).getByTestId("fresh-run")).toHaveTextContent(
    "A fresh bot run on the approved map. The card you approved said 50.4% and, sides swapped, 49.1%; a new run moves the numbers a little.",
  );
});

test("a playtest of a map no card made has no fresh-run note", async () => {
  api.playtest = playtestOf(1);
  render(<MapPanel runId="r1" events={played} />);
  const bots = await screen.findByRole("region", { name: "Bots" });
  expect(within(bots).queryByTestId("fresh-run")).not.toBeInTheDocument();
});

test("an unfair map that clearly favours one spawn says which", async () => {
  api.playtest = { ...playtestOf(1, false), spawn_a_win_rate: 0.69 };
  render(<MapPanel runId="r1" events={played} />);
  const bots = await screen.findByRole("region", { name: "Bots" });
  expect(within(bots).getByText("leans A, 69.0% over both arrangements")).toBeInTheDocument();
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
  showZones();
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
  showZones();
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

test("the plan opened large has Kill zones and Edit map in its title row, sharing the sheet's state", async () => {
  render(<MapPanel runId="r1" events={played} />);
  await screen.findByRole("region", { name: "Bots" });
  fireEvent.click(screen.getByRole("button", { name: "Open the plan large" }));
  const large = await screen.findByRole("dialog");
  fireEvent.click(within(large).getByRole("button", { name: "Kill zones on the plan" }));
  expect(within(large).getByRole("button", { name: "Kill zones on the plan" })).toHaveAttribute("aria-pressed", "true");
  expect(within(large).getAllByTestId("map-2d")[0].querySelectorAll('[data-kind="kill-zone"]')).toHaveLength(2);
  fireEvent.keyDown(large, { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(screen.getByRole("button", { name: "Kill zones on the plan" })).toHaveAttribute("aria-pressed", "true"); // the small sheet too
  expect(killCells()).toHaveLength(2);

  fireEvent.click(screen.getByRole("button", { name: "Open the plan large" }));
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Edit map" }));
  expect(await screen.findByRole("region", { name: "Map editor" })).toBeInTheDocument();
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
});

test("in the large plan, Edit map is off with the reason while the run waits", async () => {
  const reason = "Approve or skip the round first";
  render(<MapPanel runId="r1" events={played} lockReason={reason} />);
  await screen.findByRole("region", { name: "Rule results" });
  fireEvent.click(screen.getByRole("button", { name: "Open the plan large" }));
  const edit = within(await screen.findByRole("dialog")).getByRole("button", { name: "Edit map" });
  expect(edit).toBeDisabled();
  expect(edit).toHaveAccessibleDescription(reason);
});

test("a borderline play: Bots say fair (borderline), and the bar that is close says Borderline", async () => {
  const play = playtestOf(1);
  api.playtest = {
    ...play,
    borderline: true,
    swapped: { ...play.swapped, a_win_rate: 0.462, a_win_ci95: [0.447, 0.478], borderline: true },
  };
  render(<MapPanel runId="r1" events={played} />);
  const bots = await screen.findByRole("region", { name: "Bots" });
  expect(within(bots).getByText("fair (borderline)")).toBeInTheDocument();
  const bars = [...bots.querySelectorAll("[data-fairness]")];
  expect(bars.map((b) => b.getAttribute("data-fairness"))).toEqual(["Fair", "Borderline"]);
});

test("a failing borderline play says leans (borderline)", async () => {
  api.playtest = { ...playtestOf(1, false), spawn_a_win_rate: 0.44, borderline: true };
  render(<MapPanel runId="r1" events={played} />);
  const bots = await screen.findByRole("region", { name: "Bots" });
  expect(within(bots).getByText("leans B, 56.0% over both arrangements (borderline)")).toBeInTheDocument();
});
