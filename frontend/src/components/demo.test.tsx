import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { DemoClosedPage } from "./demo-start-page";
import { RunView } from "./run-view";
import { SiteHeader } from "./site-header";
import { StartPage } from "./start-page";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/components/three-panel", () => ({ ThreePanel: () => <div>3D test scene</div> }));
vi.mock("@/components/hero-model", () => ({ HeroModel: () => <div>hero model</div> }));
const run = vi.hoisted(() => ({ current: {} as Record<string, unknown> }));
vi.mock("@/lib/use-run-events", () => ({ useRunEvents: () => run.current }));

const fetchMock = vi.fn();
const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } });
const SAVED = [{ id: "abc123", title: "Paper sketch: three fix rounds", note: "Spawns move, then X." }];

beforeEach(() => {
  vi.stubEnv("NEXT_PUBLIC_DEMO", "on");
  vi.stubGlobal("fetch", fetchMock);
  fetchMock.mockResolvedValue(json({ runs: SAVED }));
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  fetchMock.mockReset();
});

test("the demo start page lists the saved runs and has no way to upload, draw or start", async () => {
  render(<StartPage />);
  const open = await screen.findByRole("link", { name: "Open Paper sketch: three fix rounds" });
  expect(open).toHaveAttribute("href", "/runs/abc123");
  expect(screen.getByText("This is a demo.")).toBeInTheDocument();
  expect(fetchMock.mock.calls[0][0]).toMatch(/\/demo$/);
  for (const name of [/upload/i, /choose photo/i, /draw a map/i, /sample/i]) {
    expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();
  }
  expect(screen.queryByTestId("file-input")).not.toBeInTheDocument();
});

test("the demo start page says so when the server cannot be reached", async () => {
  fetchMock.mockRejectedValue(new TypeError("offline"));
  render(<StartPage />);
  expect(await screen.findByText("The saved runs couldn't be loaded.")).toBeInTheDocument();
});

test("the header marks the demo", () => {
  render(<SiteHeader />);
  expect(screen.getByText("Demo")).toBeInTheDocument();
});

test("a saved run says it is a demo, never asks a question and locks the map editor", async () => {
  run.current = {
    state: "open",
    events: [
      { id: 1, event: "stage_started", data: { stage: "check" } },
      {
        id: 2,
        event: "question",
        data: { interrupt_id: "q1", round: 1, question: "Pick a card", skip: "skip", options: [{ id: "o1", label: "Move X" }] },
      },
    ],
    question: {
      interrupt_id: "q1",
      round: 1,
      question: "Pick a card",
      skip: "skip",
      options: [{ id: "o1", label: "Move X" }],
    },
    ended: null,
    error: null,
  };
  render(<RunView runId="abc123" />);
  expect(screen.getByText("Demo: a saved run, read-only")).toBeInTheDocument();
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(screen.queryByText("Pick a card")).not.toBeInTheDocument();
});

test("the draw page is closed in the demo", () => {
  render(<DemoClosedPage />);
  expect(screen.getByText(/Drawing a map is turned off here/)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Back to the saved runs" })).toHaveAttribute("href", "/");
});

test("outside the demo the start page is the full one", () => {
  vi.stubEnv("NEXT_PUBLIC_DEMO", "");
  render(<StartPage />);
  expect(screen.getByRole("button", { name: "Upload a photo" })).toBeInTheDocument();
  expect(screen.queryByText("Demo")).not.toBeInTheDocument();
});
