import { act, fireEvent, render, screen } from "@testing-library/react";
import { Group, type Object3D } from "three";
import { beforeEach, expect, test, vi } from "vitest";
import ThreeViewer from "./three-viewer";
import type { Scene } from "@/lib/api";

// jsdom has no WebGL: the scene is a stand-in that shows which model and mode it was given.
vi.mock("@/components/three-scene", () => ({
  default: ({ model, theme, mode }: { model: Object3D; theme: string; mode: string }) => (
    <div data-testid="scene">
      {model.name} {theme} {mode}
    </div>
  ),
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
  theme: "industrial",
  themes: [
    { name: "industrial", glb: "", preview: "" },
    { name: "desert", glb: "", preview: "" },
  ],
};

beforeEach(() => {
  loads.list = [];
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
  expect(screen.getByTestId("scene")).toHaveTextContent("industrial.glb industrial orbit");
});

test("the theme buttons come from the scene, in plain English; picking one loads that file", async () => {
  render(<ThreeViewer runId="r1" scene={SCENE} />);
  await settle(loads.list[0]);
  expect(screen.getByRole("button", { name: "Industrial" })).toHaveAttribute("aria-pressed", "true");

  fireEvent.click(screen.getByRole("button", { name: "Desert" }));
  expect(loads.list[1].url).toMatch(/\/runs\/r1\/scene\/desert\.glb$/);
  // The old model stays on screen while the new one downloads.
  expect(screen.getByText("Loading model…")).toBeInTheDocument();
  expect(screen.getByTestId("scene")).toHaveTextContent("industrial");

  await settle(loads.list[1]);
  expect(screen.getByTestId("scene")).toHaveTextContent("desert.glb desert orbit");

  // Back to a theme already loaded: no second download.
  fireEvent.click(screen.getByRole("button", { name: "Industrial" }));
  expect(loads.list).toHaveLength(2);
  expect(screen.getByTestId("scene")).toHaveTextContent("industrial.glb industrial");
});

test("a scene with one theme has no theme switch", async () => {
  render(<ThreeViewer runId="r1" scene={{ theme: "industrial", themes: [SCENE.themes[0]] }} />);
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
