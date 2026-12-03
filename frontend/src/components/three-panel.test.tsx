import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { AppShell } from "./app-shell";
import { ThreePanel } from "./three-panel";
import type { RunEvent, Scene } from "@/lib/api";

// jsdom has no WebGL: the viewer is a stand-in, and its own test covers what it does.
vi.mock("@/lib/webgl", () => ({ useWebgl: () => true }));
const viewer = vi.hoisted(() => ({ fail: false }));
vi.mock("@/components/three-viewer", () => ({
  default: ({ runId, scene, layout }: { runId: string; scene: Scene; layout?: { version: number } | null }) => {
    if (viewer.fail) throw new Error("WebGL is not available");
    return (
      <div data-testid="viewer">
        {runId} {scene.theme} {scene.themes.map((t) => t.name).join(",")}
        <span data-testid="layout-version">{layout ? layout.version : "none"}</span>
      </div>
    );
  },
}));

const SCENE: Scene = {
  layout_version: 2,
  theme: "desert",
  themes: [
    { name: "desert", glb: "/runs/r1/scene/desert.glb", preview: "/runs/r1/scene/desert.png", sky: "#eee0cc" },
    { name: "industrial", glb: "/runs/r1/scene/industrial.glb", preview: "/runs/r1/scene/industrial.png", sky: "#c4cfd9" },
  ],
};

const started: RunEvent = { event: "stage_started", data: { stage: "scene" } };
const finished: RunEvent = { event: "stage_finished", data: { stage: "scene" } };
const failed: RunEvent = { event: "error", data: { stage: "scene", message: "Blender exited with code 3" } };

// The run has layout versions 1 and 2 unless a test says otherwise.
function answers(...replies: (Scene | "fail")[]) {
  return answersWith([{ version: 1 }, { version: 2 }], ...replies);
}

function answersWith(versions: { version: number }[], ...replies: (Scene | "fail")[]) {
  const fetchMock = vi.fn<typeof fetch>(async (input) => {
    if (String(input).endsWith("/runs/r1")) return new Response(JSON.stringify({ id: "r1", versions }));
    const next = replies.shift();
    if (next === "fail" || next === undefined) {
      return new Response(JSON.stringify({ error: { code: "not_ready", message: "no" } }), { status: 404 });
    }
    return new Response(JSON.stringify(next));
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

beforeEach(() => {
  viewer.fail = false;
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

test("before the scene stage it says the map comes later and asks for nothing", () => {
  const fetchMock = answers(SCENE);
  render(<ThreePanel runId="r1" events={[]} />);
  expect(screen.getByRole("group", { name: /3D view/ })).toBeInTheDocument();
  expect(screen.getByText("The 3D map appears when the scene is built.")).toBeInTheDocument();
  expect(fetchMock).not.toHaveBeenCalled();
});

test("while the scene stage runs it shows a skeleton with a message", () => {
  const fetchMock = answers(SCENE);
  render(<ThreePanel runId="r1" events={[started]} />);
  expect(screen.getByText("Building the 3D scene…")).toBeInTheDocument();
  expect(fetchMock).not.toHaveBeenCalled();
});

test("when the scene stage fails it says so with the reason, and the viewer never loads", () => {
  const fetchMock = answers(SCENE);
  render(<ThreePanel runId="r1" events={[started, failed]} />);
  expect(screen.getByRole("alert")).toHaveTextContent("The 3D scene couldn't be built");
  expect(screen.getByRole("alert")).toHaveTextContent("Blender exited with code 3");
  expect(fetchMock).not.toHaveBeenCalled();
});

test("when the scene is done it asks the API for the scene once and opens the viewer", async () => {
  const fetchMock = answers(SCENE);
  render(<ThreePanel runId="r1" events={[started, finished]} />);
  expect(screen.getByText("Loading model…")).toBeInTheDocument();
  expect(await screen.findByTestId("viewer")).toHaveTextContent("r1 desert desert,industrial");
  expect(fetchMock).toHaveBeenCalledTimes(2);
  expect(fetchMock.mock.calls.map((c) => String(c[0])).some((u) => /\/runs\/r1\/scene$/.test(u))).toBe(true);
});

test("a scene that was already done when the page opened loads the same way", async () => {
  answers(SCENE);
  render(<ThreePanel runId="r1" events={[started, finished, { event: "finished", data: { status: "done", cost_usd: 0 } }]} />);
  expect(await screen.findByTestId("viewer")).toBeInTheDocument();
});

test("a scene built from an older layout version is not shown", async () => {
  answersWith([{ version: 1 }, { version: 2 }, { version: 3 }], SCENE);
  render(<ThreePanel runId="r1" events={[started, finished]} />);
  expect(await screen.findByText("The 3D map is for an earlier version of the map.")).toBeInTheDocument();
  expect(screen.queryByTestId("viewer")).not.toBeInTheDocument();
});

test("a scene built from the newest layout version is shown", async () => {
  answersWith([{ version: 2 }, { version: 1 }], SCENE);
  render(<ThreePanel runId="r1" events={[started, finished]} />);
  expect(await screen.findByTestId("viewer")).toBeInTheDocument();
});

test("if the scene can't be fetched it offers Try again, which asks once more", async () => {
  const fetchMock = answers("fail", SCENE);
  render(<ThreePanel runId="r1" events={[started, finished]} />);
  expect(await screen.findByText("The model didn't load")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByTestId("viewer")).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledTimes(4);
});

test("if WebGL fails, only the 3D panel shows a message and the 2D panel stays", async () => {
  viewer.fail = true;
  answers(SCENE);
  vi.spyOn(console, "error").mockImplementation(() => {}); // React logs the caught error
  render(<AppShell timeline={null} plan={<p>2D plan</p>} viewer={<ThreePanel runId="r1" events={[started, finished]} />} />);
  await waitFor(() => expect(screen.getByText(/3D view unavailable/)).toBeInTheDocument());
  expect(screen.getByText("2D plan")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Inkfield" })).toBeInTheDocument();
});

test("a scene with a note shows it above the viewer", async () => {
  const note = "No more rounds: the goal was not met. The scene is built from this map.";
  answers({ ...SCENE, note });
  render(<ThreePanel runId="r1" events={[started, finished]} />);
  expect(await screen.findByTestId("viewer")).toBeInTheDocument();
  expect(screen.getByText(note)).toBeInTheDocument();
});

test("a scene without a note shows no note line", async () => {
  answers({ ...SCENE, note: null });
  render(<ThreePanel runId="r1" events={[started, finished]} />);
  expect(await screen.findByTestId("viewer")).toBeInTheDocument();
  expect(screen.queryByText(/No more rounds/)).not.toBeInTheDocument();
});

test("the run's newest layout reaches the viewer", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn<typeof fetch>(async (input) =>
      String(input).endsWith("/runs/r1")
        ? new Response(JSON.stringify({ id: "r1", versions: [{ version: 1 }, { version: 2 }], layout: { version: 7 } }))
        : new Response(JSON.stringify(SCENE)),
    ),
  );
  render(<ThreePanel runId="r1" events={[started, finished]} />);
  expect(await screen.findByTestId("layout-version")).toHaveTextContent("7");
});
