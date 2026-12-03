import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { RoundFrames } from "@/lib/api";
import { ROUND, ROUNDS } from "@/lib/round-player.fixture";
import { useRunResults } from "@/lib/use-run-results";
import { api, checkOf, finished, layoutV1, played, playtestOf, runBody, started } from "./map-panel.fixtures";
import { StageDetails } from "./stage-details";
import { WatchRound } from "./watch-round";
import type { RunEvent } from "@/lib/api";

// jsdom has no WebGL: the scene is a stand-in that says which round's bots it was given.
const scene = vi.hoisted(() => ({ stage: null as { children: { name: string }[] } | null, redraw: [] as (number | undefined)[] }));
vi.mock("@/components/three-scene", () => ({
  default: ({ overlay, mode, redraw }: { overlay: { children: { name: string }[] } | null; mode: string; redraw?: number }) => {
    scene.redraw.push(redraw);
    scene.stage = overlay;
    return <div data-testid="scene">{mode}</div>;
  },
}));
const webgl = vi.hoisted(() => ({ on: true }));
vi.mock("@/lib/webgl", () => ({ useWebgl: () => webgl.on }));

const answers = {
  rounds: ROUNDS as unknown,
  frames: { "normal-0": ROUND, "normal-1": { ...ROUND, id: "normal-1", winner: "spawn_b", how: "capture", seconds: 3 } } as Record<string, RoundFrames>,
  fail: [] as string[],
};
const fetchMock = vi.fn(async (input: string | URL | Request) => {
  const url = String(input);
  if (answers.fail.some((part) => url.includes(part))) return new Response("{}", { status: 500 });
  const frames = /\/rounds\/([^/]+)\/frames$/.exec(url);
  if (frames) return new Response(JSON.stringify(answers.frames[frames[1]]));
  if (url.endsWith("/rounds")) return new Response(JSON.stringify(answers.rounds));
  if (url.endsWith("/check")) return new Response(JSON.stringify(checkOf(1)));
  if (url.endsWith("/playtest")) return new Response(JSON.stringify(api.playtest));
  return new Response(JSON.stringify(api.run));
});

beforeEach(() => {
  webgl.on = true;
  answers.fail = [];
  api.run = runBody(layoutV1, [1]);
  api.playtest = playtestOf(1);
  fetchMock.mockClear();
  scene.redraw = [];
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null); // the marker badges need a 2D canvas
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function Harness({ interrupt }: { interrupt?: string }) {
  const results = useRunResults("r1", played);
  return <WatchRound runId="r1" results={results} interrupt={interrupt} />;
}

const entry = () => screen.getByRole("button", { name: "Watch a round" });
const calls = (part: string) => fetchMock.mock.calls.filter(([url]) => String(url).includes(part));

async function open() {
  render(<Harness />);
  await waitFor(() => expect(entry()).toBeEnabled());
  fireEvent.click(entry());
  return screen.findByRole("dialog", { name: "Watch a round" });
}

test("the entry waits for a playtest of the map as it is now", async () => {
  api.run = runBody(layoutV1, [1, 2]);
  render(<Harness />);
  expect(await screen.findByText(/The map has changed since the bots played it/)).toBeInTheDocument();
  expect(entry()).toBeDisabled();
});

test("without WebGL it says why a round can't be watched", async () => {
  webgl.on = false;
  render(<Harness />);
  expect(await screen.findByText(/can't draw the 3D view/)).toBeInTheDocument();
  expect(entry()).toBeDisabled();
});

test("it plays the first round from one frames call: the seeds, a timeline, the log and the speeds", async () => {
  const player = await open();
  expect(await within(player).findByTestId("scene")).toHaveTextContent("orbit");
  expect(within(player).getByText(/seed 0 · map v1/)).toBeInTheDocument();
  const seeds = within(player).getByRole("group", { name: "Round" });
  expect(within(seeds).getAllByRole("button").map((b) => b.textContent)).toEqual(["Seed 0 · A won", "Seed 1 · B won"]);
  expect(within(seeds).getByRole("button", { name: "Seed 0 · A won" })).toHaveAttribute("aria-pressed", "true");
  expect(within(player).getByRole("slider", { name: "Round time" })).toBeInTheDocument();
  expect(within(player).getByRole("group", { name: "Speed" })).toBeInTheDocument();
  expect(within(player).getByRole("region", { name: "Round so far" })).toHaveTextContent("The bots are on their way.");
  expect(calls("/rounds")).toHaveLength(2); // the list and one round, no playtest rerun
  expect(calls("/playtest")).toHaveLength(1);
  expect(calls("normal-0/frames")).toHaveLength(1);
});

test("seeking to the end shows the kills on the timeline, the log and who won", async () => {
  const player = await open();
  const time = await within(player).findByRole("slider", { name: "Round time" });
  expect(player.querySelectorAll("[data-kill]")).toHaveLength(3);
  fireEvent.change(time, { target: { value: "4" } });
  const log = within(player).getByRole("region", { name: "Round so far" });
  expect(log).toHaveTextContent("First contact: A1 fires on B1");
  expect(log).toHaveTextContent("A1 takes out B1 (rush)");
  expect(log).toHaveTextContent("A wins this one at 0:04");
  expect(within(player).getByText("A wins this one at 0:04: the other side is out", { selector: "span.grow" })).toBeInTheDocument();
  expect(time).toHaveAttribute("aria-valuetext", "0:04 of 0:04");
});

test("pause stops the clock, play goes on, and a speed is chosen with a click", async () => {
  const player = await open();
  const pause = await within(player).findByRole("button", { name: "Pause" });
  fireEvent.click(pause);
  expect(within(player).getByRole("button", { name: "Play" })).toBeInTheDocument();
  const speeds = within(player).getByRole("group", { name: "Speed" });
  expect(within(speeds).getByRole("button", { name: "1 times speed" })).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(within(speeds).getByRole("button", { name: "4 times speed" }));
  expect(within(speeds).getByRole("button", { name: "4 times speed" })).toHaveAttribute("aria-pressed", "true");
  const redraws = scene.redraw.length;
  await act(() => new Promise((resolve) => setTimeout(resolve, 80)));
  expect(scene.redraw.length).toBe(redraws); // paused: nothing moves
});

test("another seed loads its own frames, once", async () => {
  const player = await open();
  await within(player).findByTestId("scene");
  fireEvent.click(within(player).getByRole("button", { name: "Seed 1 · B won" }));
  await waitFor(() => expect(within(player).getByText(/seed 1 · map v1/)).toBeInTheDocument());
  fireEvent.click(within(player).getByRole("button", { name: "Seed 0 · A won" }));
  await waitFor(() => expect(within(player).getByText(/seed 0 · map v1/)).toBeInTheDocument());
  expect(calls("normal-1/frames")).toHaveLength(1);
  expect(calls("normal-0/frames")).toHaveLength(1);
});

test("Exit fullscreen and Esc close it", async () => {
  const player = await open();
  fireEvent.click(within(player).getByRole("button", { name: "Exit fullscreen" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  fireEvent.click(entry());
  await screen.findByRole("dialog");
  fireEvent.keyDown(window, { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
});

test("a question that opens closes it", async () => {
  const view = render(<Harness interrupt="q1" />);
  await waitFor(() => expect(entry()).toBeEnabled());
  fireEvent.click(entry());
  await screen.findByRole("dialog");
  view.rerender(<Harness interrupt="q2" />);
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
});

test("a round that can't be loaded says so and tries again", async () => {
  answers.fail = ["normal-0/frames"];
  const player = await open();
  expect(await within(player).findByText("This round couldn't be loaded.")).toBeInTheDocument();
  answers.fail = [];
  fireEvent.click(within(player).getByRole("button", { name: "Try again" }));
  expect(await within(player).findByTestId("scene")).toBeInTheDocument();
});

test("a playtest with no round to watch says so", async () => {
  answers.rounds = { layout_version: 1, rounds: [] };
  const player = await open();
  expect(await within(player).findByText(/nothing to watch/)).toBeInTheDocument();
  answers.rounds = ROUNDS;
});

test("Kill zones are off at first and come under the bots when switched on", async () => {
  const player = await open();
  await within(player).findByTestId("scene");
  const parts = () => scene.stage?.children.map((c) => c.name).join("+");
  expect(parts()).toBe("round");
  const zones = within(player).getByRole("button", { name: "Kill zones" });
  expect(zones).toHaveAttribute("aria-pressed", "false");
  fireEvent.click(zones);
  expect(parts()).toBe("round+kill_zones");
  fireEvent.click(zones);
  expect(parts()).toBe("round");
});

test("no Kill zones toggle when the bots killed nobody", async () => {
  api.playtest = { ...playtestOf(1), kill_zones: { cell_m: 10, cols: 2, rows: 2, counts: [[0, 0], [0, 0]] } };
  const player = await open();
  await within(player).findByTestId("scene");
  expect(within(player).queryByRole("button", { name: "Kill zones" })).not.toBeInTheDocument();
});

test("focus goes into the layer, the page behind can't be reached, and closing gives focus back", async () => {
  const player = await open();
  const play = await within(player).findByRole("button", { name: "Pause" });
  await waitFor(() => expect(play).toHaveFocus());
  expect(player).toHaveAttribute("aria-modal", "true");
  const behind = entry().closest("body > *") as HTMLElement;
  expect(behind).toHaveAttribute("inert");
  expect(behind).not.toContainElement(player);
  fireEvent.click(within(player).getByRole("button", { name: "Exit fullscreen" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(behind).not.toHaveAttribute("inert");
  expect(entry()).toHaveFocus();
});

test("Esc closes only the player: the Playtest sheet it opened from stays", async () => {
  const events: RunEvent[] = [started("read"), finished("read"), started("check"), finished("check"), started("playtest"), finished("playtest")];
  function Sheet() {
    const results = useRunResults("r1", events);
    return <StageDetails runId="r1" events={events} results={results} open="playtest" onClose={() => closed()} watchRound={<WatchRound runId="r1" results={results} />} />;
  }
  const closed = vi.fn();
  render(<Sheet />);
  await waitFor(() => expect(entry()).toBeEnabled());
  fireEvent.click(entry());
  const player = await screen.findByRole("dialog", { name: "Watch a round" });
  await within(player).findByTestId("scene");
  fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(closed).not.toHaveBeenCalled();
  expect(screen.getByRole("region", { name: "Playtest details" })).toBeInTheDocument();
  expect(entry()).toHaveFocus();
});
