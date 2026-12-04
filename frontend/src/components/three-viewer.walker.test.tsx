import { act, render, screen } from "@testing-library/react";
import type { Object3D } from "three";
import { expect, test, vi } from "vitest";
import ThreeViewer from "./three-viewer";
import type { Layout } from "@/lib/layout";
import { WalkerProvider, useWalker, type Walker } from "@/lib/walker";

// jsdom has no WebGL: the scene's stand-in walks when told to.
vi.mock("@/components/three-scene", () => ({
  default: ({ onWalk }: { onWalk?: (walker: Walker | null) => void }) => (
    <button onClick={() => onWalk?.({ x: 7, y: 9, heading: 0 })}>walk</button>
  ),
}));
vi.mock("@/lib/load-model", () => ({
  loadModel: () => ({ done: new Promise<Object3D>(() => {}), cancel: () => {} }),
}));

const LAYOUT: Layout = {
  version: 1,
  size_m: [20, 10],
  walls: [],
  covers: [],
  markers: { spawn_a: [2, 2], spawn_b: [18, 8], objective: [10, 5] },
};

function Reader() {
  const walker = useWalker();
  return <p>{walker ? `at ${walker.x},${walker.y}` : "nobody"}</p>;
}

test("the viewer hands the scene a way to report the walker, and clears it when the viewer goes", () => {
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
  const tree = (viewer: boolean) => (
    <WalkerProvider>
      <Reader />
      {viewer && <ThreeViewer runId="r1" layout={LAYOUT} />}
    </WalkerProvider>
  );
  const { rerender } = render(tree(true));
  act(() => screen.getByText("walk").click());
  expect(screen.getByText("at 7,9")).toBeInTheDocument();

  rerender(tree(false));
  expect(screen.getByText("nobody")).toBeInTheDocument();
});
