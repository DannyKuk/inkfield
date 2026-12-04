import { act, render, screen } from "@testing-library/react";
import { PerspectiveCamera, Vector3 } from "three";
import { describe, expect, it, vi } from "vitest";
import { WalkerProvider, WalkerStore, useWalker, useWalkerReport, walkerMoved, walkerOnPlan } from "@/lib/walker";

const dir = (camera: PerspectiveCamera) => camera.getWorldDirection(new Vector3());

describe("walkerOnPlan", () => {
  it("maps the model's (x, z) to the plan's (x, y), with no flip", () => {
    const camera = new PerspectiveCamera();
    camera.position.set(18.1, 1.7, 25.9);
    camera.lookAt(18.1, 1.7, 0); // toward -z: up the plan
    const walker = walkerOnPlan(camera.position, dir(camera));
    expect(walker).toMatchObject({ x: 18.1, y: 25.9 });
    expect(walker.heading).toBeCloseTo(-90);
  });

  it("gives the heading as an SVG angle: +x is 0, +z (down the plan) is 90, -x is 180", () => {
    const heading = (x: number, z: number) => walkerOnPlan({ x: 0, z: 0 }, { x, z }).heading;
    expect(heading(1, 0)).toBeCloseTo(0);
    expect(heading(0, 1)).toBeCloseTo(90);
    expect(Math.abs(heading(-1, 0))).toBeCloseTo(180);
  });

  it("ignores the pitch and keeps the last heading when looking straight down", () => {
    const tilted = walkerOnPlan({ x: 0, z: 0 }, new Vector3(0, -0.7, 0.7).normalize());
    expect(tilted.heading).toBeCloseTo(90);
    expect(walkerOnPlan({ x: 1, z: 1 }, { x: 0, z: 0 }, tilted).heading).toBeCloseTo(90);
  });
});

describe("walkerMoved", () => {
  const base = { x: 5, y: 5, heading: 179 };

  it("is true for the first report, and for a step or a turn", () => {
    expect(walkerMoved(null, base)).toBe(true);
    expect(walkerMoved(base, { ...base, x: 5.1 })).toBe(true);
    expect(walkerMoved(base, { ...base, heading: -178 })).toBe(true); // 3 degrees across the wrap
  });

  it("is false for a change too small to see, also across the wrap", () => {
    expect(walkerMoved(base, { ...base, x: 5.005 })).toBe(false);
    expect(walkerMoved(base, { ...base, heading: -180.5 })).toBe(false);
  });
});

function Reader() {
  const walker = useWalker();
  return <p>{walker ? `${walker.x},${walker.y}` : "nobody"}</p>;
}

function Reporter({ at }: { at: { x: number; y: number } | null }) {
  const report = useWalkerReport();
  return <button onClick={() => report?.(at && { ...at, heading: 0 })}>report</button>;
}

describe("the walker store", () => {
  it("tells a subscriber and stops after it leaves", () => {
    const store = new WalkerStore();
    const listener = vi.fn();
    const stop = store.subscribe(listener);
    store.set({ x: 1, y: 2, heading: 0 });
    expect(listener).toHaveBeenCalledTimes(1);
    expect(store.get()).toEqual({ x: 1, y: 2, heading: 0 });
    stop();
    store.set(null);
    expect(listener).toHaveBeenCalledTimes(1);
  });

  it("shows nobody without a provider", () => {
    render(<Reader />);
    expect(screen.getByText("nobody")).toBeInTheDocument();
  });

  it("carries a report to the reader and clears it", () => {
    const { rerender } = render(
      <WalkerProvider>
        <Reader />
        <Reporter at={{ x: 3, y: 4 }} />
      </WalkerProvider>,
    );
    act(() => screen.getByText("report").click());
    expect(screen.getByText("3,4")).toBeInTheDocument();
    rerender(
      <WalkerProvider>
        <Reader />
        <Reporter at={null} />
      </WalkerProvider>,
    );
    act(() => screen.getByText("report").click());
    expect(screen.getByText("nobody")).toBeInTheDocument();
  });
});
