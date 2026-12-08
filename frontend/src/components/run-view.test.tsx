import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import { ApiError } from "@/lib/api";
import { RunView } from "./run-view";

// The 3D scene has its own test (needs WebGL, which jsdom lacks).
vi.mock("@/components/three-panel", () => ({ ThreePanel: () => <div>3D test scene</div> }));

// jsdom has no EventSource: each test sets the run's events.
const run = vi.hoisted(() => ({
  current: {} as Record<string, unknown>,
}));
vi.mock("@/lib/use-run-events", () => ({ useRunEvents: () => run.current }));
const gl = vi.hoisted(() => ({ on: true }));
vi.mock("@/lib/webgl", () => ({ useWebgl: () => gl.on }));

beforeEach(() => {
  run.current = { state: "open", events: [], question: null, ended: null, error: null };
  gl.on = true;
  document.documentElement.classList.remove("dark");
  localStorage.clear();
});

test("shell shows the header, the five stages, the model and the plan sheet", () => {
  render(<RunView runId="r1" />);
  expect(screen.getByRole("heading", { name: "Inkfield" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "New map" })).toHaveAttribute("href", "/");
  for (const stage of ["Read", "Check", "Playtest", "Fix rounds", "Scene"]) {
    expect(screen.getByText(stage)).toBeInTheDocument();
  }
  expect(screen.getByRole("region", { name: "Plan and rules" })).toHaveTextContent("The map appears here once the sketch is read.");
  expect(screen.getByRole("region", { name: "3D model" })).toContainElement(screen.getByText("3D test scene"));
  expect(screen.queryByRole("note")).not.toBeInTheDocument();
  expect(screen.getByRole("main")).toHaveAttribute("data-layout", "model");
});

test("without WebGL the model is never mounted and the plan takes its place with a note", () => {
  gl.on = false;
  render(<RunView runId="r1" />);
  expect(screen.queryByText("3D test scene")).not.toBeInTheDocument();
  expect(screen.queryByRole("region", { name: "3D model" })).not.toBeInTheDocument();
  expect(screen.getByRole("note")).toHaveTextContent("The 3D model needs WebGL");
  expect(screen.getByRole("region", { name: "Plan and rules" })).toBeInTheDocument();
  expect(screen.getByRole("main")).toHaveAttribute("data-webgl", "off");
});

test("a run the server doesn't know shows the not-found page", () => {
  run.current = { state: "failed", events: [], question: null, ended: null, error: new ApiError(404, "run_not_found", "no such run") };
  render(<RunView runId="gone" />);
  expect(screen.getByRole("heading", { name: "This page doesn't exist" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "New map" })).toHaveAttribute("href", "/");
  expect(screen.queryByRole("navigation", { name: "Stages" })).not.toBeInTheDocument();
});

test("the theme button toggles the dark class and remembers the choice", () => {
  render(<RunView runId="r1" />);
  const button = screen.getByRole("button", { name: /light and dark theme/ });
  fireEvent.click(button);
  expect(document.documentElement).toHaveClass("dark");
  expect(localStorage.getItem("theme")).toBe("dark");
  fireEvent.click(button);
  expect(document.documentElement).not.toHaveClass("dark");
  expect(localStorage.getItem("theme")).toBe("light");
});

const block = {
  interrupt_id: "q1",
  round: 0,
  question: "Is this a room or a solid block?",
  skip: "skip",
  options: [
    { id: "room", label: "Room with a missing door" },
    { id: "block", label: "Solid block" },
  ],
};
const waiting = (q = block) => ({
  state: "open",
  events: [
    { id: 1, event: "stage_started", data: { stage: "read" } },
    { id: 2, event: "question", data: q },
  ],
  question: q,
  ended: null,
  error: null,
});

test("the timeline follows the run's events", () => {
  run.current = {
    ...waiting(),
    events: [
      { id: 1, event: "stage_started", data: { stage: "read" } },
      { id: 2, event: "stage_finished", data: { stage: "read" } },
      { id: 3, event: "stage_started", data: { stage: "check" } },
    ],
    question: null,
  };
  render(<RunView runId="r1" />);
  const stages = screen.getByRole("navigation", { name: "Stages" });
  expect(stages).toHaveTextContent("Done");
  expect(stages).toHaveTextContent("Running");
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

test("a pending question opens the dialog and the answer is posted to the run", async () => {
  const fetchMock = vi.fn().mockResolvedValue(new Response("{}", { status: 202 }));
  vi.stubGlobal("fetch", fetchMock);
  run.current = waiting();
  render(<RunView runId="r 1" />);
  fireEvent.click(await screen.findByRole("radio", { name: /^Solid block/ }));
  expect(fetchMock).not.toHaveBeenCalled(); // pick first, then Send
  fireEvent.click(screen.getByRole("button", { name: "Send answer" }));
  expect(fetchMock).toHaveBeenCalledTimes(1);
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toMatch(/\/runs\/r%201\/answer$/);
  expect(JSON.parse(init.body)).toEqual({ interrupt_id: "q1", answer: "block" });
  expect(await screen.findByRole("radio", { name: /^Solid block/ })).toBeDisabled();
  vi.unstubAllGlobals();
});

test("a send that fails shows the error and lets the user try again", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("offline")));
  run.current = waiting();
  render(<RunView runId="r1" />);
  fireEvent.click(await screen.findByRole("radio", { name: /^Solid block/ }));
  fireEvent.click(screen.getByRole("button", { name: "Send answer" }));
  expect(await screen.findByText("Couldn't send your answer. Try again.")).toBeInTheDocument();
  expect(screen.getByRole("radio", { name: /^Solid block/ })).toBeEnabled();
  expect(screen.getByRole("button", { name: "Send answer" })).toBeEnabled();
  vi.unstubAllGlobals();
});

test("Esc hides the dialog and Answer question brings it back", async () => {
  run.current = waiting();
  render(<RunView runId="r1" />);
  fireEvent.keyDown(await screen.findByRole("dialog"), { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  fireEvent.click(screen.getByRole("button", { name: "Answer question" }));
  expect(await screen.findByRole("dialog")).toBeInTheDocument();
});
