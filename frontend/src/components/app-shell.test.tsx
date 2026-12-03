import { render, screen } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import { AppShell } from "./app-shell";

const gl = vi.hoisted(() => ({ on: true }));
vi.mock("@/lib/webgl", () => ({ useWebgl: () => gl.on }));
beforeEach(() => {
  gl.on = true;
});

const slots = {
  timeline: <p>stages</p>,
  viewer: <p>model</p>,
  plan: <p>plan</p>,
  bots: <p>bots</p>,
  history: <p>history</p>,
};

test("every slot is shown once, in reading order: stages, model, tray, plan, bots, history", () => {
  render(<AppShell {...slots} tray={<p>tray</p>} />);
  const order = ["stages", "model", "tray", "plan", "bots", "history"].map((text) => screen.getByText(text));
  for (let i = 1; i < order.length; i++) {
    expect(order[i - 1].compareDocumentPosition(order[i]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  }
  expect(screen.getByRole("main")).toHaveAttribute("data-layout", "tray");
});

test("without a tray the model fills the view below the stage strip", () => {
  render(<AppShell {...slots} />);
  expect(screen.getByRole("main")).toHaveAttribute("data-layout", "model");
  // Below the strip, in its own layer, so the model's controls stay clear of the strip and the sheets.
  expect(screen.getByRole("region", { name: "3D model" })).toHaveClass("isolate", "wide:[grid-area:2/1/3/-1]");
});

test("a takeover keeps the stages and hides the rest without unmounting it", () => {
  render(<AppShell {...slots} tray={<p>tray</p>} takeover={<p>editor</p>} />);
  expect(screen.getByRole("main")).toHaveAttribute("data-layout", "takeover");
  expect(screen.getByText("stages")).toBeVisible();
  expect(screen.getByText("editor")).toBeVisible();
  for (const text of ["model", "tray", "plan", "bots", "history"]) {
    expect(screen.getByText(text)).not.toBeVisible();
  }
});

test("without WebGL the viewer slot is not rendered and a note says why", () => {
  gl.on = false;
  render(<AppShell {...slots} />);
  expect(screen.queryByText("model")).not.toBeInTheDocument();
  expect(screen.getByRole("note")).toHaveTextContent("needs WebGL");
});
