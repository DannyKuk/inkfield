import { useState } from "react";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { RunEvent, RunStage, Scene } from "@/lib/api";
import { useRunResults } from "@/lib/use-run-results";
import { checkOf, finished, layoutV1, layoutV2, playtestOf, rule, started } from "./map-panel.fixtures";
import { StageDetails } from "./stage-details";
import { StageTimeline } from "./stage-timeline";

const api = {
  versions: [{ version: 1, stage: "read", note: "as read" }] as { version: number; stage: string; note: string; [k: string]: unknown }[],
  layout: layoutV1,
  /** Version 1, as Read found it. */
  read: layoutV1,
  stages: [] as Partial<RunStage>[],
  check: checkOf(1) as unknown,
  playtest: playtestOf(1) as unknown,
  scene: null as Scene | null,
  fail: [] as string[],
  /** Holds the run answers until released, to look at the loading states. */
  hold: null as Promise<void> | null,
};

const SCENE: Scene = {
  layout_version: 1,
  theme: "desert",
  themes: [
    { name: "desert", glb: "", preview: "", sky: "#eee" },
    { name: "industrial", glb: "", preview: "", sky: "#ccc" },
  ],
};

const answer = async (input: string | URL | Request) => {
  const url = String(input);
  const hit = (name: string) => url.endsWith(`/${name}`) || url.endsWith(`/${name}.glb`);
  if (api.fail.some((name) => hit(name))) return new Response("{}", { status: 500 });
  if (api.hold && url.endsWith("/runs/r1")) await api.hold;
  if (/\/layout\/1$/.test(url)) return new Response(JSON.stringify(api.read));
  if (hit("check")) return new Response(JSON.stringify(api.check));
  if (hit("playtest")) return new Response(JSON.stringify(api.playtest));
  if (hit("scene")) return new Response(JSON.stringify(api.scene));
  if (url.endsWith(".glb")) return new Response("glb");
  return new Response(JSON.stringify({ id: "r1", layout: api.layout, versions: api.versions, stages: api.stages }));
};
const fetchMock = vi.fn(answer);

beforeEach(() => {
  api.versions = [{ version: 1, stage: "read", note: "as read" }];
  api.layout = layoutV1;
  api.read = layoutV1;
  api.stages = [];
  api.check = checkOf(1);
  api.playtest = playtestOf(1);
  api.scene = SCENE;
  api.fail = [];
  api.hold = null;
  fetchMock.mockReset();
  fetchMock.mockImplementation(answer);
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => vi.unstubAllGlobals());

const ask = (kind: string, question: string, extra: object = {}): RunEvent => ({
  event: "question",
  data: { interrupt_id: `q-${question}`, round: 1, question, options: [], skip: "skip", kind, ...extra } as never,
});
const done = (...stages: string[]): RunEvent[] => stages.flatMap((s) => [started(s), finished(s)]);

const calls = (end: string) => fetchMock.mock.calls.filter(([u]) => String(u).endsWith(end)).length;

function Harness({ events, first = null }: { events: RunEvent[]; first?: string | null }) {
  const results = useRunResults("r1", events);
  const [open, setOpen] = useState<string | null>(first);
  return (
    <>
      <StageTimeline events={events} state="closed" openStage={open} onOpenStage={setOpen} />
      <StageDetails runId="r1" events={events} results={results} open={open} onClose={() => setOpen(null)} />
    </>
  );
}
const panel = (name: string) => screen.findByRole("region", { name: `${name} details` });
const found = async (name: string) => within(await panel(name)).getByRole("region", { name: "What it found on this map" });

test("read: counts, marks and the questions asked", async () => {
  render(<Harness events={[started("read"), ask("letters", "Which mark is A?"), finished("read")]} first="read" />);
  const body = await found("Read");
  expect(await within(body).findByText("wall")).toBeInTheDocument();
  expect(within(body).getByText("cover")).toBeInTheDocument();
  expect(within(body).getByText("A B X")).toBeInTheDocument();
  expect(body).toHaveTextContent("1 question asked");
  expect(body).toHaveTextContent("Which mark is A?");
  expect(within(await panel("Read")).getByRole("region", { name: "How it works" })).toHaveTextContent("ink lines in your photo");
});

test("read: no question asked says so", async () => {
  render(<Harness events={done("read")} first="read" />);
  expect(await within(await panel("Read")).findByText(/No questions asked/)).toBeInTheDocument();
});

test("read: counts stay those of version 1 after the map changed", async () => {
  api.layout = layoutV2;
  api.versions = [
    { version: 1, stage: "read", note: "" },
    { version: 2, stage: "apply", note: "" },
  ];
  render(<Harness events={done("read")} first="read" />);
  const body = await found("Read");
  expect(await within(body).findByText("wall")).toBeInTheDocument();
  expect(body).toHaveTextContent(`${layoutV1.walls.length}wall`);
  expect(body).not.toHaveTextContent("Counts are for the map now");
  expect(fetchMock.mock.calls.some(([u]) => String(u).endsWith("/runs/r1/layout/1"))).toBe(true);
});

test("check: failing rules in plain words, passing ones folded", async () => {
  api.check = {
    layout_version: 1,
    passed: false,
    rules: [
      rule(3, { explanation: "An enemy sees spawn A right from spawn B (needs 5.0 s)." }),
      rule(1, { passed: true, name: "Spawns apart" }),
    ],
  };
  render(<Harness events={done("read", "check")} first="check" />);
  const body = await found("Check");
  expect(await within(body).findByText("1 must rule fails; 1 pass.")).toBeInTheDocument();
  expect(body).toHaveTextContent("An enemy sees spawn A right from spawn B (needs 5.0 s).");
  expect(body).not.toHaveTextContent("only 0.0 s");
  expect(within(body).getByText("The 1 that pass").closest("details")).not.toHaveAttribute("open");
  expect(within(await panel("Check")).getByRole("region", { name: "How it works" })).toHaveTextContent("2 map rules");
});

test("check: results for an older map say so", async () => {
  api.versions = [{ version: 1, stage: "read", note: "" }, { version: 2, stage: "apply", note: "" }];
  render(<Harness events={done("read", "check")} first="check" />);
  expect(await within(await panel("Check")).findByText(/These are for map v1; the map has changed since/)).toBeInTheDocument();
});

test("check: a failed request is said, with a way to try again", async () => {
  api.fail = ["check"];
  render(<Harness events={done("read", "check")} first="check" />);
  const alert = await within(await panel("Check")).findByRole("alert");
  expect(alert).toHaveTextContent("The rules couldn't be loaded");
  expect(within(alert).getByRole("button", { name: "Try again" })).toBeInTheDocument();
});

test("playtest: verdict in words, the two fairness bars, kill zones folded", async () => {
  api.playtest = { ...playtestOf(1, false), spawn_a_win_rate: 0.69 };
  render(<Harness events={done("read", "check", "playtest")} first="playtest" />);
  const body = await found("Playtest");
  expect(await within(body).findByText("Spawn A's side wins too often.")).toBeInTheDocument();
  expect(body).toHaveTextContent("Each side played 600 rounds (1200 in all)");
  expect(body.querySelectorAll("[data-fairness]")).toHaveLength(2);
  const fold = within(body).getByText("Where the kills happen").closest("details")!;
  expect(fold).not.toHaveAttribute("open");
  expect(fold).toHaveTextContent("Most kills");
  expect(fold).toHaveTextContent("30% of kills happen within 10 m of X.");
});

test("playtest: leaves a spot for Watch a round", async () => {
  const events = done("read", "check", "playtest");
  function WithWatch() {
    const results = useRunResults("r1", events);
    return <StageDetails runId="r1" events={events} results={results} open="playtest" onClose={() => {}} watchRound={<button>Watch a round</button>} />;
  }
  render(<WithWatch />);
  expect(await screen.findByRole("button", { name: "Watch a round" })).toBeInTheDocument();
});

test("fix rounds: each round's choice and why", async () => {
  api.versions = [
    { version: 1, stage: "read", note: "" },
    { version: 2, stage: "apply", note: "Move spawn B 4 m up", round: 1, option: "a", cost: 2 },
  ];
  api.layout = layoutV2;
  api.check = checkOf(2);
  api.playtest = playtestOf(2);
  const row = (stage: string, outcome: RunStage["outcome"], layout_version: number): Partial<RunStage> => ({ stage, round: 1, layout_version, outcome });
  api.stages = [row("approve", "asked", 1), row("approve", "done", 1), row("apply", "done", 2)];
  const events: RunEvent[] = [
    ...done("read", "check", "playtest"),
    started("propose_fixes"),
    finished("propose_fixes"),
    ask("fix_round", "Which fix?", {
      round: 1,
      round_kind: "spawns",
      escalation: "Rule 2 still fails.",
      options: [{ id: "a", label: "Move spawn B 4 m up", reason: "Spawn B was too close to X.", fixes: [2] }],
    }),
    started("approve"),
    finished("approve"),
    started("apply"),
    finished("apply"),
    ...done("check", "playtest", "scene"),
  ];
  render(<Harness events={events} first="fix" />);
  const body = await found("Fix rounds");
  expect(await within(body).findByText("Round 1")).toBeInTheDocument();
  expect(body).toHaveTextContent("Spawns: Move spawn B 4 m up");
  expect(body).toHaveTextContent("Why: Spawn B was too close to X.");
  expect(body).toHaveTextContent("Change cost 2. Fixes rule 2");
  expect(within(body).getByText("Rules still failing at the end").closest("details")).toBeInTheDocument();
});

test("a skipped stage opens and says why it was not needed", async () => {
  render(<Harness events={[...done("check", "playtest", "scene")]} first="read" />);
  expect(await within(await panel("Read")).findByText(/you drew this map/)).toBeInTheDocument();
});

test("scene: version, themes and a download per theme", async () => {
  render(<Harness events={done("read", "check", "playtest", "scene")} first="scene" />);
  const body = await found("Scene");
  expect(await within(body).findByText("Built from map v1.")).toBeInTheDocument();
  expect(body).toHaveTextContent("Themes: Desert, Industrial (Desert shows first)");
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  URL.createObjectURL = vi.fn(() => "blob:x");
  URL.revokeObjectURL = vi.fn();
  fireEvent.click(within(body).getByRole("button", { name: "Download Industrial .glb" }));
  await waitFor(() => expect(click).toHaveBeenCalled());
  expect(fetchMock.mock.calls.some(([u]) => String(u).endsWith("/scene/industrial.glb"))).toBe(true);
});

test("scene: a failed download says so", async () => {
  render(<Harness events={done("read", "check", "playtest", "scene")} first="scene" />);
  const body = await found("Scene");
  const button = await within(body).findByRole("button", { name: "Download Desert .glb" });
  api.fail = ["desert"];
  fireEvent.click(button);
  expect(await within(body).findByRole("alert")).toHaveTextContent("couldn't be downloaded");
});

test("scene: a scene of an older map says so", async () => {
  api.scene = { ...SCENE, layout_version: 1 };
  api.versions = [{ version: 1, stage: "read", note: "" }, { version: 2, stage: "apply", note: "" }];
  render(<Harness events={done("read", "check", "playtest", "scene")} first="scene" />);
  expect(await within(await panel("Scene")).findByText(/earlier version of the map/)).toBeInTheDocument();
});

test("the panel closes with its button and with Escape, and focus goes back to the stage", async () => {
  render(<Harness events={done("read", "check")} first="check" />);
  const button = screen.getByRole("button", { name: /^Check/ });
  expect(button).toHaveAttribute("aria-expanded", "true");
  const details = await panel("Check");
  fireEvent.click(within(details).getByRole("button", { name: "Close Check details" }));
  expect(screen.queryByRole("region", { name: "Check details" })).not.toBeInTheDocument();
  expect(button).toHaveFocus();
  expect(button).toHaveAttribute("aria-expanded", "false");

  fireEvent.click(button);
  const again = await panel("Check");
  fireEvent.keyDown(within(again).getByRole("button", { name: "Close Check details" }), { key: "Escape" });
  expect(screen.queryByRole("region", { name: "Check details" })).not.toBeInTheDocument();
  expect(button).toHaveFocus();
});

test("playtest and scene wait for the map instead of judging without it", async () => {
  let release = () => {};
  api.hold = new Promise<void>((resolve) => (release = resolve));
  const events = done("read", "check", "playtest", "scene");
  const { unmount } = render(<Harness events={events} first="playtest" />);
  const body = await found("Playtest");
  expect(await within(body).findByRole("status")).toBeInTheDocument();
  expect(body).not.toHaveTextContent("No kills were recorded");
  release();
  await within(body).findByText("Where the kills happen");
  unmount();

  api.hold = new Promise<void>((resolve) => (release = resolve));
  render(<Harness events={events} first="scene" />);
  const scene = await found("Scene");
  await waitFor(() => expect(calls("/scene")).toBe(1));
  expect(scene).toHaveTextContent("Loading the scene");
  expect(scene).not.toHaveTextContent("earlier version");
  release();
  await within(scene).findByText("Built from map v1.");
});

test("a map that couldn't be loaded is said in the playtest and scene panels, with Try again", async () => {
  api.fail = ["r1"];
  const events = done("read", "check", "playtest", "scene");
  const { unmount } = render(<Harness events={events} first="playtest" />);
  const alert = await within(await found("Playtest")).findByRole("alert");
  expect(alert).toHaveTextContent("The map couldn't be loaded");
  expect(within(alert).getByRole("button", { name: "Try again" })).toBeInTheDocument();
  expect(alert).not.toHaveTextContent("No kills");
  unmount();
  render(<Harness events={events} first="scene" />);
  expect(await within(await found("Scene")).findByRole("alert")).toHaveTextContent("The map couldn't be loaded");
});

test("a stage that runs again clears its panel for good and keeps focus in the strip", async () => {
  const before = done("read", "check", "playtest");
  const { rerender } = render(<Harness events={before} first="playtest" />);
  const close = within(await panel("Playtest")).getByRole("button", { name: "Close Playtest details" });
  close.focus();
  rerender(<Harness events={[...before, started("playtest")]} first="playtest" />);
  expect(screen.queryByRole("region", { name: "Playtest details" })).not.toBeInTheDocument();
  expect(screen.getByRole("navigation", { name: "Stages" })).toContainElement(document.activeElement as HTMLElement);
  // When the stage is done again the panel stays closed: the choice was cleared, not just hidden.
  rerender(<Harness events={[...before, started("playtest"), finished("playtest")]} first="playtest" />);
  expect(screen.queryByRole("region", { name: "Playtest details" })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: /^Playtest/ })).toHaveAttribute("aria-expanded", "false");
});

test("the scene and the stage log are asked for only once their panels open", async () => {
  const events = [...done("read", "check", "playtest", "propose_fixes", "approve", "apply", "scene")];
  render(<Harness events={events} />);
  await waitFor(() => expect(calls("/check")).toBe(1));
  const runCalls = calls("/runs/r1");
  expect(calls("/scene")).toBe(0);

  fireEvent.click(screen.getByRole("button", { name: /^Scene/ }));
  await waitFor(() => expect(calls("/scene")).toBe(1));
  expect(calls("/runs/r1")).toBe(runCalls);

  fireEvent.click(screen.getByRole("button", { name: /^Fix rounds/ }));
  await waitFor(() => expect(calls("/runs/r1")).toBe(runCalls + 1));
  expect(calls("/scene")).toBe(1);
});

test("a failed scene request says so and Try again asks again", async () => {
  api.fail = ["scene"];
  render(<Harness events={done("read", "check", "playtest", "scene")} first="scene" />);
  const alert = await within(await found("Scene")).findByRole("alert");
  expect(alert).toHaveTextContent("The scene couldn't be loaded");
  api.fail = [];
  fireEvent.click(within(alert).getByRole("button", { name: "Try again" }));
  expect(await within(await found("Scene")).findByText("Built from map v1.")).toBeInTheDocument();
  expect(calls("/scene")).toBe(2);
});

const fixEvents = [...done("read", "check", "playtest", "propose_fixes", "approve", "apply", "check", "playtest", "scene")];

test("fix rounds: a loading line while the stage log loads", async () => {
  let release = () => {};
  api.hold = new Promise<void>((resolve) => (release = resolve));
  api.stages = [
    { stage: "approve", round: 1, layout_version: 1, outcome: "done" },
    { stage: "apply", round: 1, layout_version: 2, outcome: "done" },
  ];
  api.versions = [
    { version: 1, stage: "read", note: "" },
    { version: 2, stage: "apply", note: "Move spawn B 4 m up", round: 1, option: "a", cost: 2 },
  ];
  api.layout = layoutV2;
  render(<Harness events={fixEvents} first="fix" />);
  const body = await found("Fix rounds");
  expect(await within(body).findByText("Loading the rounds…")).toBeInTheDocument();
  release();
  expect(await within(body).findByText("Round 1")).toBeInTheDocument();
  expect(within(body).queryByText("Loading the rounds…")).not.toBeInTheDocument();
});

test("fix rounds: a failed stage log says so, with Try again", async () => {
  render(<Harness events={fixEvents} />);
  // The map loads first; then the stage log, asked for when the panel opens, fails.
  await waitFor(() => expect(calls("/runs/r1")).toBe(1));
  await waitFor(() => expect(calls("/playtest")).toBe(1));
  api.fail = ["r1"];
  fireEvent.click(screen.getByRole("button", { name: /^Fix rounds/ }));
  const alert = await within(await found("Fix rounds")).findByRole("alert");
  expect(alert).toHaveTextContent("The rounds couldn't be loaded");
  expect(within(alert).getByRole("button", { name: "Try again" })).toBeInTheDocument();
});

test("fix rounds: once the stage log is in and no round was approved (Stop at round 1), it says so instead of loading", async () => {
  api.stages = [
    { stage: "approve", round: 1, layout_version: 1, outcome: "asked" },
    { stage: "approve", round: 1, layout_version: 1, outcome: "done" },
  ];
  // The scene is still building: its row is not in the log yet, so the history has no entry.
  const events = [...done("read", "check", "playtest", "propose_fixes", "approve"), started("scene")];
  render(<Harness events={events} first="fix" />);
  const body = await found("Fix rounds");
  expect(await within(body).findByText("No round was approved.")).toBeInTheDocument();
  expect(within(body).queryByText("Loading the rounds…")).not.toBeInTheDocument();
});

test("playtest: a borderline play says so in the verdict and on the bar", async () => {
  const play = playtestOf(1);
  api.playtest = { ...play, borderline: true, normal: { ...play.normal, borderline: true } };
  render(<Harness events={done("read", "check", "playtest")} first="playtest" />);
  const body = await found("Playtest");
  expect(await within(body).findByText(/It is borderline: another playtest could say the opposite/)).toBeInTheDocument();
  expect(Array.from(body.querySelectorAll("[data-fairness]")).map((b) => b.getAttribute("data-fairness"))).toEqual(["Borderline", "Fair"]);
});

test("minimise: the body hides, the title stays, and the choice is kept for the run", async () => {
  sessionStorage.clear();
  const events = done("read", "check");
  const first = render(<Harness events={events} first="check" />);
  expect(await found("Check")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Minimise Check details" }));
  expect(screen.queryByRole("region", { name: "What it found on this map" })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Open Check details" })).toHaveAttribute("aria-expanded", "false");
  first.unmount();
  render(<Harness events={events} first="read" />);
  fireEvent.click(await screen.findByRole("button", { name: "Open Read details" }));
  expect(await found("Read")).toBeVisible();
  expect(sessionStorage.getItem("stage-details-minimised:r1")).toBeNull();
});
