import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { AppShell } from "./app-shell";
import { ThreePanel } from "./three-panel";
import type { KillZones, RunEvent, Scene } from "@/lib/api";
import type { Layout } from "@/lib/layout";
import { PREVIEW_DELAY_MS } from "@/lib/use-preview-barriers";

// jsdom has no WebGL: the viewer is a stand-in, and its own test covers what it does.
vi.mock("@/lib/webgl", () => ({ useWebgl: () => true }));
const viewer = vi.hoisted(() => ({ fail: false }));
vi.mock("@/components/three-viewer", () => ({
  default: ({
    runId,
    scene,
    layout,
    barriers,
    rules,
    pickedRule,
    onPickRule,
    killZones,
    removed,
    notice,
    watchVersion,
  }: {
    runId: string;
    scene: Scene | null;
    layout: { version: number } | null;
    barriers: unknown[] | null;
    rules: { id: number }[] | null;
    pickedRule: number | null;
    onPickRule?: (id: number) => void;
    killZones: KillZones | null;
    removed: { covers: unknown[]; walls: unknown[] } | null;
    notice: ReactNode;
    watchVersion?: number | null;
  }) => {
    if (viewer.fail) throw new Error("WebGL is not available");
    return (
      <div>
        <div data-testid="viewer">
          {runId} {scene ? `${scene.theme} ${scene.themes.map((t) => t.name).join(",")}` : "no-scene"}
        </div>
        <span data-testid="layout-version">{layout ? layout.version : "none"}</span>
        <span data-testid="rules">{rules ? rules.map((r) => r.id).join(",") : "none"}</span>
        <button onClick={() => onPickRule?.(7)}>pick 7</button>
        <span data-testid="picked">{pickedRule ?? "none"}</span>
        <span data-testid="barriers">{barriers ? barriers.length : "none"}</span>
        <span data-testid="kill-zones">{killZones ? killZones.counts.flat().join(",") : "none"}</span>
        <span data-testid="removed">{removed ? `${removed.covers.length} covers ${removed.walls.length} walls` : "none"}</span>
        <span data-testid="watch">{watchVersion ?? "none"}</span>
        {notice}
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

const done = (stage: string): RunEvent => ({ event: "stage_finished", data: { stage } });
const read = done("read");
const started: RunEvent = { event: "stage_started", data: { stage: "scene" } };
const finished = done("scene");
const failed: RunEvent = { event: "error", data: { stage: "scene", message: "Blender exited with code 3" } };

interface Server {
  versions?: { version: number }[];
  layout?: { version: number } | null;
  scenes?: (Scene | "fail")[];
  playtest?: { layout_version: number; kill_zones: KillZones } | null;
  check?: { layout_version: number; barriers?: unknown[]; rules?: { id: number }[] } | null;
  /** The answer to POST /check of a previewed After layout. */
  checkLayout?: { barriers: unknown[] } | "fail";
}

// The run has layout versions 1 and 2 unless a test says otherwise.
function serve({ versions = [{ version: 1 }, { version: 2 }], layout = { version: 1 }, scenes = [], playtest = null, check = null, checkLayout }: Server) {
  const notFound = () => new Response(JSON.stringify({ error: { code: "not_ready", message: "no" } }), { status: 404 });
  const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
    const url = String(input);
    if (init?.method === "POST" && url.endsWith("/check")) {
      return checkLayout && checkLayout !== "fail" ? new Response(JSON.stringify(checkLayout)) : notFound();
    }
    if (url.endsWith("/runs/r1")) return new Response(JSON.stringify({ id: "r1", versions, layout }));
    if (url.endsWith("/scene")) {
      const next = scenes.shift();
      return next === "fail" || next === undefined ? notFound() : new Response(JSON.stringify(next));
    }
    if (url.endsWith("/check") && check) return new Response(JSON.stringify(check));
    if (url.endsWith("/playtest") && playtest) return new Response(JSON.stringify(playtest));
    return notFound();
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const sceneCalls = (fetchMock: ReturnType<typeof serve>) =>
  fetchMock.mock.calls.filter((c) => String(c[0]).endsWith("/scene")).length;

beforeEach(() => {
  viewer.fail = false;
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

test("before the map is read it shows the empty table and asks for nothing", () => {
  const fetchMock = serve({});
  render(<ThreePanel runId="r1" events={[]} />);
  expect(screen.getByRole("group", { name: /3D view/ })).toBeInTheDocument();
  expect(screen.getByText("The model appears here once the map is read.")).toBeInTheDocument();
  expect(screen.queryByTestId("viewer")).not.toBeInTheDocument();
  expect(fetchMock).not.toHaveBeenCalled();
});

test("once the map is read the ink model opens, long before the scene stage", async () => {
  const fetchMock = serve({});
  render(<ThreePanel runId="r1" events={[read]} />);
  expect(await screen.findByTestId("viewer")).toHaveTextContent("r1 no-scene");
  expect(screen.getByTestId("layout-version")).toHaveTextContent("1");
  expect(sceneCalls(fetchMock)).toBe(0);
});

test("while the scene stage runs the ink model stays, with a note that the scene is building", async () => {
  const fetchMock = serve({});
  render(<ThreePanel runId="r1" events={[read, started]} />);
  expect(await screen.findByTestId("viewer")).toHaveTextContent("no-scene");
  expect(screen.getByRole("status")).toHaveTextContent("Building the 3D scene…");
  expect(screen.getByRole("status")).toHaveTextContent("The ink model stays usable meanwhile.");
  expect(sceneCalls(fetchMock)).toBe(0);
});

test("when the scene stage fails it says so with the reason, and the ink model keeps working", async () => {
  const fetchMock = serve({});
  render(<ThreePanel runId="r1" events={[read, started, failed]} />);
  expect(await screen.findByTestId("viewer")).toHaveTextContent("no-scene");
  expect(screen.getByRole("alert")).toHaveTextContent("The 3D scene couldn't be built");
  expect(screen.getByRole("alert")).toHaveTextContent("Blender exited with code 3");
  expect(screen.getByRole("alert")).toHaveTextContent("The ink model and the 2D map still work.");
  expect(sceneCalls(fetchMock)).toBe(0);
});

test("when the scene is done it asks for the scene once and hands it to the viewer", async () => {
  const fetchMock = serve({ scenes: [SCENE] });
  render(<ThreePanel runId="r1" events={[read, started, finished]} />);
  await waitFor(() => expect(screen.getByTestId("viewer")).toHaveTextContent("r1 desert desert,industrial"));
  expect(sceneCalls(fetchMock)).toBe(1);
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

test("a scene that was already done when the page opened loads the same way", async () => {
  serve({ scenes: [SCENE] });
  render(<ThreePanel runId="r1" events={[read, started, finished, { event: "finished", data: { status: "done", cost_usd: 0 } }]} />);
  await waitFor(() => expect(screen.getByTestId("viewer")).toHaveTextContent("desert"));
});

test("a scene built from an older layout version is not handed over, and the panel says why", async () => {
  serve({ versions: [{ version: 1 }, { version: 2 }, { version: 3 }], scenes: [SCENE] });
  render(<ThreePanel runId="r1" events={[read, started, finished]} />);
  expect(await screen.findByText("The themed scenes are for an earlier version of the map.")).toBeInTheDocument();
  expect(screen.getByTestId("viewer")).toHaveTextContent("no-scene");
});

test("a scene built from the newest layout version is shown", async () => {
  serve({ versions: [{ version: 2 }, { version: 1 }], scenes: [SCENE] });
  render(<ThreePanel runId="r1" events={[read, started, finished]} />);
  await waitFor(() => expect(screen.getByTestId("viewer")).toHaveTextContent("desert"));
});

test("if the scene can't be fetched it offers Try again, which asks once more", async () => {
  const fetchMock = serve({ scenes: ["fail", SCENE] });
  render(<ThreePanel runId="r1" events={[read, started, finished]} />);
  expect(await screen.findByText("The themed scenes didn't load")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await waitFor(() => expect(screen.getByTestId("viewer")).toHaveTextContent("desert"));
  expect(sceneCalls(fetchMock)).toBe(2);
});

test("if WebGL fails, only the 3D panel shows a message and the 2D panel stays", async () => {
  viewer.fail = true;
  serve({ scenes: [SCENE] });
  vi.spyOn(console, "error").mockImplementation(() => {}); // React logs the caught error
  render(<AppShell timeline={null} plan={<p>2D plan</p>} viewer={<ThreePanel runId="r1" events={[read, started, finished]} />} />);
  await waitFor(() => expect(screen.getByText(/3D view unavailable/)).toBeInTheDocument());
  expect(screen.getByText("2D plan")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Inkfield" })).toBeInTheDocument();
});

test("the scene's note is not repeated above the view; the rules sheet has the failing rules", async () => {
  const note = "No more rounds: rule 9 still fails. The scene is built from this map.";
  serve({ scenes: [{ ...SCENE, note }] });
  render(<ThreePanel runId="r1" events={[read, started, finished]} />);
  await waitFor(() => expect(screen.getByTestId("viewer")).toHaveTextContent("desert"));
  expect(screen.queryByText(note)).not.toBeInTheDocument();
});

test("kill zones reach the viewer only when the bots played the newest layout", async () => {
  const kill_zones: KillZones = { cell_m: 2, cols: 2, rows: 1, counts: [[3, 1]] };
  serve({ playtest: { layout_version: 2, kill_zones } });
  render(<ThreePanel runId="r1" events={[read, done("check"), done("playtest")]} />);
  await waitFor(() => expect(screen.getByTestId("kill-zones")).toHaveTextContent("3,1"));
});

test("kill zones from an older layout are left out", async () => {
  const kill_zones: KillZones = { cell_m: 2, cols: 2, rows: 1, counts: [[3, 1]] };
  const fetchMock = serve({ playtest: { layout_version: 1, kill_zones } });
  render(<ThreePanel runId="r1" events={[read, done("check"), done("playtest")]} />);
  await screen.findByTestId("viewer");
  await waitFor(() => expect(fetchMock.mock.calls.some((c) => String(c[0]).endsWith("/playtest"))).toBe(true));
  expect(screen.getByTestId("kill-zones")).toHaveTextContent("none");
});

const FENCE = [[[0, 0], [5, 0]]];

test("the map's barriers reach the viewer when the check was of the newest layout", async () => {
  serve({ versions: [{ version: 1 }], check: { layout_version: 1, barriers: FENCE } });
  render(<ThreePanel runId="r1" events={[read, done("check")]} />);
  await waitFor(() => expect(screen.getByTestId("barriers")).toHaveTextContent("1"));
});

test("barriers of an older layout, or a check without any, are left out", async () => {
  const fetchMock = serve({ versions: [{ version: 1 }, { version: 2 }], check: { layout_version: 1, barriers: FENCE } });
  render(<ThreePanel runId="r1" events={[read, done("check")]} />);
  await screen.findByTestId("viewer");
  await waitFor(() => expect(fetchMock.mock.calls.some((c) => String(c[0]).endsWith("/check"))).toBe(true));
  expect(screen.getByTestId("barriers")).toHaveTextContent("none");
});

test("the rule results of the newest layout reach the viewer for the notes, with the picked rule and the pick", async () => {
  const onPickRule = vi.fn();
  serve({ versions: [{ version: 1 }], check: { layout_version: 1, rules: [{ id: 2 }, { id: 5 }] } });
  render(<ThreePanel runId="r1" events={[read, done("check")]} pickedRule={5} onPickRule={onPickRule} />);
  await waitFor(() => expect(screen.getByTestId("rules")).toHaveTextContent("2,5"));
  expect(screen.getByTestId("picked")).toHaveTextContent("5");
  fireEvent.click(screen.getByRole("button", { name: "pick 7" }));
  expect(onPickRule).toHaveBeenCalledWith(7);
});

test("rule results of an older layout give no notes", async () => {
  const fetchMock = serve({ versions: [{ version: 1 }, { version: 2 }], check: { layout_version: 1, rules: [{ id: 2 }] } });
  render(<ThreePanel runId="r1" events={[read, done("check")]} />);
  await screen.findByTestId("viewer");
  await waitFor(() => expect(fetchMock.mock.calls.some((c) => String(c[0]).endsWith("/check"))).toBe(true));
  expect(screen.getByTestId("rules")).toHaveTextContent("none");
});

test("after an edit the scene of the older layout is put away until a new one is built", async () => {
  const versions = [{ version: 1 }, { version: 2 }];
  serve({ versions, scenes: [SCENE] });
  const events = [read, started, finished];
  const { rerender } = render(<ThreePanel runId="r1" events={events} />);
  await waitFor(() => expect(screen.getByTestId("viewer")).toHaveTextContent("desert"));

  versions.push({ version: 3 }); // the saved edit
  rerender(<ThreePanel runId="r1" events={[...events, { event: "edited", data: { version: 3 } }]} />);
  await waitFor(() => expect(screen.getByTestId("viewer")).toHaveTextContent("no-scene"));
});

test("a scene fetched before the layout moved on is not handed over", async () => {
  const versions = [{ version: 1 }, { version: 2 }];
  serve({ versions, scenes: [SCENE] });
  const events = [read, started, finished];
  const { rerender } = render(<ThreePanel runId="r1" events={events} />);
  await waitFor(() => expect(screen.getByTestId("viewer")).toHaveTextContent("desert"));

  versions.push({ version: 3 }); // a newer layout, while the scene stage still reads as done
  rerender(<ThreePanel runId="r1" events={[...events, done("apply")]} />);
  expect(await screen.findByText("The themed scenes are for an earlier version of the map.")).toBeInTheDocument();
  expect(screen.getByTestId("viewer")).toHaveTextContent("no-scene");
});

// Answers the run's GETs in turn (the last one repeats) and the scene with SCENE_3, built for layout version 3.
function serveRuns(runs: ({ versions: { version: number }[] } | "fail")[]) {
  const scene3 = { ...SCENE, layout_version: 3 };
  const fetchMock = vi.fn<typeof fetch>(async (input) => {
    const url = String(input);
    if (url.endsWith("/runs/r1")) {
      const next = runs.length > 1 ? runs.shift()! : runs[0];
      return next === "fail"
        ? new Response(JSON.stringify({ error: { code: "internal", message: "no" } }), { status: 500 })
        : new Response(JSON.stringify({ id: "r1", layout: { version: 1 }, ...next }));
    }
    if (url.endsWith("/scene")) return new Response(JSON.stringify(scene3));
    return new Response(JSON.stringify({ error: { code: "not_ready", message: "no" } }), { status: 404 });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

test("a map that couldn't be loaded offers Try again, which loads it", async () => {
  serveRuns(["fail", { versions: [{ version: 1 }] }]);
  render(<ThreePanel runId="r1" events={[read]} />);
  expect(await screen.findByText("The map couldn't be loaded.")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByTestId("viewer")).toHaveTextContent("no-scene");
});

test("a failed refresh doesn't call a newer scene out of date, and offers Try again", async () => {
  serveRuns([{ versions: [{ version: 1 }, { version: 2 }] }, "fail", { versions: [{ version: 1 }, { version: 2 }, { version: 3 }] }]);
  const { rerender } = render(<ThreePanel runId="r1" events={[read]} />);
  await screen.findByTestId("viewer");

  // A fix moves the map to version 3, but fetching it fails: the panel still holds versions 1 and 2.
  rerender(<ThreePanel runId="r1" events={[read, done("apply")]} />);
  expect(await screen.findByText("The map couldn't be refreshed")).toBeInTheDocument();

  rerender(<ThreePanel runId="r1" events={[read, done("apply"), started, finished]} />);
  await waitFor(() => expect(screen.getByTestId("viewer")).toHaveTextContent("desert"));
  expect(screen.queryByText(/earlier version of the map/)).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await waitFor(() => expect(screen.queryByText("The map couldn't be refreshed")).not.toBeInTheDocument());
  expect(screen.getByTestId("viewer")).toHaveTextContent("desert");
});

test("a fix card's preview swaps the layout for its After, without the Now map's zones and notes", async () => {
  const kill_zones: KillZones = { cell_m: 2, cols: 2, rows: 1, counts: [[3, 1]] };
  const check = { layout_version: 2, barriers: FENCE, rules: [{ id: 2 }] };
  serve({ layout: { version: 2 }, playtest: { layout_version: 2, kill_zones }, check });
  const events = [read, done("check"), done("playtest")];
  const after = { version: 9 } as unknown as Layout;
  const { rerender } = render(<ThreePanel runId="r1" events={events} />);
  await waitFor(() => expect(screen.getByTestId("kill-zones")).toHaveTextContent("3,1"));
  await waitFor(() => expect(screen.getByTestId("rules")).toHaveTextContent("2"));
  rerender(<ThreePanel runId="r1" events={events} preview={{ id: "option_1", label: "Move spawn B 4 m up", layout: after }} />);
  expect(screen.getByTestId("layout-version")).toHaveTextContent("9");
  expect(screen.getByTestId("kill-zones")).toHaveTextContent("none");
  expect(screen.getByTestId("rules")).toHaveTextContent("none");
  expect(screen.getByRole("status")).toHaveTextContent("After: Move spawn B 4 m up");
  rerender(<ThreePanel runId="r1" events={events} preview={null} />);
  expect(screen.getByTestId("layout-version")).toHaveTextContent("2");
  expect(screen.getByTestId("kill-zones")).toHaveTextContent("3,1");
  expect(screen.getByTestId("rules")).toHaveTextContent("2");
  expect(screen.getByTestId("barriers")).toHaveTextContent("1");
  expect(screen.queryByText(/After:/)).not.toBeInTheDocument();
});

test("a previewed card with its Now map hands the removed pieces to the model, and none once it is gone", async () => {
  serve({ layout: { version: 2 } });
  const events = [read];
  const square = (x: number) => [[x, 0], [x + 4, 0], [x + 4, 4], [x, 4]];
  const before = { version: 2, size_m: [60, 40], walls: [], covers: [{ points: square(10), height: "low" }], markers: { spawn_a: [1, 1], spawn_b: [50, 30], objective: [30, 20] } } as unknown as Layout;
  const after = { ...before, version: 9, covers: [] } as unknown as Layout;
  const { rerender } = render(<ThreePanel runId="r1" events={events} preview={{ id: "o", label: "Drop cover", layout: after }} />);
  await waitFor(() => expect(screen.getByTestId("removed")).toBeInTheDocument());
  expect(screen.getByTestId("removed")).toHaveTextContent("none");
  rerender(<ThreePanel runId="r1" events={events} preview={{ id: "o", label: "Drop cover", layout: after, before, actions: [{ action: "remove_cover", index: 0 }] }} />);
  expect(screen.getByTestId("removed")).toHaveTextContent("1 covers 0 walls");
  rerender(<ThreePanel runId="r1" events={events} preview={null} />);
  expect(screen.getByTestId("removed")).toHaveTextContent("none");
});

const AFTER_FENCES = [FENCE[0], FENCE[0], FENCE[0]];

async function previewOnMapWithFence(checkLayout: Server["checkLayout"]) {
  const check = { layout_version: 2, barriers: FENCE, rules: [{ id: 2 }] };
  const fetchMock = serve({ layout: { version: 2 }, check, checkLayout });
  const events = [read, done("check")];
  const preview = { id: "fence_all", label: "Fence all openings", layout: { version: 9 } as unknown as Layout };
  const view = render(<ThreePanel runId="r1" events={events} />);
  await waitFor(() => expect(screen.getByTestId("barriers")).toHaveTextContent("1"));
  view.rerender(<ThreePanel runId="r1" events={events} preview={preview} />);
  return { fetchMock, view, events, preview };
}

const checkPosts = (fetchMock: ReturnType<typeof serve>) =>
  fetchMock.mock.calls.filter((c) => c[1]?.method === "POST" && String(c[0]).endsWith("/check"));

test("a preview keeps the map's barriers at first, then draws the After layout's own", async () => {
  const { fetchMock, view, events, preview } = await previewOnMapWithFence({ barriers: AFTER_FENCES });
  expect(screen.getByTestId("barriers")).toHaveTextContent("1");
  await waitFor(() => expect(screen.getByTestId("barriers")).toHaveTextContent("3"));
  expect(checkPosts(fetchMock)).toHaveLength(1);
  expect(JSON.parse(String(checkPosts(fetchMock)[0][1]?.body))).toEqual({ layout: preview.layout });

  // Leaving the card shows Now's barriers again; pointing at it again asks nothing more.
  view.rerender(<ThreePanel runId="r1" events={events} preview={null} />);
  expect(screen.getByTestId("barriers")).toHaveTextContent("1");
  view.rerender(<ThreePanel runId="r1" events={events} preview={preview} />);
  expect(screen.getByTestId("barriers")).toHaveTextContent("3");
  expect(checkPosts(fetchMock)).toHaveLength(1);
});

test("a preview whose check fails keeps the map's barriers", async () => {
  const { fetchMock } = await previewOnMapWithFence("fail");
  await waitFor(() => expect(checkPosts(fetchMock)).toHaveLength(1));
  expect(screen.getByTestId("barriers")).toHaveTextContent("1");
});

test("pointing away before the delay is over asks nothing", async () => {
  const { fetchMock, view, events } = await previewOnMapWithFence({ barriers: AFTER_FENCES });
  view.rerender(<ThreePanel runId="r1" events={events} preview={null} />);
  await new Promise((r) => setTimeout(r, PREVIEW_DELAY_MS * 2));
  expect(checkPosts(fetchMock)).toHaveLength(0);
  expect(screen.getByTestId("barriers")).toHaveTextContent("1");
});

test("the run's newest layout reaches the viewer", async () => {
  serve({ layout: { version: 7 }, scenes: [SCENE] });
  render(<ThreePanel runId="r1" events={[read, started, finished]} />);
  expect(await screen.findByTestId("layout-version")).toHaveTextContent("7");
});

test("the bots' rounds can be watched on the scene only when the bots played the scene's map, and not over a card's preview", async () => {
  const kill_zones: KillZones = { cell_m: 2, cols: 2, rows: 1, counts: [[3, 1]] };
  serve({ scenes: [SCENE], playtest: { layout_version: 2, kill_zones } });
  const events = [read, done("check"), done("playtest"), started, finished];
  const { rerender } = render(<ThreePanel runId="r1" events={events} />);
  await waitFor(() => expect(screen.getByTestId("watch")).toHaveTextContent("2"));
  rerender(<ThreePanel runId="r1" events={events} preview={{ id: "option_1", label: "Move spawn B 4 m up", layout: { version: 9 } as unknown as Layout }} />);
  expect(screen.getByTestId("watch")).toHaveTextContent("none");
});

test("no watching before the scene is built, or when the bots played an older map", async () => {
  const kill_zones: KillZones = { cell_m: 2, cols: 2, rows: 1, counts: [[3, 1]] };
  serve({ playtest: { layout_version: 2, kill_zones } });
  render(<ThreePanel runId="r1" events={[read, done("check"), done("playtest")]} />);
  await waitFor(() => expect(screen.getByTestId("kill-zones")).toHaveTextContent("3,1"));
  expect(screen.getByTestId("watch")).toHaveTextContent("none");
  cleanup();

  serve({ scenes: [SCENE], playtest: { layout_version: 1, kill_zones } });
  render(<ThreePanel runId="r1" events={[read, done("check"), done("playtest"), started, finished]} />);
  await waitFor(() => expect(screen.getByTestId("viewer")).toHaveTextContent("desert"));
  expect(screen.getByTestId("watch")).toHaveTextContent("none");
});
