import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { RunEvent } from "@/lib/api";
import { DEMO_LOCK, type DemoIndex, type DemoPath, type DemoStep } from "@/lib/demo";
import { OTHER_CHOICE } from "@/lib/demo-choice";
import { forgetDemoFiles } from "@/lib/demo-api";
import fixture from "@/lib/fix-round.fixture.json";
import { DemoClosedPage } from "./demo-start-page";
import { DemoRun } from "./demo-run";
import { SiteHeader } from "./site-header";
import { StartPage } from "./start-page";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/components/three-panel", () => ({ ThreePanel: () => <div>3D test scene</div> }));
vi.mock("@/components/hero-model", () => ({ HeroModel: () => <div>hero model</div> }));
vi.mock("@/lib/webgl", () => ({ useWebgl: () => true }));

const fetchMock = vi.fn();
const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } });
const layout = {
  version: 1,
  size_m: [80, 60],
  walls: [{ a: [0, 0], b: [10, 0] }],
  covers: [],
  markers: { spawn_a: [18, 26], spawn_b: [47, 19], objective: [44, 29] },
};
const CHOICES = ["move_spawn_b", "move_spawn_a", "skip"];
const INDEX: DemoIndex = {
  sketches: [{ id: "paper", title: "Paper sketch", note: "A map drawn in pen on paper.", photo: "/samples/paper-sketch.png", choices: CHOICES, paths: CHOICES, branch_round: 1 }],
};

const started = (stage: string): RunEvent => ({ event: "stage_started", data: { stage } });
const ran = (stage: string): RunEvent[] => [started(stage), { event: "stage_finished", data: { stage } }];
const outside = {
  interrupt_id: "q-read",
  kind: "outside",
  round: 0,
  question: "Is the tinted ground outside the map? Players can walk to it.",
  skip: "skip",
  options: [
    { id: "outside", label: "Outside the map" },
    { id: "map", label: "Part of the map" },
  ],
};

// A saved path: a reader question, read, check, playtest, fix round 1 (the branch), round 3, the scene.
function savedPath(choice: string): DemoPath {
  const events: RunEvent[] = [
    ...ran("read"),
    { event: "question", data: outside },
    ...ran("read"),
    ...ran("check"),
    ...ran("playtest"),
    ...ran("propose_fixes"),
    { event: "question", data: fixture.round1 as never },
    ...ran("apply"),
    started("propose_fixes"),
    { event: "question", data: fixture.round3 as never },
    ...ran("scene"),
    { event: "finished", data: { status: "done", cost_usd: 0 } },
  ];
  const step = (kind: DemoStep["kind"], cut: number, answer?: string): DemoStep => ({
    kind,
    cut,
    stages: events.slice(0, cut).filter((e) => e.event === "stage_started").length,
    version: cut > 2 ? 1 : null,
    check: null,
    playtest: null,
    ...(answer ? { answer } : {}),
  });
  const stages = events.filter((e) => e.event === "stage_started").map((e) => ({
    stage: (e.data as { stage: string }).stage, round: null, layout_version: 1, started: "", seconds: 1, cost_usd: 0, outcome: "done",
  }));
  return {
    sketch: "paper",
    choice,
    run: { id: "paper", created: "", updated: "", status: "done", stage: null, cost_usd: 0, error: null, question: null, layout: null, versions: [{ version: 1, stage: "read", note: "Read" }], stages, fix_rounds: "luna", model_mode: "record_missing" } as DemoPath["run"],
    events,
    steps: [
      step("photo", 0),
      step("question", 3, "outside"),
      step("read", 5),
      step("check", 7),
      step("playtest", 9),
      step("question", 12, choice),
      step("result", 14),
      step("question", 16, "add_cover_full"),
      step("scene", 19),
    ],
    layouts: { "1": layout as never },
    checks: {}, playtests: {}, rounds: {}, frames: {}, barriers: {},
    scene: { layout_version: 1, theme: "desert", themes: [{ name: "desert", glb: "", preview: "", sky: "#ffffff" }] },
    left_out: [],
    branch_round: 1,
  };
}

beforeEach(() => {
  vi.stubEnv("NEXT_PUBLIC_DEMO", "on");
  vi.stubGlobal("fetch", fetchMock);
  window.history.replaceState(null, "", "/runs/paper");
  fetchMock.mockImplementation(async (url: string) => {
    if (url === "/demo/index.json") return json(INDEX);
    const found = /^\/demo\/paper\/(\w+)\.json$/.exec(url);
    if (found) return json(savedPath(found[1]));
    return new Response("not found", { status: 404 });
  });
});
afterEach(() => {
  forgetDemoFiles();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  fetchMock.mockReset();
});

const bar = () => screen.getAllByRole("group", { name: "Demo steps" }).at(-1)!;
const next = () => fireEvent.click(within(bar()).getByRole("button", { name: "Next" }));

test("the demo start page lists the saved sketches to step through and has no way to upload, draw or start", async () => {
  render(<StartPage />);
  const open = await screen.findByRole("link", { name: "Step through the paper sketch" });
  expect(open).toHaveAttribute("href", "/runs/paper");
  expect(screen.getByText(/Fix round 1: 2 cards or Skip/)).toBeInTheDocument();
  expect(screen.getByText("This is a demo.")).toBeInTheDocument();
  for (const name of [/upload/i, /choose photo/i, /draw a map/i, /sample/i]) {
    expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();
  }
  expect(screen.queryByTestId("file-input")).not.toBeInTheDocument();
});

test("the demo start page says so when the saved runs cannot be loaded", async () => {
  fetchMock.mockRejectedValue(new TypeError("offline"));
  render(<StartPage />);
  expect(await screen.findByText("The saved runs couldn't be loaded.")).toBeInTheDocument();
});

test("the header marks the demo once, as big as the buttons beside it", () => {
  render(<SiteHeader />);
  const mark = screen.getByText("Demo");
  const evals = screen.getByRole("link", { name: "Evals" }).className;
  for (const size of ["h-7", "px-2.5", "text-[0.8rem]"]) {
    expect(mark.className).toContain(size);
    expect(evals).toContain(size);
  }
});

test("a visitor steps from the photo to the scene, picks round 1's second card, and nothing is sent", async () => {
  render(<DemoRun sketch="paper" />);
  expect(await screen.findByText("The photo the run starts from")).toBeInTheDocument();
  expect(screen.getByRole("img", { name: "The sketch photo the run starts from" })).toHaveAttribute("src", "/samples/paper-sketch.png");
  expect(screen.getByRole("link", { name: "Saved runs" })).toHaveAttribute("href", "/");
  expect(screen.queryByRole("link", { name: "New map" })).not.toBeInTheDocument();

  // The reader's question: the saved answer is picked; another one says what the full app would do.
  next();
  const read = await screen.findByRole("dialog");
  expect(within(read).getByRole("radio", { name: /^Outside the map/ })).toHaveAttribute("aria-checked", "true");
  fireEvent.click(within(read).getByRole("radio", { name: /^Part of the map/ }));
  expect(within(read).getAllByText(/In the full app this changes the map. The demo goes on with “Outside the map”/).length).toBeGreaterThan(0);
  fireEvent.click(within(read).getByRole("button", { name: "Send answer" }));
  expect(await screen.findByText("Read: the map as read")).toBeInTheDocument();
  const edit = await screen.findByRole("button", { name: "Edit map" });
  expect(edit).toBeDisabled();
  expect(document.getElementById("edit-locked")).toHaveTextContent(DEMO_LOCK);

  // Check, Playtest, then fix round 1: every card and Skip go on, Next waits, no Stop fixing.
  next();
  next();
  next();
  const round1 = await screen.findByRole("dialog");
  expect(within(round1).getByText("Fix round 1 of 4: your choice")).toBeInTheDocument();
  expect(within(bar()).getByRole("button", { name: "Next" })).toBeDisabled();
  expect(within(round1).queryByRole("button", { name: "Stop fixing" })).not.toBeInTheDocument();
  expect(within(round1).getByRole("button", { name: /Skip this round/ })).toBeEnabled();
  const approve = within(round1).getAllByRole("button", { name: /^Approve/ });
  expect(approve.every((b) => !(b as HTMLButtonElement).disabled)).toBe(true);
  fireEvent.click(approve[1]);
  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/demo/paper/move_spawn_a.json"));
  expect(await screen.findByText(/Round 1 approved/)).toBeInTheDocument();
  expect(screen.getByText("step 7 of 9")).toBeInTheDocument();

  // A later round: only the saved card goes on.
  next();
  const later = await screen.findByRole("dialog");
  const cards = within(later).getAllByTestId("fix-card");
  expect(within(cards[0]).getByRole("button", { name: /^Approve/ })).toBeEnabled();
  expect(within(cards[1]).getByRole("button", { name: /^Approve/ })).toBeDisabled();
  expect(within(cards[1]).getByText(OTHER_CHOICE)).toBeInTheDocument();
  expect(within(later).getByRole("button", { name: /Skip this round/ })).toBeDisabled();
  fireEvent.click(within(cards[0]).getByRole("button", { name: /^Approve/ }));

  expect(await screen.findByText("Scene: built in 3D")).toBeInTheDocument();
  expect(screen.getByText("The end of this path")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Card 2:/ })).toBeDisabled();
  expect(window.location.hash).toBe("#p=move_spawn_a&i=8");

  for (const [url, init] of fetchMock.mock.calls) {
    expect(String(url)).toMatch(/^\/demo\//);
    expect((init as RequestInit | undefined)?.method ?? "GET").toBe("GET");
  }
});

test("Back to fix round 1 lets the visitor choose again", async () => {
  window.history.replaceState(null, "", "/runs/paper#p=skip&i=6");
  render(<DemoRun sketch="paper" />);
  expect(await screen.findByText(/Round 1 skipped: the map stays v1/)).toBeInTheDocument();
  fireEvent.click(within(bar()).getByRole("button", { name: "Back" }));
  const round1 = await screen.findByRole("dialog");
  expect(within(round1).getByText("Fix round 1 of 4: your choice")).toBeInTheDocument();
  expect(screen.getByText("step 6 of 9+")).toBeInTheDocument();
});

test("a choice whose saved run can't be loaded keeps the visitor at the branch with a message", async () => {
  window.history.replaceState(null, "", "/runs/paper#i=5");
  render(<DemoRun sketch="paper" />);
  const round1 = await screen.findByRole("dialog");
  fetchMock.mockImplementation(async () => new Response("not found", { status: 404 }));
  fireEvent.click(within(round1).getAllByRole("button", { name: /^Approve/ })[1]);
  expect(await within(bar()).findByRole("alert")).toHaveTextContent("That choice's saved run couldn't be loaded. Try again in a moment.");
  expect(within(screen.getByRole("dialog")).getByText("Fix round 1 of 4: your choice")).toBeInTheDocument();
  expect(screen.getByText("step 6 of 9+")).toBeInTheDocument();
  expect(window.location.hash).toBe("#i=5");
});

test("a link with a choice to a step at or before the branch starts without the choice", async () => {
  for (const step of [2, 5]) {
    window.history.replaceState(null, "", `/runs/paper#p=skip&i=${step}`);
    const { unmount } = render(<DemoRun sketch="paper" />);
    expect(await screen.findByText(`step ${step + 1} of 9+`)).toBeInTheDocument();
    expect(window.location.hash).toBe(`#i=${step}`);
    unmount();
    forgetDemoFiles();
  }
  window.history.replaceState(null, "", "/runs/paper#p=skip&i=5");
  render(<DemoRun sketch="paper" />);
  const round1 = await screen.findByRole("dialog");
  expect(within(round1).getByText("Fix round 1 of 4: your choice")).toBeInTheDocument();
  expect(within(bar()).getByRole("button", { name: "Next" })).toBeDisabled();
  const approve = within(round1).getAllByRole("button", { name: /^Approve/ });
  expect(approve.every((b) => !(b as HTMLButtonElement).disabled)).toBe(true);
});

test("an unknown sketch is a not-found page", async () => {
  render(<DemoRun sketch="napkin" />);
  expect(await screen.findByText("This page doesn't exist")).toBeInTheDocument();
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
