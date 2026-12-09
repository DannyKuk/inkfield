import { render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { RunEvent } from "@/lib/api";
import { allFenced } from "@/lib/round-history";
import { RoundHistory } from "./round-history";

const finished = (stage: string): RunEvent => ({ event: "stage_finished", data: { stage } });
const row = (stage: string, round: number, layout_version: number) => ({
  stage,
  round,
  layout_version,
  started: "2026-01-01T00:00:00.000Z",
  seconds: 1,
  cost_usd: 0,
  outcome: "done",
});
const ask = (round: number, round_kind: string, options: object[]): RunEvent => ({
  event: "question",
  data: { interrupt_id: `q${round}`, round, question: "?", kind: "fix_round", round_kind, options, skip: "skip" } as never,
});

const events: RunEvent[] = [
  ask(1, "spawns", [{ id: "a", label: "Move spawn B 4 m up", cost: 2 }]),
  finished("approve"),
  finished("apply"),
  ask(2, "objective", [{ id: "c", label: "Move X 3 m left", cost: 3 }]),
  finished("approve"),
  finished("apply"),
];
let stages = [row("approve", 1, 1), row("apply", 1, 2), row("approve", 2, 2), row("apply", 2, 2)];
const twoRounds = stages;

let status = 200;
const twoVersions: object[] = [
  { version: 1, stage: "read", note: "as read" },
  { version: 2, stage: "apply", note: "Move spawn B 4 m up", round: 1, option: "a", cost: 2 },
];
let versions = twoVersions;
const fetchMock = vi.fn(async () => new Response(JSON.stringify({ id: "r1", stages, versions }), { status }));

beforeEach(() => {
  status = 200;
  stages = twoRounds;
  versions = twoVersions;
  fetchMock.mockClear();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => vi.unstubAllGlobals());

test("nothing is shown, and nothing fetched, before a round is answered", () => {
  const { container } = render(<RoundHistory runId="r1" events={[ask(1, "spawns", [])]} />);
  expect(container).toBeEmptyDOMElement();
  expect(fetchMock).not.toHaveBeenCalled();
});

test("lists each round: kind, the option with its cost, or skipped", async () => {
  render(<RoundHistory runId="r1" events={events} />);
  const list = await screen.findByRole("list", { name: "Rounds so far" });
  const items = within(list).getAllByRole("listitem");
  expect(items).toHaveLength(2);
  expect(items[0]).toHaveTextContent(new RegExp("Round 1.*Spawns"));
  expect(items[0]).toHaveTextContent("Move spawn B 4 m up");
  expect(items[0]).toHaveTextContent("cost 2");
  expect(items[1]).toHaveTextContent(new RegExp("Round 2.*Objective"));
  expect(items[1]).toHaveTextContent("skipped");
  expect(items[1]).toHaveTextContent("no change");
});

test("a skipped round that found no safe change keeps what the agent tried", async () => {
  const tried = [{ idea: "Move X 3 m left", code: "keep_out", reason: "Refused: X would sit 1.5 m from a wall, under the 2 m minimum." }];
  const asked = ask(1, "spawns", []);
  (asked.data as Record<string, unknown>).tried = tried;
  stages = [row("approve", 1, 1), row("apply", 1, 1)];
  render(<RoundHistory runId="r1" events={[asked, finished("approve"), finished("apply")]} />);
  const item = await screen.findByTestId("tried-ideas");
  expect(item).toHaveTextContent("What the agent tried");
  expect(item).toHaveTextContent("X would sit 1.5 m from a wall");
});

test("after a reload the same events give the same list", async () => {
  const first = render(<RoundHistory runId="r1" events={events} />);
  await screen.findByRole("list", { name: "Rounds so far" });
  first.unmount();
  render(<RoundHistory runId="r1" events={events} />);
  expect(await screen.findAllByRole("listitem")).toHaveLength(2);
});

test("a failed load says so and Try again asks again", async () => {
  status = 500;
  render(<RoundHistory runId="r1" events={events} />);
  expect(await screen.findByText("The history couldn't be loaded.")).toBeInTheDocument();
  status = 200;
  screen.getByRole("button", { name: "Try again" }).click();
  await waitFor(() => expect(screen.getAllByRole("listitem")).toHaveLength(2));
  expect(fetchMock).toHaveBeenCalledTimes(2);
});

test("a stop reads \"Stopped fixing\"", async () => {
  stages = [row("approve", 1, 1), row("scene", 2, 1)];
  render(<RoundHistory runId="r1" events={[ask(1, "spawns", []), finished("approve"), finished("scene")]} />);
  const item = await screen.findByRole("listitem");
  expect(item).toHaveTextContent(new RegExp("Round 1.*Spawns"));
  expect(item).toHaveTextContent("stopped fixing");
  expect(item).toHaveTextContent("no change");
});

test("variants that share a label show the approved one's cost", async () => {
  const twins = ask(1, "spawns", [
    { id: "a", label: "Move spawn B 4 m up", cost: 2 },
    { id: "b", label: "Move spawn B 4 m up", cost: 3 },
  ]);
  stages = [row("approve", 1, 1), row("apply", 1, 2)];
  render(<RoundHistory runId="r1" events={[twins, finished("approve"), finished("apply")]} />);
  const item = await screen.findByRole("listitem");
  expect(item).toHaveTextContent("Move spawn B 4 m up");
  expect(item).toHaveTextContent("cost 2");
});

test("keeping the openings open is read again and listed as Openings, Kept open", async () => {
  stages = [...twoRounds, row("approve_fence", 3, 2), row("scene", 3, 2)];
  const view = render(<RoundHistory runId="r1" events={events} />);
  await screen.findByRole("list", { name: "Rounds so far" });
  const calls = fetchMock.mock.calls.length;
  view.rerender(<RoundHistory runId="r1" events={[...events, finished("approve_fence")]} />);
  await waitFor(() => expect(fetchMock.mock.calls.length).toBeGreaterThan(calls));
  const items = within(await screen.findByRole("list", { name: "Rounds so far" })).getAllByRole("listitem");
  expect(items.at(-1)).toHaveTextContent("Openings");
  expect(items.at(-1)).toHaveTextContent("kept open");
});

test('fencing every opening at once reads "Openings: all fenced" with its cost', async () => {
  stages = [...twoRounds, row("approve_fence", 3, 2), row("apply_fence", 3, 3)];
  const all = { version: 3, stage: "apply_fence", note: "Fence all openings", round: null, option: "fence_all", cost: 6 };
  versions = [...twoVersions, all];
  render(<RoundHistory runId="r1" events={[...events, finished("approve_fence"), finished("apply_fence")]} />);
  const items = within(await screen.findByRole("list", { name: "Rounds so far" })).getAllByRole("listitem");
  expect(items.at(-1)).toHaveTextContent(/^FencesOpenings: all fencedcost 6$/);
});

test.each([
  ["Fence all openings", "all fenced"],
  ["Fence 2 of the 3 openings", "2 of 3 fenced"],
])("the card %s reads %s", (label, text) => {
  expect(allFenced(label)).toBe(text);
});

const offer = (round: number, open: number[]): RunEvent => ({
  event: "question",
  data: {
    interrupt_id: `s${round}`,
    round,
    question: "Try another fix round?",
    kind: "suggestions",
    open: open.map((rule) => ({ rule, name: `Rule ${rule}`, checks: ["Open."], aimed: rule === 8 })),
    options: [{ id: "try", label: "Try another round" }],
    skip: "skip",
  } as never,
});

test("a No to the extra round reads: suggestions left open", async () => {
  stages = [row("ask_suggestions", 1, 1), row("openings", 1, 1), row("scene", 1, 1)];
  versions = [{ version: 1, stage: "read", note: "as read" }];
  render(<RoundHistory runId="r1" events={[offer(5, [8, 8, 11]), finished("ask_suggestions")]} />);
  const list = await screen.findByRole("list", { name: "Rounds so far" });
  const items = within(list).getAllByRole("listitem");
  expect(items).toHaveLength(1);
  expect(items[0]).toHaveTextContent("Suggestions left open: rules 8 and 11");
  expect(items[0]).toHaveTextContent("no change");
});

test("a Yes adds no line of its own; the extra round's card reads as an extra round", async () => {
  stages = [row("ask_suggestions", 1, 1), row("propose_fixes", 5, 1), row("approve", 5, 1), row("apply", 5, 2)];
  const note = "Add a full cover 2 x 6 m, 5 m from X";
  versions = [
    { version: 1, stage: "read", note: "as read" },
    { version: 2, stage: "apply", note, round: 5, option: "option_1", cost: 4 },
  ];
  const card = [{ id: "option_1", label: note, cost: 4 }];
  const seen = [offer(5, [8]), finished("ask_suggestions"), ask(5, "suggestions", card), finished("approve"), finished("apply")];
  render(<RoundHistory runId="r1" events={seen} />);
  const list = await screen.findByRole("list", { name: "Rounds so far" });
  const items = within(list).getAllByRole("listitem");
  expect(items).toHaveLength(1);
  expect(items[0]).toHaveTextContent(new RegExp("Extra 1.*Suggestions.*Add a full cover"));
  expect(items[0]).toHaveTextContent("cost 4");
});
