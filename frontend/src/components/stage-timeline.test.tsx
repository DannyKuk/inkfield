import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { ApiError, type RunEvent } from "@/lib/api";
import { StageTimeline } from "./stage-timeline";

const started = (stage: string): RunEvent => ({ event: "stage_started", data: { stage } });
const finished = (stage: string): RunEvent => ({ event: "stage_finished", data: { stage } });

// The card of one stage, found by its heading text.
function card(name: string) {
  return screen.getByText(name).closest("[data-status]") as HTMLElement;
}

test("a new run shows five stages not started", () => {
  render(<StageTimeline events={[]} state="open" />);
  for (const name of ["Read", "Check", "Playtest", "Fix rounds", "Scene"]) {
    expect(card(name)).toHaveAttribute("data-status", "not_started");
  }
  expect(card("Fix rounds")).toHaveTextContent("Fixes you approve");
  expect(card("Fix rounds")).not.toHaveTextContent("Coming in M2");
});

test("before the first event there are skeletons, not stages", () => {
  render(<StageTimeline events={[]} state="connecting" />);
  expect(screen.queryByText("Read")).not.toBeInTheDocument();
});

test("done, running with progress, and not started stages", () => {
  const events: RunEvent[] = [
    started("read"),
    finished("read"),
    started("check"),
    { event: "progress", data: { stage: "check", progress: 0.4 } },
  ];
  render(<StageTimeline events={events} state="open" />);
  expect(card("Read")).toHaveAttribute("data-status", "done");
  expect(card("Check")).toHaveAttribute("data-status", "running");
  expect(within(card("Check")).getByRole("progressbar")).toHaveAttribute("aria-valuenow", "40");
  expect(card("Playtest")).toHaveAttribute("data-status", "not_started");
});

test("a stage that waits shows Answer question, which reopens the dialog", () => {
  const events: RunEvent[] = [
    started("read"),
    {
      event: "question",
      data: { interrupt_id: "q", round: 1, question: "Which?", options: [], skip: "skip" },
    },
  ];
  const onAnswer = vi.fn();
  render(<StageTimeline events={events} state="open" onAnswerQuestion={onAnswer} />);
  expect(card("Read")).toHaveAttribute("data-status", "waiting");
  fireEvent.click(screen.getByRole("button", { name: "Answer question" }));
  expect(onAnswer).toHaveBeenCalled();
});

test("an error fails its stage and shows the message with a way to start over", () => {
  const events: RunEvent[] = [
    started("read"),
    { event: "error", data: { stage: "read", message: "The photo could not be read." } },
  ];
  render(<StageTimeline events={events} state="closed" />);
  expect(card("Read")).toHaveAttribute("data-status", "failed");
  const alert = screen.getByRole("alert");
  expect(alert).toHaveTextContent("Read stopped with an error");
  expect(alert).toHaveTextContent("The photo could not be read.");
  expect(within(alert).getByRole("link", { name: "New map" })).toHaveAttribute("href", "/");
});

test("a run that stopped without finishing is not shown as a success", () => {
  const events: RunEvent[] = [
    started("playtest"),
    { event: "finished", data: { status: "stalled", cost_usd: 0 } },
  ];
  render(<StageTimeline events={events} state="closed" />);
  expect(card("Playtest")).toHaveAttribute("data-status", "stopped");
  const alert = screen.getByRole("alert");
  expect(alert).toHaveTextContent("The run stopped before it finished");
  expect(alert).not.toHaveTextContent("stalled");
});

test("a lost connection shows a status line while the stages stay", () => {
  render(<StageTimeline events={[started("read")]} state="reconnecting" />);
  expect(screen.getByRole("status")).toHaveTextContent("Connection lost, reconnecting…");
  expect(card("Read")).toHaveAttribute("data-status", "running");
});

test("a run that does not exist shows an error instead of stages", () => {
  const error = new ApiError(404, "run_not_found", "no such run");
  render(<StageTimeline events={[]} state="failed" error={error} />);
  expect(screen.getByRole("alert")).toHaveTextContent("We can't find this run.");
  expect(screen.queryByText("Read")).not.toBeInTheDocument();
});

test("the list scrolls in its own positioned box, so the sr-only progress label stays inside it", () => {
  render(<StageTimeline events={[started("read")]} state="open" />);
  const list = within(screen.getByRole("navigation", { name: "Stages" })).getByRole("list");
  expect(list).toHaveClass("overflow-x-auto", "relative");
});

test("a question that no stage owns can still be reopened", () => {
  const events: RunEvent[] = [
    started("mystery"),
    { event: "question", data: { interrupt_id: "q", round: 1, question: "?", options: [], skip: "skip" } },
  ];
  const onAnswer = vi.fn();
  render(<StageTimeline events={events} state="open" onAnswerQuestion={onAnswer} />);
  fireEvent.click(screen.getByRole("button", { name: "Answer question" }));
  expect(onAnswer).toHaveBeenCalled();
});

test("the fix stage reads Skipped when no round was needed and Done after rounds", () => {
  const skipped: RunEvent[] = [started("playtest"), finished("playtest"), started("scene")];
  const { unmount } = render(<StageTimeline events={skipped} state="open" />);
  expect(card("Fix rounds")).toHaveAttribute("data-status", "skipped");
  expect(card("Fix rounds")).toHaveTextContent("Skipped");
  unmount();
  const rounds: RunEvent[] = [
    started("propose_fixes"),
    finished("propose_fixes"),
    started("approve"),
    finished("approve"),
    started("apply"),
    finished("apply"),
    started("check"),
    finished("check"),
    started("playtest"),
    finished("playtest"),
    started("scene"),
  ];
  render(<StageTimeline events={rounds} state="open" />);
  expect(card("Fix rounds")).toHaveAttribute("data-status", "done");
  expect(card("Fix rounds")).toHaveTextContent("1 round done");
});

// The pencil note under a name, without the screen-reader sentence.
const shortNote = (name: string) => card(name).querySelector("[aria-hidden].font-mono")?.textContent;

test("each stage has a short pencil note under its name", () => {
  const events: RunEvent[] = [
    started("read"),
    finished("read"),
    started("check"),
    finished("check"),
    started("playtest"),
    { event: "progress", data: { stage: "playtest", progress: 0.63 } },
  ];
  const { rerender } = render(<StageTimeline events={events} state="open" />);
  expect(shortNote("Read")).toBe("done");
  expect(shortNote("Playtest")).toBe("63%");
  expect(shortNote("Scene")).toBe("");
  const asked: RunEvent[] = [
    ...events,
    finished("playtest"),
    started("approve"),
    { event: "question", data: { interrupt_id: "q", round: 1, question: "?", options: [], skip: "skip" } },
  ];
  rerender(<StageTimeline events={asked} state="open" onAnswerQuestion={() => {}} />);
  expect(shortNote("Fix rounds")).toBe("needs you");
  expect(screen.getByText("the run waits for one answer")).toHaveClass("hand-note");
  rerender(<StageTimeline events={asked} state="open" stopping />);
  expect(shortNote("Fix rounds")).toBe("stopping");
});

test("a drawn map's Read is skipped, in pencil", () => {
  render(<StageTimeline events={[started("check")]} state="open" />);
  expect(card("Read")).toHaveAttribute("data-status", "skipped");
  expect(shortNote("Read")).toBe("not needed");
  expect(screen.getByText("You drew this map, so there was nothing to read.")).toBeInTheDocument();
});

test("a run just created says Read is next; connecting says so", () => {
  const { rerender } = render(<StageTimeline events={[]} state="open" />);
  expect(shortNote("Read")).toBe("next");
  expect(shortNote("Check")).toBe("");
  expect(screen.getByText("The run was just created. Read starts in a moment.")).toBeInTheDocument();
  rerender(<StageTimeline events={[]} state="connecting" />);
  expect(screen.getByRole("status")).toHaveTextContent("Connecting to the run…");
  rerender(<StageTimeline events={[started("read"), finished("read")]} state="open" />);
  expect(shortNote("Check")).toBe("next");
});

test("finished stages are buttons that open their details; the rest are plain", () => {
  const onOpen = vi.fn();
  const events: RunEvent[] = [started("read"), finished("read"), started("check")];
  render(<StageTimeline events={events} state="open" openStage="read" onOpenStage={onOpen} />);
  const read = screen.getByRole("button", { name: /^Read/ });
  expect(read).toHaveAttribute("aria-expanded", "true");
  expect(read).toHaveAttribute("aria-controls", "stage-details");
  // Running and not started stages have no button.
  expect(screen.getAllByRole("button")).toHaveLength(1);
  fireEvent.click(read);
  expect(onOpen).toHaveBeenCalledWith(null);
});

test("a closed finished stage opens on click and is not tied to a panel", () => {
  const onOpen = vi.fn();
  render(<StageTimeline events={[started("read"), finished("read")]} state="open" openStage={null} onOpenStage={onOpen} />);
  const read = screen.getByRole("button", { name: /^Read/ });
  expect(read).toHaveAttribute("aria-expanded", "false");
  expect(read).not.toHaveAttribute("aria-controls");
  fireEvent.click(read);
  expect(onOpen).toHaveBeenCalledWith("read");
});

test("without a handler the stages stay plain", () => {
  render(<StageTimeline events={[started("read"), finished("read")]} state="open" />);
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
});

test("the strip floats over the model: only its cards take clicks, and the lines under it are cards too", () => {
  render(<StageTimeline events={[]} state="reconnecting" />);
  const nav = screen.getByRole("navigation", { name: "Stages" });
  expect(nav.parentElement).toHaveClass("pointer-events-none", "*:pointer-events-auto");
  expect(screen.getByText("Connection lost, reconnecting…").closest("p")).toHaveClass("bg-card", "border");
});
