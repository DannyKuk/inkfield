import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import Ajv2020 from "ajv/dist/2020";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { Group, type Mesh, type MeshBasicMaterial, type Object3D } from "three";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import ThreeViewer from "./three-viewer";
import type { KillZones, Scene } from "@/lib/api";
import type { Layout } from "@/lib/layout";
import { ClearanceContext, SidesContext, StripContext } from "@/lib/model-clearance";
import { applyRealCss } from "@/test/real-css";

// jsdom has no WebGL: the scene is a stand-in that shows which model, overlay, sky and mode it was given.
const lock = vi.hoisted(() => vi.fn());
const seen = vi.hoisted(() => ({ model: null as Object3D | null }));
vi.mock("@/components/three-scene", () => ({
  default: ({
    model,
    overlay,
    sky,
    theme,
    mode,
    lockRef,
    frame,
  }: {
    model: Object3D;
    overlay: Object3D | null;
    sky: string | null;
    theme?: string | null;
    mode: string;
    lockRef: { current: (() => void) | null };
    frame?: { top: number; left?: number; right?: number };
  }) => {
    lockRef.current = lock;
    seen.model = model;
    return (
      <div data-testid="scene" data-frame-top={frame?.top} data-frame-left={frame?.left} data-frame-right={frame?.right}>
        {model.name} {sky ?? "clear"} {mode} {overlay?.name ?? "no-overlay"} look:{theme ?? "none"}
      </div>
    );
  },
}));

// Each load is held until the test finishes or fails it.
interface Load {
  url: string;
  progress: (fraction: number | null) => void;
  finish: () => void;
  fail: () => void;
  cancelled: boolean;
}
const loads = vi.hoisted(() => ({ list: [] as Load[] }));
vi.mock("@/lib/load-model", () => ({
  loadModel: (url: string, progress: Load["progress"]) => {
    const load = { url, progress, cancelled: false } as Load;
    const done = new Promise<Object3D>((resolve, reject) => {
      load.finish = () => {
        const model = new Group();
        model.name = url.split("/").pop()!;
        resolve(model);
      };
      load.fail = () => reject(new Error("network"));
    });
    loads.list.push(load);
    return { done, cancel: () => (load.cancelled = true) };
  },
}));

const SCENE: Scene = {
  layout_version: 1,
  theme: "industrial",
  themes: [
    { name: "industrial", glb: "", preview: "", sky: "#111111" },
    { name: "desert", glb: "", preview: "", sky: "#222222" },
  ],
};

const LAYOUT: Layout = JSON.parse(
  readFileSync(resolve(process.cwd(), "../backend/tests/fixtures/digital-sketch.layout.json"), "utf8"),
);

const ZONES: KillZones = { cell_m: 2, cols: 2, rows: 1, counts: [[3, 1]] };

beforeEach(() => {
  loads.list = [];
  lock.mockClear();
  seen.model = null;
  // jsdom has no 2D canvas: the ink model is drawn without its letter badges.
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
});

afterEach(() => {
  vi.restoreAllMocks();
  document.documentElement.classList.remove("dark");
  document.documentElement.removeAttribute("style");
  Object.defineProperty(document, "fullscreenEnabled", { configurable: true, value: undefined });
});

async function settle(load: Load, how: "finish" | "fail" = "finish") {
  await act(async () => {
    load[how]();
    await Promise.resolve();
  });
}

const button = (name: string) => screen.getByRole("button", { name });

test("with a layout it shows the ink model on the clear table, before any scene exists", () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} />);
  expect(screen.getByTestId("scene")).toHaveTextContent("ink clear orbit");
  expect(button("Ink")).toHaveAttribute("aria-pressed", "true");
  // The themed looks are there but off until the scene stage has built them.
  expect(button("Industrial")).toBeDisabled();
  expect(button("Desert")).toBeDisabled();
  expect(loads.list).toHaveLength(0);
  expect(screen.queryByRole("button", { name: "Download .glb" })).not.toBeInTheDocument();
});

test("picking a themed look downloads it with progress while the ink model stays on screen", async () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} scene={SCENE} />);
  expect(screen.getByTestId("scene")).toHaveTextContent("ink clear");
  fireEvent.click(button("Industrial"));
  expect(loads.list.map((l) => l.url)).toEqual(["http://localhost:8000/runs/r1/scene/industrial.glb"]);
  expect(screen.getByText("Loading the Industrial model…")).toBeInTheDocument();
  expect(screen.getByTestId("scene")).toHaveTextContent("ink clear");

  act(() => loads.list[0].progress(0.4));
  expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "40");

  await settle(loads.list[0]);
  expect(screen.queryByText(/Loading the/)).not.toBeInTheDocument();
  expect(screen.getByTestId("scene")).toHaveTextContent("industrial.glb #111111 orbit");
  expect(screen.getByTestId("scene")).toHaveTextContent("look:industrial");

  fireEvent.click(button("Ink"));
  expect(screen.getByTestId("scene")).toHaveTextContent("ink clear");
  expect(screen.getByTestId("scene")).toHaveTextContent("look:none");
  expect(loads.list).toHaveLength(1);
});

test("without a layout the scene's first theme loads, and switching keeps the old model until the next is in", async () => {
  render(<ThreeViewer runId="r1" scene={SCENE} />);
  expect(screen.queryByRole("button", { name: "Ink" })).not.toBeInTheDocument();
  expect(loads.list.map((l) => l.url)).toEqual(["http://localhost:8000/runs/r1/scene/industrial.glb"]);
  expect(screen.queryByTestId("scene")).not.toBeInTheDocument();
  await settle(loads.list[0]);
  expect(button("Industrial")).toHaveAttribute("aria-pressed", "true");

  fireEvent.click(button("Desert"));
  expect(loads.list[1].url).toMatch(/\/runs\/r1\/scene\/desert\.glb$/);
  expect(screen.getByText("Loading the Desert model…")).toBeInTheDocument();
  expect(screen.getByTestId("scene")).toHaveTextContent("#111111");

  await settle(loads.list[1]);
  expect(screen.getByTestId("scene")).toHaveTextContent("desert.glb #222222 orbit");

  // Back to a look already loaded: no second download.
  fireEvent.click(button("Industrial"));
  expect(loads.list).toHaveLength(2);
  expect(screen.getByTestId("scene")).toHaveTextContent("industrial.glb #111111");
});

test("a scene with one theme and no layout has no look switch", async () => {
  render(<ThreeViewer runId="r1" scene={{ layout_version: 1, theme: "industrial", themes: [SCENE.themes[0]] }} />);
  await settle(loads.list[0]);
  expect(screen.queryByRole("button", { name: "Desert" })).not.toBeInTheDocument();
});

test("Walk shows the hint, Top and Orbit each have their own", () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} />);
  expect(screen.getByText(/Drag to orbit, scroll to zoom/)).toBeInTheDocument();

  fireEvent.click(button("Walk"));
  expect(screen.getByText("Walk: click to start. WASD to move, mouse to look, Esc to stop.")).toBeInTheDocument();
  expect(screen.getByTestId("scene")).toHaveTextContent("walk");

  fireEvent.click(button("Top"));
  expect(screen.getByTestId("scene")).toHaveTextContent("top");
  expect(screen.getByText(/Top view/)).toBeInTheDocument();

  fireEvent.click(button("Orbit"));
  expect(screen.getByTestId("scene")).toHaveTextContent("orbit");
  expect(screen.queryByText(/Walk: click to start/)).not.toBeInTheDocument();
});

test("the ink look sits on the graph-paper table, which keeps its colour in fullscreen too", () => {
  const { container } = render(<ThreeViewer runId="r1" layout={LAYOUT} />);
  expect(container.firstElementChild).toHaveClass("bg-background", "bg-graph");
});

test("the hints sit on paper chips", () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} />);
  const hint = screen.getByText(/Drag to orbit/);
  expect(hint).toHaveClass("bg-card");
  expect(hint.className).not.toMatch(/bg-background/);
});

test("a failed download shows an alert with Try again, which downloads again", async () => {
  render(<ThreeViewer runId="r1" scene={SCENE} />);
  await settle(loads.list[0], "fail");
  expect(screen.getByRole("alert")).toHaveTextContent("The model didn't load");
  expect(screen.queryByText(/Loading the/)).not.toBeInTheDocument();

  fireEvent.click(button("Try again"));
  expect(loads.list).toHaveLength(2);
  expect(loads.list[1].url).toBe(loads.list[0].url);
  await settle(loads.list[1]);
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(screen.getByTestId("scene")).toBeInTheDocument();
});

test("leaving the page cancels a download that is still running", () => {
  const { unmount } = render(<ThreeViewer runId="r1" scene={SCENE} />);
  unmount();
  expect(loads.list[0].cancelled).toBe(true);
});

test("coming back to a theme that failed downloads it again, with progress and no alert", async () => {
  render(<ThreeViewer runId="r1" scene={SCENE} />);
  await settle(loads.list[0]); // industrial is on screen
  fireEvent.click(button("Desert"));
  await settle(loads.list[1], "fail");
  expect(screen.getByRole("alert")).toHaveTextContent("The model didn't load");

  fireEvent.click(button("Industrial"));
  expect(screen.queryByRole("alert")).not.toBeInTheDocument(); // industrial is loaded

  fireEvent.click(button("Desert"));
  expect(loads.list).toHaveLength(3);
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  act(() => loads.list[2].progress(0.25));
  expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "25");
  await settle(loads.list[2]);
  expect(screen.getByTestId("scene")).toHaveTextContent("desert.glb #222222");
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

test("a download left behind that then fails changes nothing", async () => {
  render(<ThreeViewer runId="r1" scene={SCENE} />);
  fireEvent.click(button("Desert")); // industrial is still loading
  expect(loads.list[0].cancelled).toBe(true);
  act(() => loads.list[0].progress(0.9));
  await settle(loads.list[0], "fail");
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(screen.getByRole("progressbar")).not.toHaveAttribute("aria-valuenow", "90");

  await settle(loads.list[1]);
  expect(screen.queryByText(/Loading the/)).not.toBeInTheDocument();
  expect(screen.getByTestId("scene")).toHaveTextContent("desert.glb #222222");
});

test("the mouse is captured only by a click on the walk overlay", () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} scene={SCENE} />);
  fireEvent.click(button("Desert")); // any other click in Orbit
  fireEvent.click(button("Walk"));
  expect(lock).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText(/Walk: click to start/));
  expect(lock).toHaveBeenCalledTimes(1);
});

test("kill zones are on the model by default and the toggle hides them", () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} killZones={ZONES} />);
  expect(button("Kill zones")).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByTestId("scene")).toHaveTextContent("kill_zones");
  fireEvent.click(button("Kill zones"));
  expect(button("Kill zones")).toHaveAttribute("aria-pressed", "false");
  expect(screen.getByTestId("scene")).toHaveTextContent("no-overlay");
});

test("removed pieces replace the kill zones on the ink model while a card is previewed, and the zones come back", () => {
  const removed = { covers: [[[2, 2], [4, 2], [4, 4], [2, 4]] as [number, number][]], walls: [] };
  const { rerender } = render(<ThreeViewer runId="r1" layout={LAYOUT} killZones={ZONES} />);
  expect(screen.getByTestId("scene")).toHaveTextContent("kill_zones");
  rerender(<ThreeViewer runId="r1" layout={LAYOUT} killZones={null} removed={removed} />);
  expect(screen.getByTestId("scene")).toHaveTextContent("removed_pieces");
  rerender(<ThreeViewer runId="r1" layout={LAYOUT} killZones={ZONES} removed={null} />);
  expect(screen.getByTestId("scene")).toHaveTextContent("kill_zones");
  expect(screen.getByTestId("scene")).not.toHaveTextContent("removed_pieces");
});

test("without bot results there is no kill-zone toggle", () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} killZones={{ cell_m: 2, cols: 1, rows: 1, counts: [[0]] }} />);
  expect(screen.queryByRole("button", { name: "Kill zones" })).not.toBeInTheDocument();
});

test("the ink is redrawn in the blueprint colours when the page turns dark", async () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} />);
  const edges = () => {
    let found: Mesh | undefined;
    seen.model!.traverse((node) => node.name === "ink_edges" && (found = node as Mesh));
    return `#${(found!.material as MeshBasicMaterial).color.getHexString()}`;
  };
  expect(edges()).toBe("#1a1d3a");
  await act(async () => {
    document.documentElement.style.setProperty("--foreground", "#e7ebf5");
    document.documentElement.classList.add("dark");
    await Promise.resolve();
  });
  expect(edges()).toBe("#e7ebf5");
});

test("fullscreen is offered where the browser has it, on the viewer itself, and follows Esc", async () => {
  Object.defineProperty(document, "fullscreenEnabled", { configurable: true, value: true });
  const request = vi.fn(async () => {});
  HTMLElement.prototype.requestFullscreen = request;
  const exit = vi.fn(async () => {});
  document.exitFullscreen = exit;
  const { container } = render(<ThreeViewer runId="r1" layout={LAYOUT} />);
  const root = container.firstElementChild!;

  fireEvent.click(button("Fullscreen"));
  expect(request.mock.contexts[0]).toBe(root);

  Object.defineProperty(document, "fullscreenElement", { configurable: true, value: root });
  fireEvent(document, new Event("fullscreenchange"));
  fireEvent.click(button("Exit fullscreen"));
  expect(exit).toHaveBeenCalled();

  // Esc leaves fullscreen without the button.
  Object.defineProperty(document, "fullscreenElement", { configurable: true, value: null });
  fireEvent(document, new Event("fullscreenchange"));
  expect(button("Fullscreen")).toBeInTheDocument();
});

test("without fullscreen in the browser there is no button", () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} />);
  expect(screen.queryByRole("button", { name: "Fullscreen" })).not.toBeInTheDocument();
});

test("a notice from the panel sits over the model", () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} notice={<p>Building the 3D scene…</p>} />);
  expect(screen.getByText("Building the 3D scene…")).toBeInTheDocument();
  expect(screen.getByTestId("scene")).toBeInTheDocument();
});

test("the downloads stay off until the model and the layout are there, and the layout file follows the schema", async () => {
  const validate = new Ajv2020({ strict: false }).compile(
    JSON.parse(readFileSync(resolve(process.cwd(), "../docs/layout.schema.json"), "utf8")),
  );
  let saved: Blob | undefined;
  URL.createObjectURL = (blob: Blob | MediaSource) => ((saved = blob as Blob), "blob:layout");
  URL.revokeObjectURL = () => {};
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

  render(<ThreeViewer runId="r1" scene={SCENE} layout={LAYOUT} />);
  expect(button("Download layout JSON")).toBeEnabled();
  fireEvent.click(button("Industrial"));
  expect(button("Download .glb")).toBeDisabled();

  await settle(loads.list[0]);
  expect(button("Download .glb")).toBeEnabled();

  fireEvent.click(button("Download layout JSON"));
  const parsed: unknown = JSON.parse(await saved!.text());
  expect(validate(parsed), JSON.stringify(validate.errors)).toBe(true);
  expect(parsed).toEqual(LAYOUT);
});

async function clickGlb(fetchMock: ReturnType<typeof vi.fn>) {
  await act(async () => {
    fireEvent.click(button("Download .glb"));
    await fetchMock.mock.results.at(-1)?.value;
  });
}

test("the .glb is fetched and saved under the run and theme name, for each theme", async () => {
  const names: string[] = [];
  const saved: Blob[] = [];
  URL.createObjectURL = (blob: Blob | MediaSource) => (saved.push(blob as Blob), "blob:glb");
  URL.revokeObjectURL = () => {};
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    names.push(this.download);
  });
  const fetchMock = vi.fn(async (url: string) => new Response(`glb:${url}`));
  vi.stubGlobal("fetch", fetchMock);

  render(<ThreeViewer runId="r1" scene={SCENE} />);
  await settle(loads.list[0]);
  await clickGlb(fetchMock);
  expect(fetchMock).toHaveBeenLastCalledWith("http://localhost:8000/runs/r1/scene/industrial.glb");
  expect(names).toEqual(["r1-industrial.glb"]);

  fireEvent.click(button("Desert"));
  expect(button("Download .glb")).toBeDisabled();
  await settle(loads.list[1]);
  await clickGlb(fetchMock);
  expect(fetchMock).toHaveBeenLastCalledWith("http://localhost:8000/runs/r1/scene/desert.glb");
  expect(names).toEqual(["r1-industrial.glb", "r1-desert.glb"]);
  expect(await saved[1].text()).toContain("desert.glb");
  vi.unstubAllGlobals();
});

test("a .glb that can't be fetched says so and saves nothing", async () => {
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  const fetchMock = vi.fn(async () => new Response("no", { status: 404 }));
  vi.stubGlobal("fetch", fetchMock);
  render(<ThreeViewer runId="r1" scene={SCENE} />);
  await settle(loads.list[0]);
  await clickGlb(fetchMock);
  expect(screen.getByRole("alert")).toHaveTextContent("The .glb couldn't be downloaded");
  expect(click).not.toHaveBeenCalled();
  vi.unstubAllGlobals();
});

test("without a layout the layout download is off", () => {
  render(<ThreeViewer runId="r1" scene={SCENE} />);
  expect(button("Download layout JSON")).toBeDisabled();
});

test("a scene rebuilt for a newer layout is downloaded again, not taken from before", async () => {
  const { rerender } = render(<ThreeViewer runId="r1" layout={LAYOUT} scene={SCENE} />);
  fireEvent.click(button("Industrial"));
  await settle(loads.list[0]);
  expect(screen.getByTestId("scene")).toHaveTextContent("industrial.glb");

  rerender(<ThreeViewer runId="r1" layout={LAYOUT} scene={{ ...SCENE, layout_version: 2 }} />);
  expect(loads.list).toHaveLength(2);
  expect(screen.getByText("Loading the Industrial model…")).toBeInTheDocument();
  expect(screen.getByTestId("scene")).toHaveTextContent("ink clear"); // the old file is not shown
  await settle(loads.list[1]);
  expect(screen.getByTestId("scene")).toHaveTextContent("industrial.glb");
});

test("a download that failed for an older layout doesn't show its alert over the rebuilt scene's download", async () => {
  const { rerender } = render(<ThreeViewer runId="r1" layout={LAYOUT} scene={SCENE} />);
  fireEvent.click(button("Industrial"));
  await settle(loads.list[0], "fail");
  expect(screen.getByRole("alert")).toHaveTextContent("The model didn't load");

  rerender(<ThreeViewer runId="r1" layout={LAYOUT} scene={{ ...SCENE, layout_version: 2 }} />);
  expect(loads.list).toHaveLength(2);
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(screen.getByText("Loading the Industrial model…")).toBeInTheDocument();
  await settle(loads.list[1]);
  expect(screen.getByTestId("scene")).toHaveTextContent("industrial.glb");
});

test("a new question takes the viewer out of fullscreen, so its dialog can be seen", () => {
  const exit = vi.fn(async () => {});
  document.exitFullscreen = exit;
  const { container, rerender } = render(<ThreeViewer runId="r1" layout={LAYOUT} interrupt={0} />);
  Object.defineProperty(document, "fullscreenElement", { configurable: true, value: container.firstElementChild });
  rerender(<ThreeViewer runId="r1" layout={LAYOUT} interrupt={0} />);
  expect(exit).not.toHaveBeenCalled();
  rerender(<ThreeViewer runId="r1" layout={LAYOUT} interrupt={1} />);
  expect(exit).toHaveBeenCalledTimes(1);
  Object.defineProperty(document, "fullscreenElement", { configurable: true, value: null });
});

test("only the controls take clicks: the boxes around them let drags through to the model", async () => {
  const { container } = render(<ThreeViewer runId="r1" layout={LAYOUT} scene={SCENE} />);
  // The real stylesheet: a parent's child rule and the child's own rule meet in the cascade.
  await applyRealCss(container);
  const clicks = (el: Element) => getComputedStyle(el).pointerEvents;
  expect(clicks(screen.getByTestId("model-toolbar"))).toBe("none");
  const camera = screen.getByRole("group", { name: "Camera" });
  expect(clicks(camera.parentElement!)).toBe("none");
  expect(clicks(camera)).toBe("auto");
  expect(clicks(screen.getByRole("group", { name: "Look" }))).toBe("auto");
  const layoutButton = button("Download layout JSON");
  expect(clicks(layoutButton.parentElement!)).toBe("none");
  expect(clicks(layoutButton)).toBe("auto");
});

test("the camera fit keeps the map out from under the stage strip, and the sheets still start below the toolbar only", () => {
  const strip = document.createElement("nav");
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    const rect = this === strip ? { top: 28, bottom: 120 } : this.hasAttribute("data-look") ? { top: 20, bottom: 600, width: 800, height: 580 } : {};
    return { x: 0, y: 0, left: 0, right: 0, width: 0, height: 0, top: 0, bottom: 0, toJSON() {}, ...rect };
  });
  const reported: { left: number; right: number }[] = [];
  render(
    <ClearanceContext.Provider value={(c) => reported.push(c)}>
      <StripContext.Provider value={{ el: strip, set: () => {} }}>
        <ThreeViewer runId="r1" layout={LAYOUT} />
      </StripContext.Provider>
    </ClearanceContext.Provider>,
  );
  // The strip ends 100 px below the model's top, plus a gap; the toolbar fallback is 32 px, plus a gap.
  expect(screen.getByTestId("scene")).toHaveAttribute("data-frame-top", "108");
  expect(reported.at(-1)).toEqual({ left: 48, right: 48 });
});

test("the fit holds still when the strip card shrinks again (a progress bar goes), and lets go when the strip leaves the model", () => {
  const bottoms = new Map<Element, number>();
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    const rect = bottoms.has(this) ? { top: 28, bottom: bottoms.get(this)! } : this.hasAttribute("data-look") ? { top: 20, bottom: 600, width: 800, height: 580 } : {};
    return { x: 0, y: 0, left: 0, right: 0, width: 0, height: 0, top: 0, bottom: 0, toJSON() {}, ...rect };
  });
  const tall = document.createElement("nav");
  const short = document.createElement("nav");
  bottoms.set(tall, 120).set(short, 90);
  const viewer = (el: HTMLElement | null) => (
    <StripContext.Provider value={{ el, set: () => {} }}>
      <ThreeViewer runId="r1" layout={LAYOUT} />
    </StripContext.Provider>
  );
  const { rerender } = render(viewer(tall));
  expect(screen.getByTestId("scene")).toHaveAttribute("data-frame-top", "108");
  rerender(viewer(short));
  expect(screen.getByTestId("scene")).toHaveAttribute("data-frame-top", "108");
  rerender(viewer(null));
  expect(screen.getByTestId("scene")).toHaveAttribute("data-frame-top", "48");
});

test("without a strip over the model (stacked layout) the fit clears the toolbar only", () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} />);
  expect(screen.getByTestId("scene")).toHaveAttribute("data-frame-top", "48");
});

test("the strip band survives the model being hidden and shown again (the editor opening and closing)", () => {
  let hidden = false;
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    const rect = this === strip ? { top: 28, bottom: 120 } : this.hasAttribute("data-look") ? (hidden ? {} : { top: 20, bottom: 600, width: 800, height: 580 }) : {};
    return { x: 0, y: 0, left: 0, right: 0, width: 0, height: 0, top: 0, bottom: 0, toJSON() {}, ...rect };
  });
  const strip = document.createElement("nav");
  const observers: (() => void)[] = [];
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(private readonly callback: () => void) {}
      observe() {
        observers.push(this.callback);
      }
      disconnect() {}
    },
  );
  render(
    <StripContext.Provider value={{ el: strip, set: () => {} }}>
      <ThreeViewer runId="r1" layout={LAYOUT} />
    </StripContext.Provider>,
  );
  expect(screen.getByTestId("scene")).toHaveAttribute("data-frame-top", "108");
  hidden = true;
  act(() => observers.forEach((cb) => cb()));
  expect(screen.getByTestId("scene")).toHaveAttribute("data-frame-top", "108");
  hidden = false;
  act(() => observers.forEach((cb) => cb()));
  expect(screen.getByTestId("scene")).toHaveAttribute("data-frame-top", "108");
});

test("the camera fit keeps the map between the Plan and Bots sheets, measured, and ignores sheets while the model is hidden", () => {
  let hidden = false;
  const left = document.createElement("div");
  const right = document.createElement("div");
  const plan = left.appendChild(document.createElement("section"));
  const bots = right.appendChild(document.createElement("section"));
  const rects = new Map<Element, object>([
    [plan, { left: 20, right: 372, top: 135, bottom: 780 }],
    [bots, { left: 940, right: 1260, top: 135, bottom: 700 }],
  ]);
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    const rect = rects.get(this) ?? (this.hasAttribute("data-look") && !hidden ? { top: 20, bottom: 800, left: 0, right: 1280, width: 1280, height: 780 } : {});
    return { x: 0, y: 0, left: 0, right: 0, width: 0, height: 0, top: 0, bottom: 0, toJSON() {}, ...rect };
  });
  const observers: (() => void)[] = [];
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(private readonly callback: () => void) {}
      observe() {
        observers.push(this.callback);
      }
      disconnect() {}
    },
  );
  const sides = (l: HTMLElement | null, r: HTMLElement | null) => (
    <SidesContext.Provider value={{ left: l, right: r, setLeft: () => {}, setRight: () => {} }}>
      <ThreeViewer runId="r1" layout={LAYOUT} />
    </SidesContext.Provider>
  );
  const { rerender } = render(sides(left, right));
  const scene = screen.getByTestId("scene");
  expect(scene).toHaveAttribute("data-frame-left", "380");
  expect(scene).toHaveAttribute("data-frame-right", "348");
  // the editor hides the model: its box is 0 x 0, so the answer stays
  hidden = true;
  act(() => observers.forEach((cb) => cb()));
  expect(scene).toHaveAttribute("data-frame-left", "380");
  hidden = false;
  rerender(sides(null, null));
  expect(scene).toHaveAttribute("data-frame-left", "0");
  expect(scene).toHaveAttribute("data-frame-right", "0");
});
