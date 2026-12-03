import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fireEvent, render, screen } from "@testing-library/react";
import { Group, Texture, type Object3D } from "three";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import ThreeViewer from "./three-viewer";
import type { Layout } from "@/lib/layout";

const photo = vi.hoisted(() => ({ texture: null as unknown }));
vi.mock("@/lib/use-sketch-floor", async (original) => ({
  ...(await original<typeof import("@/lib/use-sketch-floor")>()),
  useSketchTexture: () => photo.texture,
}));
vi.mock("@/components/three-scene", () => ({
  default: ({ underlay }: { underlay: Object3D | null }) => <div data-testid="underlay">{underlay?.name ?? "none"}</div>,
}));

vi.mock("@/lib/load-model", () => ({
  loadModel: () => ({ done: Promise.resolve(new Group()), cancel: () => {} }),
}));

const SCENE = {
  layout_version: 1,
  theme: "industrial",
  themes: [{ name: "industrial", glb: "", preview: "", sky: "#111111" }],
};

const LAYOUT: Layout = JSON.parse(
  readFileSync(resolve(process.cwd(), "../backend/tests/fixtures/digital-sketch.layout.json"), "utf8"),
);

beforeEach(() => {
  photo.texture = new Texture();
  localStorage.clear();
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
});

afterEach(() => vi.restoreAllMocks());

const toggle = () => screen.queryByRole("button", { name: "Sketch" });

test("the photo is off by default, and the toggle lays it on the floor", () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} />);
  expect(screen.getByTestId("underlay")).toHaveTextContent("none");
  expect(toggle()).toHaveAttribute("aria-pressed", "false");
  fireEvent.click(toggle()!);
  expect(toggle()).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByTestId("underlay")).toHaveTextContent("sketch_floor");
  fireEvent.click(toggle()!);
  expect(screen.getByTestId("underlay")).toHaveTextContent("none");
});

test("a drawn map has no photo, so no toggle", () => {
  photo.texture = null;
  render(<ThreeViewer runId="r1" layout={LAYOUT} />);
  expect(toggle()).not.toBeInTheDocument();
  expect(screen.getByTestId("underlay")).toHaveTextContent("none");
});

test("the choice is kept for that run only", () => {
  const first = render(<ThreeViewer runId="r1" layout={LAYOUT} />);
  fireEvent.click(toggle()!);
  first.unmount();

  render(<ThreeViewer runId="r1" layout={LAYOUT} />);
  expect(toggle()).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByTestId("underlay")).toHaveTextContent("sketch_floor");
});

test("another run starts with it off", () => {
  const first = render(<ThreeViewer runId="r1" layout={LAYOUT} />);
  fireEvent.click(toggle()!);
  first.unmount();

  render(<ThreeViewer runId="r2" layout={LAYOUT} />);
  expect(toggle()).toHaveAttribute("aria-pressed", "false");
});

test("blocked storage still lets the toggle work", () => {
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
    throw new Error("blocked");
  });
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new Error("blocked");
  });
  render(<ThreeViewer runId="r1" layout={LAYOUT} />);
  fireEvent.click(toggle()!);
  expect(screen.getByTestId("underlay")).toHaveTextContent("sketch_floor");
});

test("a themed look has its own floor: no toggle and no photo there, and back on ink it returns", async () => {
  render(<ThreeViewer runId="r1" layout={LAYOUT} scene={SCENE} />);
  fireEvent.click(toggle()!);
  fireEvent.click(screen.getByRole("button", { name: "Industrial" }));
  await vi.waitFor(() => expect(toggle()).not.toBeInTheDocument());
  expect(screen.getByTestId("underlay")).toHaveTextContent("none");
  fireEvent.click(screen.getByRole("button", { name: "Ink" }));
  expect(toggle()).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByTestId("underlay")).toHaveTextContent("sketch_floor");
});
