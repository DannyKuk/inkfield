import { act, render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { api, fetchMock, finished, layoutV1, runBody, setupMapApi, started } from "./map-panel.fixtures";
import { useWalkerReport } from "@/lib/walker";
import { RunView } from "./run-view";

// The 3D panel's stand-in reports a walker the way the model does; the plan is the real one.
function Walk() {
  const report = useWalkerReport();
  return (
    <>
      <button onClick={() => report?.({ x: 18, y: 26, heading: 90 })}>walk</button>
      <button onClick={() => report?.(null)}>stop</button>
    </>
  );
}
vi.mock("@/components/three-panel", () => ({ ThreePanel: () => <Walk /> }));
vi.mock("@/lib/use-run-events", () => ({
  useRunEvents: () => ({ state: "open", events: [started("read"), finished("read")], question: null, ended: null, error: null }),
}));
vi.mock("@/lib/webgl", () => ({ useWebgl: () => true }));

setupMapApi();

const marker = () => screen.getByTestId("map-2d").querySelector("[data-kind=walker]");

test("a walker reported by the 3D model shows on the plan in the run view, and goes when walking stops", async () => {
  api.run = runBody(layoutV1, [1]);
  render(<RunView runId="r1" />);
  await screen.findByTestId("map-2d");
  expect(fetchMock).toHaveBeenCalled();
  expect(marker()).toBeNull();

  act(() => screen.getByText("walk").click());
  expect(marker()).toHaveAttribute("transform", "translate(18 26) rotate(90)");

  act(() => screen.getByText("stop").click());
  expect(marker()).toBeNull();
});
