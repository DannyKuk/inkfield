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
  stages: [] as Partial<RunStage>[],
  check: checkOf(1) as unknown,
  playtest: playtestOf(1) as unknown,
  scene: null as Scene | null,
  fail: [] as string[],
};

const SCENE: Scene = {
  layout_version: 1,
  theme: "desert",
  themes: [
    { name: "desert", glb: "", preview: "", sky: "#eee" },
    { name: "industrial", glb: "", preview: "", sky: "#ccc" },
  ],
};

const fetchMock = vi.fn(async (input: string | URL | Request) => {
  const url = String(input);
  const hit = (name: string) => url.endsWith(`/${name}`) || url.endsWith(`/${name}.glb`);
  if (api.fail.some((name) => hit(name))) return new Response("{}", { status: 500 });
  if (hit("check")) return new Response(JSON.stringify(api.check));
  if (hit("playtest")) return new Response(JSON.stringify(api.playtest));
  if (hit("scene")) return new Response(JSON.stringify(api.scene));
  if (url.endsWith(".glb")) return new Response("glb");
  return new Response(JSON.stringify({ id: "r1", layout: api.layout, versions: api.versions, stages: api.stages }));
});

beforeEach(() => {
  api.versions = [{ version: 1, stage: "read", note: "as read" }];
  api.layout = layoutV1;
  api.stages = [];
  api.check = checkOf(1);
  api.playtest = playtestOf(1);
  api.scene = SCENE;
  api.fail = [];
  fetchMock.mockClear();
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => vi.unstubAllGlobals());

const ask = (kind: string, question: string, extra: object = {}): RunEvent => ({
  event: "question",
  data: { interrupt_id: `q-${question}`, round: 1, question, options: [], skip: "skip", kind, ...extra } as never,
});
const done = (...stages: string[]): RunEvent[] => stages.flatMap((s) => [started(s), finished(s)]);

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

test("read: a changed map is flagged", async () => {
  api.layout = layoutV2;
  api.versions = [
    { version: 1, stage: "read", note: "" },
    { version: 2, stage: "apply", note: "" },
  ];
  render(<Harness events={done("read")} first="read" />);
  expect(await within(await panel("Read")).findByText(/Counts are for the map now \(v2\)/)).toBeInTheDocument();
});

test("check: failing rules in plain words, passing ones folded", async () => {
  api.check = {
    layout_version: 1,
    passed: false,
    rules: [
      rule(3, { explanation: "An enemy from spawn B reaches a spot that sees spawn A in only 0.0 s (needs 5.0 s)." }),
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

test("a stage that runs again closes its panel", () => {
  render(<Harness events={[...done("read", "check"), started("playtest")]} first="playtest" />);
  expect(screen.queryByRole("region", { name: "Playtest details" })).not.toBeInTheDocument();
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
