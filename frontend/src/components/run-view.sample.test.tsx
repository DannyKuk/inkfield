import { render, screen } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import { RunView } from "./run-view";

vi.mock("@/components/three-panel", () => ({ ThreePanel: () => <div>3D test scene</div> }));
vi.mock("@/lib/use-run-events", () => ({
  useRunEvents: () => ({ state: "open", events: [], question: null, ended: null, error: null }),
}));
vi.mock("@/lib/webgl", () => ({ useWebgl: () => true }));
const data = vi.hoisted(() => ({ current: null as { fix_rounds: string; model_mode: string } | null }));
vi.mock("@/lib/use-run-data", () => ({ useRunData: () => data.current }));

beforeEach(() => localStorage.clear());

test("a stub run shows the red marker in the header", () => {
  data.current = { fix_rounds: "stub", model_mode: "live" };
  render(<RunView runId="r1" />);
  expect(screen.getByRole("banner")).toHaveTextContent("Sample data");
});

test("a real run shows no marker", () => {
  data.current = { fix_rounds: "luna", model_mode: "live" };
  render(<RunView runId="r1" />);
  expect(screen.getByRole("banner")).not.toHaveTextContent("Sample data");
  expect(screen.getByRole("banner")).not.toHaveTextContent("Replayed");
});
