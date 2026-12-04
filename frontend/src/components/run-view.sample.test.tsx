import { render, screen } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import { layoutV1 } from "./map-panel.fixtures";
import { RunView } from "./run-view";

vi.mock("@/components/three-panel", () => ({ ThreePanel: () => <div>3D test scene</div> }));
vi.mock("@/lib/use-run-events", () => ({
  useRunEvents: () => ({ state: "open", events: [], question: null, ended: null, error: null }),
}));
vi.mock("@/lib/webgl", () => ({ useWebgl: () => true }));
const data = vi.hoisted(() => ({ current: null as Record<string, unknown> | null }));
const none = { data: null, loading: false, failed: false, empty: true, retry: () => {} };
vi.mock("@/lib/use-run-results", () => ({
  useRunResults: () => ({ layout: { ...none, data: data.current && { layout: layoutV1, versions: [], ...data.current } }, check: none, playtest: none }),
}));

beforeEach(() => localStorage.clear());

test("a stub run shows the red marker in the header", () => {
  data.current = { fix_rounds: "stub", model_mode: "live" };
  render(<RunView runId="r1" />);
  expect(screen.getByRole("banner")).toHaveTextContent("Sample data: these fix cards are not checked against your map");
});

test("an older run with unknown modes shows no marker", () => {
  data.current = null;
  render(<RunView runId="r1" />);
  expect(screen.getByRole("banner")).not.toHaveTextContent("Sample data");
});

test("a real run shows no marker", () => {
  data.current = { fix_rounds: "luna", model_mode: "live" };
  render(<RunView runId="r1" />);
  expect(screen.getByRole("banner")).not.toHaveTextContent("Sample data");
  expect(screen.getByRole("banner")).not.toHaveTextContent("Replayed");
});
