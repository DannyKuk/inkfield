import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { FixRoundView } from "@/lib/fix-progress";
import { FixProgress } from "./fix-progress";

const view: FixRoundView = {
  round: 2,
  rounds: 4,
  kind: "objective",
  phase: "testing",
  ideas: 3,
  option: 2,
  options: 3,
  botDone: 400,
  botTotal: 600,
  progress: 0.4,
  lines: [],
  lineCount: 0,
};

const step = (phase: string) => document.querySelector(`[data-phase="${phase}"]`) as HTMLElement;

test("shows the round and kind, the phases, option i of n and the rounds done", () => {
  render(<FixProgress view={view} stopping={false} onStop={() => {}} onKeep={() => {}} />);
  expect(screen.getByRole("heading", { name: "Fix round 2 of 4: Objective" })).toBeInTheDocument();
  expect(screen.getByText("1 of 4 rounds done")).toBeInTheDocument();
  expect(step("ideas")).toHaveAttribute("data-state", "done");
  expect(step("ideas")).toHaveTextContent("3 ideas");
  expect(step("testing")).toHaveAttribute("data-state", "active");
  expect(step("testing")).toHaveTextContent("option 2 of 3, 400 of 600 bot rounds");
  expect(step("retest")).toHaveAttribute("data-state", "waiting");
  expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "40");
});

test("the ideas phase has no option yet, and re-test shows its option", () => {
  const ideas = { ...view, phase: "ideas", ideas: null, option: null, options: null, botDone: null, botTotal: null } as const;
  const { rerender } = render(<FixProgress view={ideas} stopping={false} onStop={() => {}} onKeep={() => {}} />);
  expect(step("ideas")).toHaveAttribute("data-state", "active");
  expect(step("testing")).toHaveTextContent(/^Testing with bots$/);
  rerender(<FixProgress view={{ ...view, phase: "retest", option: 1, options: 2 }} stopping={false} onStop={() => {}} onKeep={() => {}} />);
  expect(step("testing")).toHaveAttribute("data-state", "done");
  expect(step("testing")).toHaveTextContent(/^Testing with bots$/); // not the re-test's counter
  expect(step("retest")).toHaveTextContent("option 1 of 2");
});

test("before the first event the title is plain", () => {
  render(<FixProgress view={{ ...view, round: null, rounds: null, kind: null, phase: "ideas" }} stopping={false} onStop={() => {}} onKeep={() => {}} />);
  expect(screen.getByRole("heading", { name: "Fix round starting" })).toBeInTheDocument();
  expect(screen.queryByText(/rounds done/)).not.toBeInTheDocument();
});

test("Stop fixing calls back once; while stopping the strip says so and offers Keep fixing", () => {
  const onStop = vi.fn();
  const onKeep = vi.fn();
  const { rerender } = render(<FixProgress view={view} stopping={false} onStop={onStop} onKeep={onKeep} />);
  fireEvent.click(screen.getByRole("button", { name: "Stop fixing" }));
  expect(onStop).not.toHaveBeenCalled();
  fireEvent.click(within(screen.getByRole("dialog", { name: "Keep the map as it is now?" })).getByRole("button", { name: "Keep map and stop" }));
  expect(onStop).toHaveBeenCalledTimes(1);
  rerender(<FixProgress view={view} stopping onStop={onStop} onKeep={onKeep} />);
  expect(screen.queryByRole("button", { name: "Stop fixing" })).not.toBeInTheDocument();
  expect(within(screen.getByRole("status")).getByText(/Stopping after this round/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Keep fixing" }));
  expect(onKeep).toHaveBeenCalledTimes(1);
});

test("Stop fixing asks first; Cancel changes nothing", async () => {
  const onStop = vi.fn();
  render(<FixProgress view={view} stopping={false} onStop={onStop} onKeep={() => {}} />);
  fireEvent.click(screen.getByRole("button", { name: "Stop fixing" }));
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(onStop).not.toHaveBeenCalled();
  expect(screen.getByRole("button", { name: "Stop fixing" })).toBeInTheDocument();
});

test("a counter at 0 says why: it counts up as each option finishes", () => {
  const retest = { ...view, phase: "retest", option: 1, botDone: 0, botTotal: 6000 } as const;
  render(<FixProgress view={retest} stopping={false} onStop={() => {}} onKeep={() => {}} />);
  expect(step("retest")).toHaveTextContent("option 1 of 3, 0 of 6000 bot rounds, counts up as each option finishes");
});

const working = { ...view, phase: "ideas", ideas: null, option: null, options: null, botDone: null, botTotal: null } as const;

test("the newest lines of what the agent is doing are listed, the newest marked", () => {
  const lines = ["Asking the agent for ideas", "Checking: shrink the cover in the top left to 60%"];
  render(<FixProgress view={{ ...working, lines, lineCount: 2 }} stopping={false} onStop={() => {}} onKeep={() => {}} />);
  const list = screen.getByRole("list", { name: "What the agent is doing" });
  const items = within(list).getAllByRole("listitem");
  expect(items.map((i) => i.textContent)).toEqual(lines);
  expect(items[1]).toHaveAttribute("data-newest", "true");
  expect(items[0]).not.toHaveAttribute("data-newest");
});

test("no list before the first line", () => {
  render(<FixProgress view={working} stopping={false} onStop={() => {}} onKeep={() => {}} />);
  expect(screen.queryByRole("list", { name: "What the agent is doing" })).not.toBeInTheDocument();
});

test("a line that stays shows how long it has been there, and a new line starts the count again", () => {
  vi.useFakeTimers();
  try {
    const props = { stopping: false, onStop: () => {}, onKeep: () => {} };
    const { rerender } = render(<FixProgress view={{ ...working, lines: ["Asking the agent for ideas"], lineCount: 1 }} {...props} />);
    expect(screen.queryByText(/\d+ s$/)).not.toBeInTheDocument();
    act(() => void vi.advanceTimersByTime(23_000));
    expect(screen.getByText("23 s")).toBeInTheDocument();
    rerender(<FixProgress view={{ ...working, lines: ["Asking the agent for ideas", "Checking: move X 3 m left"], lineCount: 2 }} {...props} />);
    expect(screen.queryByText("23 s")).not.toBeInTheDocument();
  } finally {
    vi.useRealTimers();
  }
});
