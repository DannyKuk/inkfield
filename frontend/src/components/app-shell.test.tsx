import { render, screen } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import { AppShell } from "./app-shell";
import { useReportClearance } from "@/lib/model-clearance";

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
});

test("the model fills the view below the stage strip, and a tray changes nothing about it", () => {
  const { rerender } = render(<AppShell {...slots} />);
  const main = screen.getByRole("main");
  expect(main).toHaveAttribute("data-layout", "model");
  // Below the strip, in its own layer, so the model's controls stay clear of the strip and the sheets.
  const model = screen.getByRole("region", { name: "3D model" });
  expect(model).toHaveClass("isolate", "wide:[grid-area:2/1/3/-1]");
  const modelClass = model.className;
  const mainClass = main.className;

  rerender(<AppShell {...slots} tray={<p>tray</p>} />);
  expect(main).toHaveAttribute("data-layout", "model");
  expect(screen.getByRole("region", { name: "3D model" }).className).toBe(modelClass);
  expect(main.className).toBe(mainClass);
});

test("the tray floats at the bottom centre of the model as a card of its own width", () => {
  render(<AppShell {...slots} tray={<p>tray</p>} />);
  const tray = screen.getByText("tray").parentElement!;
  expect(tray).toHaveClass("pointer-events-none", "wide:[grid-area:tray]", "wide:self-end", "wide:justify-self-center", "wide:max-w-[40rem]");
});

test("the strip keeps a fixed height, so the model under it does not move when the strip grows", () => {
  render(<AppShell {...slots} />);
  expect(screen.getByRole("region", { name: "Stage timeline" })).toHaveClass("wide:min-h-23");
});

function Toolbar({ left, right }: { left: number; right: number }) {
  useReportClearance(left, right);
  return <p>model</p>;
}

test("the sheets start below what the model reports, never above one control row", () => {
  const { rerender } = render(<AppShell {...slots} viewer={<Toolbar left={224} right={48} />} />);
  const main = screen.getByRole("main");
  expect(main.style.getPropertyValue("--clear-left")).toBe("max(3rem, 224px)");
  expect(main.style.getPropertyValue("--clear-right")).toBe("max(3rem, 48px)");
  const plan = screen.getByText("plan").parentElement!;
  const bots = screen.getByText("bots").parentElement!;
  expect(plan).toHaveClass("wide:mt-(--clear-left)", "wide:max-h-[calc(100%-var(--clear-left))]");
  expect(bots).toHaveClass("wide:mt-(--clear-right)", "wide:max-h-[calc(100%-var(--clear-right))]");

  rerender(<AppShell {...slots} viewer={<Toolbar left={90} right={90} />} />);
  expect(main.style.getPropertyValue("--clear-left")).toBe("max(3rem, 90px)");
});

test("without a model the sheets start at the top again", () => {
  const { rerender } = render(<AppShell {...slots} viewer={<Toolbar left={224} right={80} />} />);
  rerender(<AppShell {...slots} viewer={undefined} />);
  expect(screen.getByRole("main").style.getPropertyValue("--clear-left")).toBe("max(3rem, 0px)");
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
