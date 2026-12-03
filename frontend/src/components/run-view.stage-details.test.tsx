import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import type { RunEvent } from "@/lib/api";
import { done, finished, setupMapApi, started } from "./map-panel.fixtures";
import { RunView } from "./run-view";

vi.mock("@/components/three-panel", () => ({ ThreePanel: () => <div>3D test scene</div> }));
const run = vi.hoisted(() => ({ current: {} as Record<string, unknown> }));
vi.mock("@/lib/use-run-events", () => ({ useRunEvents: () => run.current }));
vi.mock("@/lib/webgl", () => ({ useWebgl: () => true }));

setupMapApi();

const follow = (events: RunEvent[]) => {
  run.current = { state: "open", events, question: null, ended: null, error: null, reopen: () => {} };
};

beforeEach(() => follow([]));

test("an open panel sits after the fix progress, so it never covers its Stop fixing button", async () => {
  follow([started("read"), finished("read"), started("check"), finished("check"), finished("playtest"), started("propose_fixes")]);
  render(<RunView runId="r1" />);
  fireEvent.click(screen.getByRole("button", { name: /^Check/ }));
  const panel = await screen.findByRole("region", { name: "Check details" });
  const progress = screen.getByLabelText("Fix round progress", { selector: "[data-slot=card]" });
  expect(screen.getByRole("button", { name: "Stop fixing" })).toBeInTheDocument();
  expect(progress.compareDocumentPosition(panel) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

test("starting to edit closes the panel, and the stages stay plain while editing", async () => {
  follow(done);
  render(<RunView runId="r1" />);
  fireEvent.click(screen.getByRole("button", { name: /^Playtest/ }));
  expect(await screen.findByRole("region", { name: "Playtest details" })).toBeInTheDocument();
  const edit = await screen.findByRole("button", { name: "Edit map" });
  await waitFor(() => expect(edit).toBeEnabled());
  fireEvent.click(edit);
  await waitFor(() => expect(screen.queryByRole("region", { name: "Playtest details" })).not.toBeInTheDocument());
  expect(within(screen.getByRole("navigation", { name: "Stages" })).queryAllByRole("button")).toHaveLength(0);
});
