import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import Ajv2020 from "ajv/dist/2020";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { Group, type Object3D } from "three";
import { beforeEach, expect, test, vi } from "vitest";
import ThreeViewer from "./three-viewer";
import type { Scene } from "@/lib/api";
import type { Layout } from "@/lib/layout";

// jsdom has no WebGL: the scene is a stand-in that shows which model and mode it was given.
const lock = vi.hoisted(() => vi.fn());
vi.mock("@/components/three-scene", () => ({
  default: ({
    model,
    sky,
    mode,
    lockRef,
  }: {
    model: Object3D;
    sky: string;
    mode: string;
    lockRef: { current: (() => void) | null };
  }) => {
    lockRef.current = lock;
    return (
      <div data-testid="scene">
        {model.name} {sky} {mode}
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

beforeEach(() => {
  loads.list = [];
  lock.mockClear();
});

async function settle(load: Load, how: "finish" | "fail" = "finish") {
  await act(async () => {
    load[how]();
    await Promise.resolve();
  });
}

test("it loads the scene's first theme and shows download progress, then the model", async () => {
  render(<ThreeViewer runId="r1" scene={SCENE} />);
  expect(loads.list.map((l) => l.url)).toEqual(["http://localhost:8000/runs/r1/scene/industrial.glb"]);
  expect(screen.getByText("Loading model…")).toBeInTheDocument();
  expect(screen.queryByTestId("scene")).not.toBeInTheDocument();

  act(() => loads.list[0].progress(0.4));
  expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "40");

  await settle(loads.list[0]);
  expect(screen.queryByText("Loading model…")).not.toBeInTheDocument();
  expect(screen.getByTestId("scene")).toHaveTextContent("industrial.glb #111111 orbit");
});

test("the theme buttons come from the scene, in plain English; picking one loads that file", async () => {
  render(<ThreeViewer runId="r1" scene={SCENE} />);
  await settle(loads.list[0]);
  expect(screen.getByRole("button", { name: "Industrial" })).toHaveAttribute("aria-pressed", "true");

  fireEvent.click(screen.getByRole("button", { name: "Desert" }));
  expect(loads.list[1].url).toMatch(/\/runs\/r1\/scene\/desert\.glb$/);
  // The old model stays on screen while the new one downloads.
  expect(screen.getByText("Loading model…")).toBeInTheDocument();
  expect(screen.getByTestId("scene")).toHaveTextContent("#111111");

  await settle(loads.list[1]);
  expect(screen.getByTestId("scene")).toHaveTextContent("desert.glb #222222 orbit");

  // Back to a theme already loaded: no second download.
  fireEvent.click(screen.getByRole("button", { name: "Industrial" }));
  expect(loads.list).toHaveLength(2);
  expect(screen.getByTestId("scene")).toHaveTextContent("industrial.glb #111111");
});

test("a scene with one theme has no theme switch", async () => {
  render(<ThreeViewer runId="r1" scene={{ layout_version: 1, theme: "industrial", themes: [SCENE.themes[0]] }} />);
  await settle(loads.list[0]);
  expect(screen.queryByRole("button", { name: "Desert" })).not.toBeInTheDocument();
});

test("Walk shows the hint, Orbit goes back", async () => {
  render(<ThreeViewer runId="r1" scene={SCENE} />);
  await settle(loads.list[0]);
  expect(screen.getByText(/Orbit: drag to turn/)).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Walk" }));
  expect(screen.getByText("Walk: click to start. WASD to move, mouse to look, Esc to stop.")).toBeInTheDocument();
  expect(screen.getByTestId("scene")).toHaveTextContent("walk");

  fireEvent.click(screen.getByRole("button", { name: "Orbit" }));
  expect(screen.getByTestId("scene")).toHaveTextContent("orbit");
  expect(screen.queryByText(/Walk: click to start/)).not.toBeInTheDocument();
});

test("a failed download shows an alert with Try again, which downloads again", async () => {
  render(<ThreeViewer runId="r1" scene={SCENE} />);
  await settle(loads.list[0], "fail");
  expect(screen.getByRole("alert")).toHaveTextContent("The model didn't load");
  expect(screen.queryByText("Loading model…")).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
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
  fireEvent.click(screen.getByRole("button", { name: "Desert" }));
  await settle(loads.list[1], "fail");
  expect(screen.getByRole("alert")).toHaveTextContent("The model didn't load");

  fireEvent.click(screen.getByRole("button", { name: "Industrial" }));
  expect(screen.queryByRole("alert")).not.toBeInTheDocument(); // industrial is loaded

  fireEvent.click(screen.getByRole("button", { name: "Desert" }));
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
  fireEvent.click(screen.getByRole("button", { name: "Desert" })); // industrial is still loading
  expect(loads.list[0].cancelled).toBe(true);
  act(() => loads.list[0].progress(0.9));
  await settle(loads.list[0], "fail");
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(screen.getByRole("progressbar")).not.toHaveAttribute("aria-valuenow", "90");

  await settle(loads.list[1]);
  expect(screen.queryByText("Loading model…")).not.toBeInTheDocument();
  expect(screen.getByTestId("scene")).toHaveTextContent("desert.glb #222222");
});

test("the mouse is captured only by a click on the walk overlay", async () => {
  render(<ThreeViewer runId="r1" scene={SCENE} />);
  await settle(loads.list[0]);
  fireEvent.click(screen.getByRole("button", { name: "Desert" })); // any other click in Orbit
  fireEvent.click(screen.getByRole("button", { name: "Walk" }));
  expect(lock).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText(/Walk: click to start/));
  expect(lock).toHaveBeenCalledTimes(1);
});

test("the downloads stay off until the model and the layout are there, and the layout file follows the schema", async () => {
  const layout: unknown = JSON.parse(
    readFileSync(resolve(process.cwd(), "../backend/tests/fixtures/digital-sketch.layout.json"), "utf8"),
  );
  const validate = new Ajv2020({ strict: false }).compile(
    JSON.parse(readFileSync(resolve(process.cwd(), "../docs/layout.schema.json"), "utf8")),
  );
  let saved: Blob | undefined;
  URL.createObjectURL = (blob: Blob | MediaSource) => ((saved = blob as Blob), "blob:layout");
  URL.revokeObjectURL = () => {};
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

  render(<ThreeViewer runId="r1" scene={SCENE} layout={layout as Layout} />);
  expect(screen.getByRole("button", { name: "Download .glb" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Download layout JSON" })).toBeEnabled();

  await settle(loads.list[0]);
  expect(screen.getByRole("button", { name: "Download .glb" })).toBeEnabled();

  fireEvent.click(screen.getByRole("button", { name: "Download layout JSON" }));
  const parsed: unknown = JSON.parse(await saved!.text());
  expect(validate(parsed), JSON.stringify(validate.errors)).toBe(true);
  expect(parsed).toEqual(layout);
});

async function clickGlb(fetchMock: ReturnType<typeof vi.fn>) {
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "Download .glb" }));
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

  fireEvent.click(screen.getByRole("button", { name: "Desert" }));
  expect(screen.getByRole("button", { name: "Download .glb" })).toBeDisabled();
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
  expect(screen.getByRole("button", { name: "Download layout JSON" })).toBeDisabled();
});
