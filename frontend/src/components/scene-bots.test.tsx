import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { Object3D } from "three";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import ThreeViewer from "./three-viewer";
import type { KillZones, RoundFrames } from "@/lib/api";
import type { Layout } from "@/lib/layout";
import { ROUND, ROUNDS } from "@/lib/round-player.fixture";

// jsdom has no WebGL: the scene is a stand-in that says which figures and overlay it was given.
const seen = vi.hoisted(() => ({ figures: null as Object3D | null }));
vi.mock("@/components/three-scene", () => ({
  default: ({ figures, live, overlay, mode }: { figures?: Object3D | null; live?: boolean; overlay: Object3D | null; mode: string }) => {
    seen.figures = figures ?? null;
    return (
      <div data-testid="scene">
        {mode} figures:{figures?.name ?? "none"} live:{String(!!live)} overlay:{overlay?.name ?? "none"}
      </div>
    );
  },
}));

const LAYOUT: Layout = JSON.parse(readFileSync(resolve(process.cwd(), "../backend/tests/fixtures/digital-sketch.layout.json"), "utf8"));
const ZONES: KillZones = { cell_m: 2, cols: 2, rows: 1, counts: [[3, 1]] };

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
  return new Response("{}", { status: 404 });
});

beforeEach(() => {
  answers.rounds = ROUNDS;
  answers.fail = [];
  fetchMock.mockClear();
  seen.figures = null;
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null); // the marker badges need a 2D canvas
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const button = (name: string) => screen.getByRole("button", { name });
const scene = () => screen.getByTestId("scene");
const calls = (part: string) => fetchMock.mock.calls.filter(([url]) => String(url).includes(part));

test("without rounds for the map on screen there is no Watch the bots play, and nothing is fetched", () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} />);
  expect(screen.queryByRole("button", { name: "Watch the bots play" })).not.toBeInTheDocument();
  expect(calls("/rounds")).toHaveLength(0);
});

test("Watch the bots play puts a round's figures on the model and plays it, with the kill zones off until it stops", async () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} killZones={ZONES} watchVersion={1} />);
  expect(scene()).toHaveTextContent("figures:none live:false overlay:kill_zones");
  expect(calls("/rounds")).toHaveLength(0);

  fireEvent.click(button("Watch the bots play"));
  await waitFor(() => expect(scene()).toHaveTextContent("figures:round_figures live:true"));
  expect(scene()).toHaveTextContent("overlay:none");
  expect(calls("/rounds/normal-0/frames")).toHaveLength(1);
  const bar = screen.getByRole("region", { name: "Bots playing" });
  expect(bar).toHaveTextContent("Seed 0 · A won");
  expect(bar).toHaveTextContent("1 of 2 · map v1");
  expect(button("Pause")).toBeInTheDocument();

  fireEvent.click(button("Stop watching"));
  expect(scene()).toHaveTextContent("figures:none live:false overlay:kill_zones");
  expect(screen.queryByRole("region", { name: "Bots playing" })).not.toBeInTheDocument();
});

test("Kill zones still switch while the bots play, and the map's own setting is kept for after", async () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} killZones={ZONES} watchVersion={1} />);
  fireEvent.click(button("Kill zones"));
  expect(scene()).toHaveTextContent("overlay:none");
  fireEvent.click(button("Watch the bots play"));
  await waitFor(() => expect(scene()).toHaveTextContent("figures:round_figures"));
  fireEvent.click(button("Kill zones"));
  expect(scene()).toHaveTextContent("overlay:kill_zones");
  fireEvent.click(button("Stop watching"));
  expect(scene()).toHaveTextContent("overlay:none");
});

test("the round keeps playing in Walk and Top, with the controls above the walk overlay", async () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} watchVersion={1} />);
  fireEvent.click(button("Watch the bots play"));
  await waitFor(() => expect(scene()).toHaveTextContent("figures:round_figures"));
  const figures = seen.figures;
  for (const mode of ["Walk", "Top", "Orbit"]) {
    fireEvent.click(button(mode));
    expect(scene()).toHaveTextContent(`${mode.toLowerCase()} figures:round_figures live:true`);
    expect(seen.figures).toBe(figures);
  }
  fireEvent.click(button("Walk"));
  expect(button("Walk: click to start. WASD to move, mouse to look, Esc to stop.")).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "Bots playing" }).parentElement).toHaveClass("z-20");
});

test("Next round plays the next one on offer, round after round", async () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} watchVersion={1} />);
  fireEvent.click(button("Watch the bots play"));
  await waitFor(() => expect(screen.getByRole("region", { name: "Bots playing" })).toHaveTextContent("Seed 0 · A won"));
  fireEvent.click(button("Next round"));
  await waitFor(() => expect(screen.getByRole("region", { name: "Bots playing" })).toHaveTextContent("Seed 1 · B won"));
  expect(screen.getByRole("region", { name: "Bots playing" })).toHaveTextContent("2 of 2");
  fireEvent.click(button("Next round"));
  await waitFor(() => expect(screen.getByRole("region", { name: "Bots playing" })).toHaveTextContent("Seed 0 · A won"));
  expect(calls("/frames")).toHaveLength(2); // each round's frames once
});

test("pause holds the round; play at the end starts it again", async () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} watchVersion={1} />);
  fireEvent.click(button("Watch the bots play"));
  await waitFor(() => expect(button("Pause")).toBeInTheDocument());
  fireEvent.click(button("Pause"));
  const time = screen.getByRole("slider", { name: "Round time" });
  fireEvent.change(time, { target: { value: "4" } });
  expect(screen.getByRole("region", { name: "Bots playing" })).toHaveTextContent("A wins this one at 0:04: the other side is out");
  fireEvent.click(button("Play again"));
  expect(button("Pause")).toBeInTheDocument();
  expect(time).toHaveValue("0");
});

test("rounds of another map version are not put on this one", async () => {
  answers.rounds = { ...ROUNDS, layout_version: 2 };
  render(<ThreeViewer runId="r1" layout={LAYOUT} watchVersion={3} />);
  fireEvent.click(button("Watch the bots play"));
  expect(await screen.findByRole("alert")).toHaveTextContent("The bots played an earlier version of the map");
  expect(scene()).toHaveTextContent("figures:none");
});

test("a round that won't load says so, with Try again and Next round", async () => {
  answers.fail = ["normal-0/frames"];
  render(<ThreeViewer runId="r1" layout={LAYOUT} watchVersion={1} />);
  fireEvent.click(button("Watch the bots play"));
  expect(await screen.findByRole("alert")).toHaveTextContent("This round couldn't be loaded.");
  await act(async () => fireEvent.click(button("Next round")));
  await waitFor(() => expect(screen.getByRole("region", { name: "Bots playing" })).toHaveTextContent("Seed 1 · B won"));
});
