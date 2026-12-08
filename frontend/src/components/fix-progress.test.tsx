import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { FixProgress as FixProgressEvent, RunEvent } from "@/lib/api";
import { deriveFixRound, type FixRoundView } from "@/lib/fix-progress";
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
  render(<FixProgress runId="r1" view={view} stopping={false} onStop={() => {}} onKeep={() => {}} />);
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
  const { rerender } = render(<FixProgress runId="r1" view={ideas} stopping={false} onStop={() => {}} onKeep={() => {}} />);
  expect(step("ideas")).toHaveAttribute("data-state", "active");
  expect(step("testing")).toHaveTextContent(/^Testing with bots$/);
  rerender(<FixProgress runId="r1" view={{ ...view, phase: "retest", option: 1, options: 2 }} stopping={false} onStop={() => {}} onKeep={() => {}} />);
  expect(step("testing")).toHaveAttribute("data-state", "done");
  expect(step("testing")).toHaveTextContent(/^Testing with bots$/); // not the re-test's counter
  expect(step("retest")).toHaveTextContent("option 1 of 2");
});

test("before the first event the title is plain", () => {
  render(<FixProgress runId="r1" view={{ ...view, round: null, rounds: null, kind: null, phase: "ideas" }} stopping={false} onStop={() => {}} onKeep={() => {}} />);
  expect(screen.getByRole("heading", { name: "Fix round starting" })).toBeInTheDocument();
  expect(screen.queryByText(/rounds done/)).not.toBeInTheDocument();
});

test("Stop fixing calls back once; while stopping the strip says so and offers Keep fixing", () => {
  const onStop = vi.fn();
  const onKeep = vi.fn();
  const { rerender } = render(<FixProgress runId="r1" view={view} stopping={false} onStop={onStop} onKeep={onKeep} />);
  fireEvent.click(screen.getByRole("button", { name: "Stop fixing" }));
  expect(onStop).not.toHaveBeenCalled();
  fireEvent.click(within(screen.getByRole("dialog", { name: "Keep the map as it is now?" })).getByRole("button", { name: "Keep map and stop" }));
  expect(onStop).toHaveBeenCalledTimes(1);
  rerender(<FixProgress runId="r1" view={view} stopping onStop={onStop} onKeep={onKeep} />);
  expect(screen.queryByRole("button", { name: "Stop fixing" })).not.toBeInTheDocument();
  expect(within(screen.getByRole("status")).getByText(/Stopping after this round/)).toBeInTheDocument();
  expect(screen.getByRole("status")).toHaveClass("ink-text");
  fireEvent.click(screen.getByRole("button", { name: "Keep fixing" }));
  expect(onKeep).toHaveBeenCalledTimes(1);
});

test("Stop fixing asks first; Cancel changes nothing", async () => {
  const onStop = vi.fn();
  render(<FixProgress runId="r1" view={view} stopping={false} onStop={onStop} onKeep={() => {}} />);
  fireEvent.click(screen.getByRole("button", { name: "Stop fixing" }));
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(onStop).not.toHaveBeenCalled();
  expect(screen.getByRole("button", { name: "Stop fixing" })).toBeInTheDocument();
});

test("a counter at 0 says why: it counts up after each finished part", () => {
  const retest = { ...view, phase: "retest", option: 1, botDone: 0, botTotal: 6000 } as const;
  render(<FixProgress runId="r1" view={retest} stopping={false} onStop={() => {}} onKeep={() => {}} />);
  expect(step("retest")).toHaveTextContent("option 1 of 3, 0 of 6000 bot rounds, counts up after each finished part");
});

const working = { ...view, phase: "ideas", ideas: null, option: null, options: null, botDone: null, botTotal: null } as const;

test("the newest lines of what the agent is doing are listed, the newest marked", () => {
  const lines = ["Asking the agent for ideas", "Checking: shrink the cover in the top left to 60%"];
  render(<FixProgress runId="r1" view={{ ...working, lines, lineCount: 2 }} stopping={false} onStop={() => {}} onKeep={() => {}} />);
  const list = screen.getByRole("list", { name: "What the agent is doing" });
  const items = within(list).getAllByRole("listitem");
  expect(items.map((i) => i.textContent)).toEqual(lines);
  expect(items[1]).toHaveAttribute("data-newest", "true");
  expect(items[0]).not.toHaveAttribute("data-newest");
});

test("no list before the first line", () => {
  render(<FixProgress runId="r1" view={working} stopping={false} onStop={() => {}} onKeep={() => {}} />);
  expect(screen.queryByRole("list", { name: "What the agent is doing" })).not.toBeInTheDocument();
});

test("a line that stays shows how long it has been there, and a new line starts the count again", () => {
  vi.useFakeTimers();
  try {
    const props = { stopping: false, onStop: () => {}, onKeep: () => {} };
    const { rerender } = render(<FixProgress runId="r1" view={{ ...working, lines: ["Asking the agent for ideas"], lineCount: 1 }} {...props} />);
    expect(screen.queryByText(/\d+ s$/)).not.toBeInTheDocument();
    act(() => void vi.advanceTimersByTime(23_000));
    expect(screen.getByText("23 s")).toBeInTheDocument();
    rerender(<FixProgress runId="r1" view={{ ...working, lines: ["Asking the agent for ideas", "Checking: move X 3 m left"], lineCount: 2 }} {...props} />);
    expect(screen.queryByText("23 s")).not.toBeInTheDocument();
  } finally {
    vi.useRealTimers();
  }
});

const fixEvent = (line: string | null, progress = 0): RunEvent => ({
  event: "progress",
  data: {
    stage: "propose_fixes",
    progress,
    round: 1,
    rounds: 4,
    round_kind: "spawns",
    phase: "ideas",
    option: null,
    options: null,
    bot_rounds_done: null,
    bot_rounds_total: null,
    line,
  } satisfies FixProgressEvent,
});

function Round({ events }: { events: RunEvent[] }) {
  const round = deriveFixRound(events);
  return round && <FixProgress runId="r1" view={round} stopping={false} onStop={() => {}} onKeep={() => {}} />;
}

test("a page opened mid-round replays the older lines at once, and the counter starts from now", () => {
  vi.useFakeTimers();
  try {
    vi.setSystemTime(new Date("2026-12-03T10:00:00Z"));
    const old: RunEvent[] = [
      { event: "stage_started", data: { stage: "propose_fixes" } },
      fixEvent("Asking the agent for ideas"),
      fixEvent("Checking: move X 3 m left", 0.05),
      fixEvent("The agent is reading the check", 0.1),
    ];
    vi.setSystemTime(new Date("2026-12-03T10:07:00Z")); // seven minutes after they were sent
    const { rerender } = render(<Round events={old} />);
    expect(screen.getByText("The agent is reading the check")).toHaveAttribute("data-newest", "true");
    expect(screen.queryByText(/^\d+ s$/)).not.toBeInTheDocument(); // not 420 s
    act(() => void vi.advanceTimersByTime(6_000));
    expect(screen.getByText("6 s")).toBeInTheDocument();
    rerender(<Round events={[...old, fixEvent("Checking: move spawn A 3 m left", 0.12)]} />);
    expect(screen.queryByText(/^\d+ s$/)).not.toBeInTheDocument(); // a new line starts again
    act(() => void vi.advanceTimersByTime(5_000));
    expect(screen.getByText("5 s")).toBeInTheDocument();
  } finally {
    vi.useRealTimers();
  }
});

test("options that play side by side are counted, with no single option number", () => {
  const together = { ...view, option: null, options: 3 };
  render(<FixProgress runId="r1" view={together} stopping={false} onStop={() => {}} onKeep={() => {}} />);
  expect(step("testing")).toHaveTextContent("3 options, 400 of 600 bot rounds");
  expect(step("testing")).not.toHaveTextContent(/option \d of/);
});

test("the seconds counter is hidden from screen readers, so the live lines are not read every second", () => {
  vi.useFakeTimers();
  try {
    const props = { stopping: false, onStop: () => {}, onKeep: () => {} };
    render(<FixProgress runId="r1" view={{ ...working, lines: ["Asking the agent for ideas"], lineCount: 1 }} {...props} />);
    act(() => void vi.advanceTimersByTime(7_000));
    const counter = screen.getByText("7 s");
    expect(counter.closest('[aria-hidden="true"]')).not.toBeNull();
    const list = screen.getByRole("list", { name: "What the agent is doing" });
    expect(list).toHaveAttribute("aria-live", "polite");
  } finally {
    vi.useRealTimers();
  }
});

test("minimise shrinks the panel to one line with the round and phase, and keeps Stop fixing", () => {
  sessionStorage.clear();
  render(<FixProgress runId="m1" view={view} stopping={false} onStop={() => {}} onKeep={() => {}} />);
  const button = screen.getByRole("button", { name: "Minimise fix round progress" });
  expect(button).toHaveAttribute("aria-expanded", "true");
  fireEvent.click(button);
  expect(step("ideas")).toBeNull();
  expect(screen.getByText("Round 2 · Testing with bots")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Stop fixing" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Open fix round progress" })).toHaveAttribute("aria-expanded", "false");
});

test("the choice survives a remount for the same run, and open restores the steps", () => {
  sessionStorage.clear();
  const props = { view, stopping: false, onStop: () => {}, onKeep: () => {} };
  const first = render(<FixProgress runId="m2" {...props} />);
  fireEvent.click(screen.getByRole("button", { name: "Minimise fix round progress" }));
  first.unmount();
  const other = render(<FixProgress runId="m3" {...props} />);
  expect(step("ideas")).not.toBeNull();
  other.unmount();
  render(<FixProgress runId="m2" {...props} />);
  expect(step("ideas")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Open fix round progress" }));
  expect(step("ideas")).toHaveAttribute("data-state", "done");
});

test("focus stays on the toggle after minimising and after opening", () => {
  sessionStorage.clear();
  render(<FixProgress runId="f1" view={view} stopping={false} onStop={() => {}} onKeep={() => {}} />);
  fireEvent.click(screen.getByRole("button", { name: "Minimise fix round progress" }));
  expect(screen.getByRole("button", { name: "Open fix round progress" })).toHaveFocus();
  fireEvent.click(screen.getByRole("button", { name: "Open fix round progress" }));
  expect(screen.getByRole("button", { name: "Minimise fix round progress" })).toHaveFocus();
});

test("from the compact line, Stop fixing asks first and then calls onStop", () => {
  sessionStorage.clear();
  const onStop = vi.fn();
  render(<FixProgress runId="s1" view={view} stopping={false} onStop={onStop} onKeep={() => {}} />);
  fireEvent.click(screen.getByRole("button", { name: "Minimise fix round progress" }));
  fireEvent.click(screen.getByRole("button", { name: "Stop fixing" }));
  expect(onStop).not.toHaveBeenCalled();
  fireEvent.click(within(screen.getByRole("dialog", { name: "Keep the map as it is now?" })).getByRole("button", { name: "Keep map and stop" }));
  expect(onStop).toHaveBeenCalledTimes(1);
});

test("minimised while stopping shows the note and Keep fixing calls onKeep", () => {
  sessionStorage.clear();
  const onKeep = vi.fn();
  render(<FixProgress runId="s2" view={view} stopping onStop={() => {}} onKeep={onKeep} />);
  fireEvent.click(screen.getByRole("button", { name: "Minimise fix round progress" }));
  expect(screen.getByText(/stopping after this round/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Keep fixing" }));
  expect(onKeep).toHaveBeenCalledTimes(1);
});
