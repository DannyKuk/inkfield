import { render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { AppShell } from "./app-shell";
import { ThreePanel } from "./three-panel";

// jsdom has no WebGL, so the real Canvas is replaced by a stand-in.
// These check that the panel loads the scene lazily and mounts the Canvas; they do not draw.
const canvas = vi.hoisted(() => ({ fail: false }));
vi.mock("@react-three/fiber", () => ({
  Canvas: () => {
    if (canvas.fail) throw new Error("WebGL is not available");
    return <div data-testid="r3f-canvas" />;
  },
}));
vi.mock("@react-three/drei", () => ({ OrbitControls: () => null }));

afterEach(() => {
  canvas.fail = false;
  vi.restoreAllMocks();
});

test("3D panel shows a loading note, then the canvas", async () => {
  render(<ThreePanel />);
  expect(screen.getByRole("group", { name: /3D view/ })).toBeInTheDocument();
  expect(await screen.findByTestId("r3f-canvas")).toBeInTheDocument();
});

test("if WebGL fails, only the 3D panel shows a message and the 2D panel stays", async () => {
  canvas.fail = true;
  vi.spyOn(console, "error").mockImplementation(() => {}); // React logs the caught error
  render(<AppShell timeline={null} />);
  expect(await screen.findByText(/3D view unavailable/)).toBeInTheDocument();
  expect(screen.getByText("The map appears here once the sketch is read.")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Map prototyper" })).toBeInTheDocument();
});
