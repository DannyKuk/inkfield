import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import type { RunEvent } from "@/lib/api";
import { done, finished, setupMapApi, started } from "./map-panel.fixtures";
import fixture from "@/lib/fix-round.fixture.json";
import { RunView } from "./run-view";

vi.mock("@/components/three-panel", () => ({ ThreePanel: () => <div>3D test scene</div> }));
const run = vi.hoisted(() => ({ current: {} as Record<string, unknown> }));
vi.mock("@/lib/use-run-events", () => ({ useRunEvents: () => run.current }));
vi.mock("@/lib/webgl", () => ({ useWebgl: () => true }));

setupMapApi();

const follow = (events: RunEvent[]) => {
  run.current = { state: "open", events, question: null, ended: null, error: null, reopen: () => {} };
};

beforeEach(() => follow([]));

// A modal dialog hides the rest of the page from the accessibility tree.
const strip = () => within(screen.getByRole("navigation", { name: "Stages", hidden: true }));
const fixAsk = { ...fixture.round1, interrupt_id: "q1" };
const askEvents = (): RunEvent[] => [
  started("read"),
  finished("read"),
  started("check"),
  finished("check"),
  finished("playtest"),
  started("propose_fixes"),
  finished("propose_fixes"),
  started("approve"),
  { event: "question", data: fixAsk } as RunEvent,
];

test("while a fix round works the panel can't open: its Stop fixing button stays reachable", () => {
  follow([started("read"), finished("read"), started("check"), finished("check"), finished("playtest"), started("propose_fixes")]);
  render(<RunView runId="r1" />);
  expect(screen.getByRole("button", { name: "Stop fixing" })).toBeInTheDocument();
  expect(strip().queryAllByRole("button")).toHaveLength(0);
  expect(screen.queryByRole("region", { name: /details$/ })).not.toBeInTheDocument();
});

test("a panel open when a fix round starts closes, and does not come back when the round ends", async () => {
  const before: RunEvent[] = [started("read"), finished("read"), started("check"), finished("check"), finished("playtest")];
  follow(before);
  const { rerender } = render(<RunView runId="r1" />);
  fireEvent.click(strip().getByRole("button", { name: /^Check/ }));
  expect(await screen.findByRole("region", { name: "Check details" })).toBeInTheDocument();

  follow([...before, started("propose_fixes")]);
  rerender(<RunView runId="r1" />);
  expect(screen.queryByRole("region", { name: "Check details" })).not.toBeInTheDocument();

  follow(before);
  rerender(<RunView runId="r1" />);
  expect(screen.queryByRole("region", { name: "Check details" })).not.toBeInTheDocument();
  expect(strip().getByRole("button", { name: /^Check/ })).toHaveAttribute("aria-expanded", "false");
});

test("with the round's cards open the stages stay plain and no panel covers them", async () => {
  follow(askEvents());
  run.current.question = fixAsk;
  render(<RunView runId="r1" />);
  expect(await screen.findAllByTestId("fix-card")).toHaveLength(2);
  expect(strip().queryAllByRole("button")).toHaveLength(0);
  expect(screen.queryByRole("region", { name: /details$/ })).not.toBeInTheDocument();
});

test("starting to edit closes the panel, and the stages stay plain while editing", async () => {
  follow(done);
  render(<RunView runId="r1" />);
  fireEvent.click(screen.getByRole("button", { name: /^Playtest/ }));
  expect(await screen.findByRole("region", { name: "Playtest details" })).toBeInTheDocument();
  const edit = await screen.findByRole("button", { name: "Edit map" });
  await waitFor(() => expect(edit).toBeEnabled());
  fireEvent.click(edit);
  await waitFor(() => expect(screen.queryByRole("region", { name: "Playtest details" })).not.toBeInTheDocument());
  expect(within(screen.getByRole("navigation", { name: "Stages" })).queryAllByRole("button")).toHaveLength(0);
});
